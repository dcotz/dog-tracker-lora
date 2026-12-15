"""Browse a local position logger CSV and plot reception gaps and map reported positions."""

import csv
import json
import math
import os
import statistics
import secrets
import threading
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote
from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QHBoxLayout, QLabel,
    QCheckBox, QDialog, QDialogButtonBox, QLineEdit, QMessageBox, QPushButton,
    QSplitter, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator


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


def read_capture(path):
    """Return original header and rows plus one gap per reception, in file order."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if not {"received_utc", "gap_s"}.issubset(header):
            raise ValueError("Choose a logger CSV containing received_utc and gap_s.")
        if len(set(header)) != len(header):
            raise ValueError("The CSV contains duplicate column names.")
        gap_column = header.index("gap_s")
        rows = []
        gaps = []
        for row in reader:
            if not row:
                continue
            if len(row) != len(header):
                raise ValueError(f"Unexpected column count on line {reader.line_num}.")
            # Preserve the logger's monotonic measurement even if the host clock changed.
            # NaN breaks the line across missing intervals instead of drawing a zero.
            value = row[gap_column].strip()
            gap = math.nan
            if rows and value.upper() not in ("", "NA"):
                try:
                    gap = float(value)
                except ValueError:
                    raise ValueError(f"Invalid gap_s on line {reader.line_num}.") from None
                if not math.isfinite(gap) or gap < 0:
                    raise ValueError(f"Invalid gap_s on line {reader.line_num}.")
            rows.append(row)
            gaps.append(gap)
    return header, rows, gaps


def group_positions(header, rows):
    """Index valid coordinate pairs by their original one-based reception numbers."""
    if not {"latitude_deg", "longitude_deg"}.issubset(header):
        return {}
    lat_index = header.index("latitude_deg")
    lon_index = header.index("longitude_deg")
    positions = {}
    for number, row in enumerate(rows, start=1):
        try:
            lat = float(row[lat_index])
            lon = float(row[lon_index])
        except ValueError:
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            positions.setdefault((lat, lon), []).append(number)
    return positions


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
    view = folium.Map(location=points[0], tiles=None, zoom_start=19,
                      max_zoom=24, control_scale=True)
    # Switch only base layers so marker popups, selection and zoom survive changes.
    street = folium.TileLayer(
        tiles="https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        attr='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        name="Street", overlay=False, max_native_zoom=19, max_zoom=24,
    ).add_to(view)
    if len(points) > 1:
        view.fit_bounds(points, padding=(45, 45), max_zoom=23)

    for (lat, lon), numbers in positions.items():
        # Keep identical fixes together. Offsetting them would invent GPS drift.
        label = str(numbers[0])
        if len(numbers) > 1:
            label += f" +{len(numbers) - 1}"
        details = (f"<b>Receptions</b> {', '.join(map(str, numbers))}<br>"
                   f"Latitude {lat:.7f}<br>Longitude {lon:.7f}")
        folium.CircleMarker(
            location=(lat, lon), radius=6, color="white", weight=2,
            fill=True, fill_color="#086b83", fill_opacity=1,
            tooltip=folium.Tooltip(label, permanent=True, direction="top"),
            popup=folium.Popup(details, max_width=320),
        ).add_to(view)
    return view, street.get_name()


def position_summary(positions):
    """Report the spherical mean and horizontal RMS radius of valid receptions."""
    if not positions:
        return "Mean position unavailable • No valid coordinates"

    # Average unit vectors so points across the date line stay close together.
    # A shared map dot still contributes once per reception.
    vectors = []
    for (latitude, longitude), numbers in positions.items():
        lat, lon = math.radians(latitude), math.radians(longitude)
        vector = (math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat))
        vectors.append((vector, len(numbers)))

    count = sum(weight for _, weight in vectors)
    total = [math.fsum(vector[i] * weight for vector, weight in vectors) for i in range(3)]
    length = math.hypot(*total)
    if length < count * 1e-12:
        return "Mean position undefined • No unique centre"
    centre = tuple(component / length for component in total)
    x, y, z = centre
    lat = math.degrees(math.atan2(z, math.hypot(x, y)))
    lon = math.degrees(math.atan2(y, x))
    mean = f"Mean lat/lon   {lat:.7f}°, {lon:.7f}°"
    if count == 1:
        return mean + "\nGPS spread requires two positions"

    # Chord distance retains precision for fixes only centimetres apart.
    earth_radius_m = 6_371_008.8
    squared_distances = []
    for vector, weight in vectors:
        half_chord = min(1.0, math.dist(vector, centre) / 2)
        distance = 2 * earth_radius_m * math.asin(half_chord)
        squared_distances.append(weight * distance ** 2)
    radius = math.sqrt(math.fsum(squared_distances) / count)
    return mean + f"\nGPS spread (RMS radius)   {radius:.2f} m"


class Viewer(QWidget):
    """Show reception timing, a resizable map and the raw rows in one window."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Position receptions")
        self.resize(1200, 780)
        self.map_server = None
        self.settings = QSettings("dog-tracker-lora", "position-viewer")
        self.imagery_key = os.getenv("MAPTILER_API_KEY", "").strip()
        self.environment_key = bool(self.imagery_key)
        self.map_name = None
        self.locations = {}

        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        open_button = QPushButton("Open CSV…")
        open_button.clicked.connect(self.open_csv)
        bar.addWidget(open_button)
        self.filename = QLabel("Choose a position logger CSV")
        self.filename.setTextFormat(Qt.TextFormat.PlainText)
        bar.addWidget(self.filename, 1)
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

        panes = QSplitter(Qt.Orientation.Vertical)
        layout.addWidget(panes, 1)
        self.charts = QSplitter(Qt.Orientation.Horizontal)
        panes.addWidget(self.charts)
        figure = Figure(figsize=(6, 4), dpi=100, layout="constrained")
        self.axes = figure.add_subplot()
        self.canvas = FigureCanvasQTAgg(figure)
        self.charts.addWidget(self.canvas)
        self.map_view = QWebEngineView()
        # Replay a selection made while Leaflet was still loading.
        self.map_view.loadFinished.connect(self.map_loaded)
        self.charts.addWidget(self.map_view)
        self.charts.setChildrenCollapsible(False)
        self.map_view.hide()

        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.itemSelectionChanged.connect(self.highlight_selection)
        self.table.verticalHeader().hide()
        lower = QSplitter(Qt.Orientation.Horizontal)
        panes.addWidget(lower)
        lower.addWidget(self.table)
        panel = QWidget()
        stats = QVBoxLayout(panel)
        stats.setContentsMargins(10, 4, 6, 0)
        self.position_stats = QLabel()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.gap_stats = QLabel()
        stats.addWidget(self.position_stats)
        stats.addWidget(self.summary)
        stats.addWidget(self.gap_stats)
        histogram = Figure(figsize=(4, 2), dpi=100, layout="constrained")
        self.histogram = histogram.add_subplot()
        stats.addWidget(FigureCanvasQTAgg(histogram), 1)
        lower.addWidget(panel)
        lower.setSizes([740, 440])
        panes.setSizes([400, 310])
        self.plot([], {})

    def open_csv(self):
        data_dir = Path(__file__).resolve().parents[1] / "position_logger" / "data"
        folder = Path(self.settings.value("csvFolder", str(Path.home()), type=str))
        # Migrate the former home-folder default while retaining custom folders.
        if folder == Path.home() or not folder.is_dir():
            folder = data_dir if data_dir.is_dir() else Path.home()
        name, _ = QFileDialog.getOpenFileName(
            self, "Open position log", str(folder), "CSV files (*.csv)"
        )
        if not name:
            return
        path = Path(name)
        try:
            header, rows, gaps = read_capture(path)
        except (OSError, ValueError, csv.Error) as exc:
            QMessageBox.warning(self, "Could not open capture", str(exc))
            return

        self.settings.setValue("csvFolder", str(path.parent))
        self.change_key.hide()
        # A new capture must never display the previous capture's locations.
        self.map_name = None
        self.table.clearSelection()
        self.labels.setEnabled(False)
        self.track.setEnabled(False)
        self.hybrid.setEnabled(False)
        self.map_view.stop()
        self.map_view.hide()
        self.map_view.setUrl(QUrl("about:blank"))
        if self.map_server is not None:
            self.map_server.pages.clear()
        positions = group_positions(header, rows)
        self.locations = {number: point for point, numbers in positions.items() for number in numbers}
        mapped = len(self.locations)
        self.filename.setText(f"{path.name}    •    {mapped}/{len(rows)} with coordinates")
        self.table.clear()
        self.table.setColumnCount(len(header) + 1)
        self.table.setHorizontalHeaderLabels(["Reception", *header])
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            for column, value in enumerate([str(index + 1), *row]):
                self.table.setItem(index, column, QTableWidgetItem(value))
        self.table.resizeColumnsToContents()
        self.table.scrollToTop()
        self.table.horizontalScrollBar().setValue(0)
        self.plot(gaps, positions)
        if positions:
            self.show_map(positions)

    def map_loaded(self, ok):
        if ok and self.map_name is not None:
            self.hybrid.setEnabled(True)
            self.change_key.setVisible(bool(self.imagery_key) and not self.environment_key)
            self.toggle_hybrid(self.hybrid.isChecked())
            self.labels.setEnabled(True)
            self.prepare_track()
            self.update_overlays()
            self.highlight_map()

    def prepare_track(self):
        # Map dots group equal coordinates. Restore CSV order for return visits
        # and break the line wherever a reception has no usable coordinates.
        segments = []
        previous = None
        for number in sorted(self.locations):
            if previous is None or number != previous + 1:
                segments.append([])
            segments[-1].append(self.locations[number])
            previous = number
        segments = [segment for segment in segments if len(segment) > 1]
        self.track.setEnabled(bool(segments))
        if segments:
            self.map_view.page().runJavaScript(f"""
                (() => {{
                    const map = window[{json.dumps(self.map_name)}];
                    if (!map || map.trackLine) return;
                    map.trackLine = L.polyline({json.dumps(segments)}, {{
                        color: '#d93665', weight: 3, opacity: 0.9,
                        interactive: false, smoothFactor: 0
                    }});
                }})();
            """)

    def update_overlays(self):
        # Leaflet keeps number labels in a separate pane from clickable popups.
        display = '' if self.labels.isChecked() else 'none'
        self.map_view.page().runJavaScript(f"""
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
        self.map_view.page().runJavaScript(f"""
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
            self.map_view.setUrl(QUrl(self.map_server.publish(html)))
        except (ImportError, OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not open map", str(exc))
            return
        self.map_view.show()
        self.charts.setSizes([1_000, 1_000])

    def highlight_selection(self):
        rows = self.table.selectionModel().selectedRows()
        self.selected_number = rows[0].row() + 1 if rows else None
        self.highlight.set_data([], [])
        if self.selected_number is not None:
            gap = self.gaps[self.selected_number - 1]
            if math.isfinite(gap):
                self.highlight.set_data([self.selected_number], [gap])
        self.canvas.draw_idle()
        self.highlight_map()

    def highlight_map(self):
        if self.map_name is None:
            return
        # A separate ring preserves the original dot and its grouped popup.
        # Only generated names, row numbers and validated coordinates enter JS.
        point = self.locations.get(self.selected_number)
        self.map_view.page().runJavaScript(f"""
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

    def plot_histogram(self, valid):
        ax = self.histogram
        ax.clear()
        if valid:
            ax.set_axis_on()
            mean = statistics.fmean(valid)
            spread = f"{statistics.pstdev(valid):.3f} s" if len(valid) > 1 else "N/A"
            self.gap_stats.setText(f"Mean gap   {mean:.3f} s    •    Std dev   {spread}")
            bins = min(30, math.ceil(math.sqrt(len(valid)))) if min(valid) < max(valid) else 1
            ax.hist(valid, bins=bins, color="#086b83", edgecolor="white")
            ax.set(xlabel="Reception gap (seconds)", ylabel="Count")
            ax.yaxis.set_major_locator(MaxNLocator(integer=True))
            ax.ticklabel_format(axis="x", useOffset=False)
        else:
            self.gap_stats.setText("No measured reception gaps")
            ax.set_axis_off()
        ax.figure.canvas.draw_idle()

    def plot(self, gaps, positions):
        ax = self.axes
        ax.clear()
        ax.set(xlabel="Reception number", ylabel="Gap (seconds)")
        ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax.grid(axis="y", color="#dce4ec")
        valid = [gap for gap in gaps if math.isfinite(gap)]
        self.position_stats.setText(position_summary(positions))
        self.plot_histogram(valid)
        summary = f"{len(gaps)} receptions   •   {len(valid)} measured gaps"
        if valid:
            summary += (f"\nMedian {statistics.median(valid):.2f} s"
                        f"   •   Min {min(valid):.2f} s   •   Max {max(valid):.2f} s")
            ax.plot(range(1, len(gaps) + 1), gaps, "o-", color="#086b83", markersize=4)
            # Keep endpoint markers visible as the number of receptions grows.
            padding = max(0.1, (len(gaps) - 1) * 0.025)
            ax.set_xlim(1 - padding, len(gaps) + padding)
            ax.set_ylim(bottom=0, top=max(valid) * 1.18 or 1.0)
        else:
            ax.text(0.5, 0.5, "No measured intervals to display", ha="center",
                    va="center", transform=ax.transAxes)
            ax.set_xticks([])
            ax.set_yticks([])
        self.gaps = gaps
        self.selected_number = None
        self.highlight, = ax.plot([], [], "o", markersize=11, markerfacecolor="none",
                                  markeredgecolor="#e05216", markeredgewidth=2.5,
                                  zorder=5, clip_on=False)
        # The empty, unclipped selection ring can reserve space at the canvas
        # origin. Only the axes and their labels should determine plot margins.
        self.highlight.set_in_layout(False)
        self.summary.setText(summary)
        self.canvas.draw_idle()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Viewer()
    window.show()
    try:
        app.exec()
    finally:
        if window.map_server is not None:
            window.map_server.shutdown()
            window.map_server.server_close()
