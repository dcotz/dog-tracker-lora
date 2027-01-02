"""Shared embedded GPS map for live and recorded position captures."""

import html
import json
import os
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote

from PySide6.QtCore import QFile, QIODevice, QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QLabel, QLineEdit, QMessageBox,
    QPushButton, QVBoxLayout,
)


# These identifiers must survive package moves so existing vault entries work
# in both standalone launchers and in the combined app.
KEY_SERVICE = "dog-tracker-lora.position-viewer"
KEY_ACCOUNT = "MapTiler"


def credential_store():
    """Use only the native credential vault, never a plaintext fallback."""
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring()
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
        return Keyring()
    raise RuntimeError("No supported credential vault")


class MapHandler(BaseHTTPRequestHandler):
    """Serve only generated map pages on the viewer's loopback port."""

    def do_GET(self):
        page = self.server.pages.get(self.path)
        if self.headers.get("Host") != self.server.authority or page is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(page)))
        self.send_header("Cache-Control", "no-store")
        # Give tile requests a browser origin without disclosing the private page path.
        self.send_header("Referrer-Policy", "strict-origin")
        self.end_headers()
        self.wfile.write(page)

    def log_message(self, format, *args):
        # Keep private map URLs out of terminal logs.
        pass


class MapServer(ThreadingHTTPServer):
    """Keep only the current map in memory."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), MapHandler)
        self.authority = f"127.0.0.1:{self.server_port}"
        self.pages = {}
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def publish(self, html):
        path = "/" + secrets.token_urlsafe(24)
        self.pages = {path: html.encode("utf-8")}
        return f"http://{self.authority}{path}"


def build_map(positions):
    """Build a switchable map with one anchored dot per distinct reported location."""
    import folium

    points = list(positions)
    # Magnify the last available street tiles for metre-scale inspection.
    view = folium.Map(location=points[0] if points else (0, 0), tiles=None,
                      zoom_start=19 if points else 2,
                      max_zoom=24, control_scale=True)
    # Switch only base layers so marker popups, selection and zoom survive changes.
    street = folium.TileLayer(
        tiles="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        attr='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        name="Street", overlay=False, max_native_zoom=19, max_zoom=24,
    ).add_to(view)
    if len(points) > 1:
        view.fit_bounds(points, padding=(45, 45), max_zoom=23)

    return view, street.get_name()


class ReviewSelection(QObject):
    """Expose only a reception number and page identity to the embedded map."""

    @Slot(str, int)
    def select(self, name, number):
        view = self.parent()
        # A previous CSV can finish sending a click after another file opens.
        if name == view.map_name and (number == 0 or number in view.locations):
            view.reception_clicked.emit(number)


class PositionMap(QWebEngineView):
    """Display numbered fixes with shared layer controls in the supplied toolbar."""

    unavailable = Signal(str)
    map_ready = Signal()
    reception_clicked = Signal(int)  # One-based CSV row, or zero to clear.

    def __init__(self, bar, *, wait_for_map=False):
        """With wait_for_map, keep the placeholder visible until Leaflet is ready."""
        super().__init__()
        self.wait_for_map = wait_for_map
        self.channel = None
        self.map_server = None
        self.receiver = None
        self.manual_receiver = False
        self.focus_receiver = False
        self.live = False
        self.loaded = False
        self.selected_number = None
        self.imagery_key = os.getenv("MAPTILER_API_KEY", "").strip()
        self.environment_key = bool(self.imagery_key)
        self.map_name = None
        self.locations = {}
        self.trackers = {}

        self.distance = QCheckBox("Distance")
        self.distance.setEnabled(False)
        self.distance.setToolTip("Right-click the map to place the receiver, then measure to each tracker's latest point")
        self.distance.toggled.connect(self.update_distance)
        bar.addWidget(self.distance)
        bar.addStretch()
        self.hybrid = QCheckBox("Hybrid")
        self.hybrid.setToolTip("Show satellite imagery with road and place labels")
        self.hybrid.setEnabled(False)
        self.hybrid.clicked.connect(self.toggle_hybrid)
        bar.addWidget(self.hybrid)
        self.labels = QCheckBox("Labels")
        self.labels.setChecked(True)
        self.labels.setToolTip("Show reception numbers above GPS points")
        self.track = QCheckBox("Track")
        self.track.setToolTip("Connect consecutive GPS readings in reception order")
        for control in (self.labels, self.track):
            control.setEnabled(False)
            control.clicked.connect(self.update_overlays)
            bar.addWidget(control)
        self.change_key = QPushButton("Change key…")
        self.change_key.clicked.connect(self.replace_key)
        self.change_key.hide()
        bar.addWidget(self.change_key)

        self.loadFinished.connect(self.map_loaded)
        self.hide()
        if self.wait_for_map:
            # Initialise WebEngine before the top-level window is shown. Starting
            # capture should not create a renderer or navigate to a blank page.
            self.page()

    def shutdown(self):
        """Release the loopback server after the Qt event loop exits."""
        self.map_name = None
        if self.map_server is not None:
            self.map_server.shutdown()
            self.map_server.server_close()

    def reset_capture(self):
        """Clear the previous recording, retaining checkbox and credential choices."""
        self.locations.clear()
        self.trackers.clear()
        self.distance.setEnabled(False)
        self.receiver = None
        self.manual_receiver = False
        self.focus_receiver = False
        self.live = False
        self.loaded = False
        self.selected_number = None
        self.change_key.hide()
        # A new capture must never display the previous capture's locations.
        self.map_name = None
        self.labels.setEnabled(False)
        self.track.setEnabled(False)
        self.hybrid.setEnabled(False)
        self.hide()
        if self.wait_for_map:
            # The next valid fix navigates directly to a fresh, unique URL.
            # Ignore callbacks from the old document via the map_name guard.
            if self.page().isLoading():
                self.stop()
        else:
            self.stop()
            self.setUrl(QUrl("about:blank"))
        if self.map_server is not None:
            self.map_server.pages.clear()

    def show_positions(self, positions):
        """Load a complete capture grouped by coordinate with one-based row numbers."""
        self.locations = {number: point for point, numbers in positions.items() for number in numbers}
        if positions:
            if self.channel is None:
                self.channel = QWebChannel(self)
                self.selection_bridge = ReviewSelection(self)
                self.channel.registerObject("review", self.selection_bridge)
                self.page().setWebChannel(self.channel)
            self.show_map(positions)

    def contextMenuEvent(self, event):
        """Place a receiver at the clicked map location without changing the radio."""
        if not self.loaded or event.reason() != QContextMenuEvent.Reason.Mouse:
            return super().contextMenuEvent(event)
        event.accept()
        name = self.map_name
        # Convert Qt widget coordinates to browser pixels before Leaflet unprojects
        # the point. This accounts for display scaling and the current map viewport.
        x = event.pos().x() / self.width()
        y = event.pos().y() / self.height()
        self.page().runJavaScript(f"""
            (() => {{
                const map = window[{json.dumps(name)}];
                if (!map) return null;
                const x = {x} * window.innerWidth;
                const y = {y} * window.innerHeight;
                const target = document.elementFromPoint(x, y);
                if (!target || target.closest('.leaflet-control, .leaflet-popup')) return null;
                const rect = map.getContainer().getBoundingClientRect();
                const point = map.containerPointToLatLng([x - rect.left, y - rect.top]).wrap();
                return JSON.stringify([point.lat, point.lng]);
            }})();
        """, 0, lambda point: self.place_manual_receiver(name, point))

    def place_manual_receiver(self, name, coordinates):
        """Ignore clicks from a page that has since been replaced."""
        if name != self.map_name or not coordinates:
            return
        try:
            lat, lon = json.loads(coordinates)
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            return
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            self.set_receiver(lat, lon, manual=True)

    def set_receiver(self, latitude, longitude, *, manual=False):
        """Move the receiver pin, preserving the viewport for a manual placement."""
        self.receiver = (latitude, longitude)
        self.manual_receiver = manual
        self.focus_receiver = not manual
        if self.map_name is None:
            self.show_map([self.receiver])
        elif self.loaded:
            self.draw_receiver()
            self.update_distance()

    def draw_receiver(self):
        if self.receiver is None:
            return
        name = self.map_name
        # A pin above the coordinate keeps a coincident tracker dot visible.
        self.page().runJavaScript(f"""
            (() => {{
                const map = window[{json.dumps(self.map_name)}];
                if (!map) return;
                const point = {json.dumps(self.receiver)};
                const title = {json.dumps("Receiver • manual" if self.manual_receiver else "Receiver • last known")};
                if (!map.receiverPin) {{
                    const icon = L.divIcon({{
                        className: 'receiver-pin', iconSize: [22, 22], iconAnchor: [11, 26],
                        popupAnchor: [0, -26],
                        html: '<div style="width:18px;height:18px;background:#d71920;' +
                              'border:2px solid white;border-radius:50% 50% 50% 0;' +
                              'transform:rotate(-45deg);box-shadow:0 1px 4px #333"></div>'
                    }});
                    map.receiverPin = L.marker(point, {{icon, title}}).addTo(map);
                    map.receiverPin.bindPopup(() => {{
                        const pos = map.receiverPin.getLatLng();
                        return '<b>' + map.receiverPin.options.title + '</b><br>Latitude ' + pos.lat.toFixed(7) +
                               '<br>Longitude ' + pos.lng.toFixed(7);
                    }});
                }} else {{
                    map.receiverPin.options.title = title;
                    map.receiverPin.getElement().title = title;
                    map.receiverPin.setLatLng(point);
                    if (map.receiverPin.isPopupOpen()) map.receiverPin.getPopup().update();
                }}
                if ({json.dumps(self.focus_receiver)}) {{
                    map.panTo(point, {{animate: false}});
                }} else if (!{json.dumps(self.manual_receiver)} && !map.receiverFramed && map.lastPoint) {{
                    map.fitBounds([point, ...Array.from(map.tracks.values(), t => t.lastPoint)], {{padding: [45, 45], maxZoom: map.getZoom()}});
                    map.receiverFramed = true;
                }}
                return map.hasLayer(map.receiverPin);
            }})();
        """, 0, lambda visible: self.receiver_drawn(name, visible))
        self.focus_receiver = False

    def receiver_drawn(self, name, visible):
        # A late browser callback must not enable Distance for a new recording.
        if name == self.map_name:
            self.distance.setEnabled(bool(visible))

    def begin_tracker(self, node, name):
        """Start a new file at row one without resetting other live map layers."""
        colors = ("#086b83", "#cb5200", "#703bb0", "#148241", "#ae2266", "#3157cb")
        color = self.trackers.get(node, (None, colors[len(self.trackers) % len(colors)]))[1]
        # Include the ID because another tracker with the same name can join later.
        label = f"{name} {node}" if name else node
        restarting = node in self.trackers
        self.trackers[node] = (html.escape(label), color)
        if not restarting:
            return

        self.locations = {key: point for key, point in self.locations.items() if key[0] != node}
        if not self.loaded:
            return
        self.page().runJavaScript(f"""
            (() => {{
                const map = window[{json.dumps(self.map_name)}];
                if (!map || !map.tracks) return;
                const id = {json.dumps(node)};
                for (const [key, fix] of map.fixes) {{
                    if (key.startsWith(id + ':')) {{
                        fix.dot.remove();
                        map.fixes.delete(key);
                    }}
                }}
                map.trackLine.eachLayer(layer => {{
                    if (layer.trackerId === id) map.trackLine.removeLayer(layer);
                }});
                map.tracks.delete(id);
                map.lastPoint = map.tracks.values().next().value?.lastPoint;
                if (map.distanceOverlay) map.distanceOverlay.remove();
            }})();
        """)
        self.update_distance()

    def append_position(self, number, latitude, longitude, *, node=""):
        """Accept saved rows in ascending order, keeping gaps for unusable coordinates."""
        try:
            point = float(latitude), float(longitude)
        except (ValueError, TypeError):
            return
        if not (-90 <= point[0] <= 90 and -180 <= point[1] <= 180):
            return
        self.live = True
        key = (node, number)
        self.locations[key] = point
        if self.map_name is None:
            self.show_map([point])
        elif self.loaded:
            self.draw_fixes([(key, point)], follow=True)
            if len(self.locations) == 1:
                self.draw_receiver()
            self.update_distance()

    def update_distance(self):
        if not self.loaded or self.receiver is None or not self.locations:
            return
        selected = self.locations.get(self.selected_number)
        # A selected row without coordinates must never measure a different row.
        visible = self.distance.isChecked() and (self.selected_number is None or selected is not None)
        # The route and numbered labels are independent overlays. Use a separate
        # pane so hiding the numbers keeps the distance legible.
        self.page().runJavaScript(f"""
            (() => {{
                const map = window[{json.dumps(self.map_name)}];
                if (!map || !map.receiverPin || !map.lastPoint) return;
                if (map.distanceOverlay) {{
                    map.distanceOverlay.remove();
                    map.distanceOverlay = null;
                }}
                if (!{json.dumps(visible)}) return;

                const receiver = map.receiverPin.getLatLng();
                const overlay = L.layerGroup().addTo(map);
                map.distanceOverlay = overlay;
                let index = 0;
                for (const track of map.tracks.values()) {{
                    const tracker = L.latLng({json.dumps(selected)} || track.lastPoint);
                    const metres = map.distance(receiver, tracker);
                    const text = metres < 1000
                        ? metres.toFixed(2) + ' m'
                        : (metres / 1000).toFixed(2) + ' km';
                    const line = L.polyline([receiver, tracker], {{
                        color: track.prefix ? track.color : '#cf2828',
                        weight: 3, dashArray: '7 5', interactive: false
                    }}).addTo(overlay);
                    // Stagger labels along overlapping rays to nearby trackers.
                    const fraction = map.tracks.size === 1 ? 0.5
                        : 0.3 + 0.4 * index++ / (map.tracks.size - 1);
                    const anchor = map.project(receiver).multiplyBy(1 - fraction)
                        .add(map.project(tracker).multiplyBy(fraction));
                    L.tooltip({{
                        pane: 'popupPane', direction: 'center', permanent: true,
                        opacity: 1, interactive: false
                    }}).setLatLng(map.unproject(anchor)).setContent(track.prefix + text).addTo(overlay);
                    line.bringToBack();
                }}
            }})();
        """)

    def map_loaded(self, ok):
        if self.map_name is None or self.url() != self.capture_url:
            return
        if not ok:
            self.unavailable.emit("Map unavailable. Check your internet connection.")
            return
        # An HTML page can finish loading even if the Leaflet CDN is unreachable.
        name = self.map_name
        self.page().runJavaScript(
            f"Boolean(window[{json.dumps(name)}] && window.L)", 0,
            lambda ready: self.finish_loading(name, ready),
        )

    def finish_loading(self, name, ready):
        if name != self.map_name:
            return
        if not ready:
            self.unavailable.emit("Map libraries unavailable. Check your internet connection.")
            return
        if self.wait_for_map:
            self.show()
            self.map_ready.emit()
            # Leaflet measured a hidden widget during initialisation.
            self.page().runJavaScript(
                f"window[{json.dumps(name)}].invalidateSize({{animate: false}})"
            )
        self.loaded = True
        self.hybrid.setEnabled(True)
        self.labels.setEnabled(True)
        # Replay any positions received while the page was loading, in CSV order.
        fixes = list(self.locations.items())
        self.draw_fixes(fixes if self.live else sorted(fixes), follow=self.live)
        if self.channel is not None:
            self.enable_review_clicks()
        self.draw_receiver()
        self.update_distance()
        self.update_overlays()
        self.highlight_map()
        self.change_key.setVisible(bool(self.imagery_key) and not self.environment_key)
        self.toggle_hybrid(self.hybrid.isChecked())

    def enable_review_clicks(self):
        """Wire the completed CSV layer to Qt, leaving the live map independent."""
        # Load Qt's bundled client locally instead of depending on another CDN.
        client = QFile(":/qtwebchannel/qwebchannel.js")
        if not client.open(QIODevice.OpenModeFlag.ReadOnly):
            self.unavailable.emit("Map selection unavailable. Select a row in the table.")
            return
        script = bytes(client.readAll()).decode("utf-8")
        self.page().runJavaScript(script + f"""
            ;(() => {{
                const name = {json.dumps(self.map_name)};
                const map = window[name];
                if (!map || !map.fixes) return;
                new QWebChannel(qt.webChannelTransport, channel => {{
                    const select = n => channel.objects.review.select(name, n);
                    map.on('click', () => select(0));
                    for (const {{dot, numbers}} of map.fixes.values()) {{
                        // A marker click must not bubble to the background clear handler.
                        dot.options.bubblingMouseEvents = false;
                        dot.on('click', () => select(numbers[numbers.length - 1]));
                        if (numbers.length < 2) continue;
                        dot.setPopupContent(() => {{
                            const box = document.createElement('div');
                            const point = dot.getLatLng();
                            box.textContent = 'Latitude ' + point.lat.toFixed(7) +
                                ' · Longitude ' + point.lng.toFixed(7);
                            const choices = document.createElement('div');
                            choices.style.cssText = 'max-height:140px;overflow:auto';
                            choices.textContent = 'Receptions ';
                            for (const n of numbers) {{
                                const button = document.createElement('button');
                                button.textContent = n;
                                button.onclick = () => select(n);
                                choices.appendChild(button);
                            }}
                            box.appendChild(choices);
                            return box;
                        }});
                    }}
                }});
            }})();
        """)

    def draw_fixes(self, fixes, follow):
        # Viewer rows have integer keys. Live rows are unique only within a sender.
        rows = []
        for key, point in fixes:
            node, number = key if isinstance(key, tuple) else ("", key)
            previous = (node, number - 1) if isinstance(key, tuple) else number - 1
            if previous in self.locations:
                self.track.setEnabled(True)
            rows.append((node, number, point))
        # The browser retains the markers and path, so a live update sends only
        # the new point and never replaces the map or resets the user's zoom.
        self.page().runJavaScript(f"""
            (() => {{
                const map = window[{json.dumps(self.map_name)}];
                if (!map) return;
                if (!map.fixes) {{
                    map.tracks = new Map();
                    map.fixes = new Map();
                    map.trackLine = L.featureGroup();
                }}
                const styles = {json.dumps(self.trackers)};
                const multi = Object.keys(styles).length > 1;
                for (const [node, number, point] of {json.dumps(rows)}) {{
                    if (!map.tracks.has(node)) {{
                        const [name, color] = styles[node] || ['', '#086b83'];
                        map.tracks.set(node, {{color, prefix: node ? name + ' · ' : ''}});
                    }}
                    const track = map.tracks.get(node);
                    if (number <= track.lastNumber) continue;
                    const key = node + ':' + point.join(',');
                    let fix = map.fixes.get(key);
                    if (!fix) {{
                        const dot = L.circleMarker(point, {{
                            radius: 6, color: 'white', weight: 2,
                            fillColor: track.color, fillOpacity: 1
                        }}).addTo(map);
                        dot.bindTooltip(track.prefix + String(number), {{permanent: true, direction: 'top'}});
                        fix = {{dot, numbers: []}};
                        map.fixes.set(key, fix);
                        dot.bindPopup(() => track.prefix + '<b>Receptions</b> ' + fix.numbers.join(', ') +
                            '<br>Latitude ' + point[0].toFixed(7) +
                            '<br>Longitude ' + point[1].toFixed(7), {{maxWidth: 320}});
                    }}
                    fix.numbers.push(number);
                    if (fix.numbers.length > 1) {{
                        fix.dot.setTooltipContent(track.prefix + fix.numbers[0] + ' +' + (fix.numbers.length - 1));
                    }}
                    if (number === track.lastNumber + 1) {{
                        if (!track.segment) {{
                            track.segment = L.polyline([track.lastPoint], {{
                                color: node ? track.color : '#d93665', weight: 3, opacity: 0.9,
                                interactive: false, smoothFactor: 0
                            }}).addTo(map.trackLine);
                            track.segment.trackerId = node;
                            track.segment.bringToBack();
                        }}
                        track.segment.addLatLng(point);
                    }} else {{
                        track.segment = null;
                    }}
                    track.lastNumber = number;
                    track.lastPoint = point;
                    map.lastPoint = point;
                }}
                if ({json.dumps(follow)} && map.lastPoint) {{
                    if (multi && map.tracks.size > 1) {{
                        const latest = Array.from(map.tracks.values(), t => t.lastPoint);
                        if (map.receiverPin) latest.push(map.receiverPin.getLatLng());
                        if (latest.some(p => !map.getBounds().contains(p))) {{
                            map.fitBounds(latest, {{padding: [45, 45], maxZoom: map.getZoom()}});
                        }}
                    }} else {{
                        map.panInside(map.lastPoint, {{padding: [35, 40], animate: false}});
                    }}
                }}
            }})();
        """)

    def update_overlays(self):
        # Leaflet keeps number labels in a separate pane from clickable popups.
        display = '' if self.labels.isChecked() else 'none'
        self.page().runJavaScript(f"""
            (() => {{
                const map = window[{json.dumps(self.map_name)}];
                if (!map) return;
                map.getPane('tooltipPane').style.display = {json.dumps(display)};
                if (!map.trackLine) return;
                if ({json.dumps(self.track.isChecked())}) {{
                    map.trackLine.addTo(map).bringToBack();
                }} else {{
                    map.trackLine.remove();
                }}
            }})();
        """)

    def request_imagery_key(self):
        """Store an entered key in the OS vault and return it for the current run."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Hybrid map")
        layout = QVBoxLayout(dialog)
        instructions = QLabel(
            '<a href="https://cloud.maptiler.com/account/keys/">Get a MapTiler API key</a>'
            '<br>Sign in or create an account, then paste your key below.'
        )
        instructions.setOpenExternalLinks(True)
        layout.addWidget(instructions)
        entry = QLineEdit()
        entry.setPlaceholderText("MapTiler API key")
        entry.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(entry)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        entry.setFocus()
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        key = entry.text().strip() if accepted else ""
        dialog.deleteLater()
        if key:
            try:
                credential_store().set_password(KEY_SERVICE, KEY_ACCOUNT, key)
            except Exception:
                # Native vault errors vary by platform and can include sensitive details.
                QMessageBox.warning(
                    self, "Key available for this session",
                    "Could not save the key. Check that keyring is installed and "
                    "your system credential store is unlocked.",
                )
        return key

    def replace_key(self):
        key = self.request_imagery_key()
        if key:
            self.imagery_key = key
            if self.hybrid.isChecked():
                self.toggle_hybrid(True)

    def toggle_hybrid(self, checked):
        if checked and not self.imagery_key:
            try:
                self.imagery_key = credential_store().get_password(KEY_SERVICE, KEY_ACCOUNT)
            except Exception:
                # Keep Street usable even when the OS vault is locked or unavailable.
                self.imagery_key = None
            if not self.imagery_key:
                self.imagery_key = self.request_imagery_key()
            self.change_key.setVisible(bool(self.imagery_key))
            if not self.imagery_key:
                self.hybrid.setChecked(False)
                return

        # Swap just the tile layer so the map keeps its viewport and selection.
        url = ("https://api.maptiler.com/maps/hybrid-v4/256/{z}/{x}/{y}.png?key="
               + quote(self.imagery_key, safe=""))
        attribution = (
            '<a href="https://www.maptiler.com/" target="_blank">'
            '<img src="https://api.maptiler.com/resources/logo.svg" height="22" alt="MapTiler"></a> '
            '<a href="https://www.maptiler.com/copyright/" target="_blank">&copy; MapTiler</a> '
            '<a href="https://www.openstreetmap.org/copyright" target="_blank">&copy; OpenStreetMap contributors</a>'
        )
        self.page().runJavaScript(f"""
            (() => {{
                const map = window[{json.dumps(self.map_name)}];
                const street = window[{json.dumps(self.street_name)}];
                if (!map || !street) return;
                if ({json.dumps(checked)}) {{
                    const url = {json.dumps(url)};
                    if (map.hybridTiles && map.hybridUrl !== url) {{
                        map.hybridTiles.remove();
                        map.hybridTiles = null;
                    }}
                    if (!map.hybridTiles) {{
                        map.hybridUrl = url;
                        map.hybridTiles = L.tileLayer(url, {{
                            maxNativeZoom: 20, maxZoom: 24,
                            attribution: {json.dumps(attribution)}
                        }});
                    }}
                    street.remove();
                    map.hybridTiles.addTo(map);
                }} else {{
                    if (map.hybridTiles) map.hybridTiles.remove();
                    street.addTo(map);
                }}
            }})();
        """)

    def show_map(self, positions):
        try:
            view, self.street_name = build_map(positions)
            html = view.get_root().render()
            if self.map_server is None:
                self.map_server = MapServer()
            self.map_name = view.get_name()
            self.capture_url = QUrl(self.map_server.publish(html))
            self.setUrl(self.capture_url)
        except (ImportError, OSError, ValueError) as exc:
            self.unavailable.emit(f"Could not open map: {exc}")
            return
        if not self.wait_for_map:
            self.show()

    def select_reception(self, number):
        """Highlight the given CSV row, or clear the ring for None."""
        self.selected_number = number
        self.highlight_map()
        self.update_distance()

    def highlight_map(self):
        if self.map_name is None:
            return
        # A separate ring preserves the original dot and its grouped popup.
        # Only generated names, row numbers and validated coordinates enter JS.
        point = self.locations.get(self.selected_number)
        self.page().runJavaScript(f"""
            (() => {{
                const map = window[{json.dumps(self.map_name)}];
                if (!map) return;
                if (map.selectionRing) map.selectionRing.remove();
                const point = {json.dumps(point)};
                if (!point) return;
                map.panInside(point, {{padding: [35, 40], animate: false}});
                map.selectionRing = L.circleMarker(point, {{
                    radius: 11, color: '#e05216', weight: 4, fill: false, interactive: false
                }}).addTo(map);
                map.selectionRing.bindTooltip('Reception {self.selected_number}', {{
                    permanent: true, direction: 'bottom', offset: [0, 10]
                }});
            }})();
        """)
