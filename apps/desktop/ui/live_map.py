"""One last-known marker per sender across the desktop app's receiver sessions."""

import json

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from shared.packet_format import clean
from shared.position_map import PositionMap


class StationMap(PositionMap):
    """Reuse the shared tiles and toolbar without recording tracks or receiver pins."""

    def __init__(self, bar):
        super().__init__(bar, wait_for_map=True)
        self.distance.hide()
        self.track.hide()
        self.labels.setToolTip("Show node short names or IDs")
        self.points = {}

    def contextMenuEvent(self, event):
        # Manual receiver placement belongs to Log and Review.
        event.accept()

    def finish_loading(self, name, ready):
        super().finish_loading(name, ready)
        if name == self.map_name and self.loaded:
            self.render_nodes(self.points, fit=True)

    def render_nodes(self, changes, *, fit=False):
        """Move existing dots in place. Never interpret radio names as HTML."""
        if not self.loaded:
            return
        self.page().runJavaScript(f"""
            (() => {{
                const map = window[{json.dumps(self.map_name)}];
                if (!map) return;
                if (!map.stationDots) map.stationDots = new Map();
                const dots = map.stationDots;
                for (const [id, [point, name]] of Object.entries({json.dumps(changes)})) {{
                    let dot = dots.get(id);
                    if (!dot) {{
                        dot = L.circleMarker(point, {{
                            radius: 7, color: 'white', weight: 2,
                            fillColor: '#08768a', fillOpacity: 1
                        }}).addTo(map);
                        dots.set(id, dot);
                    }}
                    dot.setLatLng(point);
                    const label = document.createElement('span');
                    label.textContent = name;
                    dot.unbindTooltip().bindTooltip(label, {{
                        permanent: true, direction: 'top', offset: [0, -7]
                    }});
                }}
                if ({json.dumps(fit)} && dots.size) {{
                    map.invalidateSize();
                    map.fitBounds(Array.from(dots.values(), dot => dot.getLatLng()),
                                  {{padding: [45, 45], maxZoom: 17}});
                }}
            }})();
        """)

    def focus_node(self, node):
        if self.loaded:
            point, _ = self.points[node]
            self.page().runJavaScript(
                f"window[{json.dumps(self.map_name)}].panTo({json.dumps(point)})"
            )


class LiveMap(QWidget):
    """Sample immutable receiver snapshots without creating any packet queues."""

    def __init__(self, manager):
        super().__init__()
        self.manager = manager
        self.latest = {}
        self.rows = {}
        self.nodes = []
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.status = QLabel()
        bar.addWidget(self.status)
        self.fit = QPushButton("Fit all")
        self.fit.setEnabled(False)
        self.fit.clicked.connect(lambda: self.map_view.render_nodes({}, fit=True))
        bar.addWidget(self.fit)
        self.reload_button = QPushButton("Reload map")
        self.reload_button.setEnabled(False)
        self.reload_button.clicked.connect(self.reload_map)
        bar.addWidget(self.reload_button)
        self.map_view = StationMap(bar)
        self.map_view.map_ready.connect(self.map_ready)
        self.map_view.unavailable.connect(self.placeholder_error)
        self.placeholder = QLabel("Loading map…")
        self.placeholder.setWordWrap(True)
        content = QHBoxLayout()
        layout.addLayout(content, 1)
        content.addWidget(self.placeholder, 1)
        content.addWidget(self.map_view, 1)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Node", "Last received (local)"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setColumnWidth(0, 116)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setFixedWidth(315)
        self.table.cellClicked.connect(lambda row, column: self.map_view.focus_node(self.nodes[row]))
        content.addWidget(self.table)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(500)

    def reload_map(self):
        """Rebuild the page from retained fixes, even if Leaflet never loaded."""
        self.fit.setEnabled(False)
        self.map_view.reset_capture()
        self.placeholder.setText("Loading map…")
        self.placeholder.show()
        self.map_view.show_map([point for point, _ in self.map_view.points.values()])

    def map_ready(self):
        self.placeholder.hide()
        self.fit.setEnabled(bool(self.nodes))

    def placeholder_error(self, message):
        self.placeholder.setText(message)
        self.placeholder.show()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        if self.map_view.loaded:
            self.map_view.page().runJavaScript(
                f"window[{json.dumps(self.map_view.map_name)}].invalidateSize()"
            )

    def refresh(self):
        # Keep last-known data across disconnects. Only the newest receipt wins
        # when several receivers hear the same sender, regardless of poll order.
        sessions = [s for s in self.manager.sessions.values() if s.ready]
        previous_count = len(self.nodes)
        changes = {}
        for session in sessions:
            directory = session.directory()
            for node, reading in session.readings(session.position_senders()).items():
                stamp = reading.position_at
                if stamp is None or reading.point is None:
                    continue  # Cached fixes have no live receipt time.
                previous = self.latest.get(node)
                point, name = self.map_view.points.get(node, (None, node))
                short = clean(directory.get(node) or "")
                if previous is None or stamp >= previous:
                    point = reading.point
                    name = short or name
                    if stamp != previous:
                        self.latest[node] = stamp
                        self.update_time(node, stamp)
                elif name == node and short:
                    name = short
                if self.map_view.points.get(node) != (point, name):
                    changes[node] = self.map_view.points[node] = (point, name)
                    self.table.item(self.rows[node], 0).setText(name)

        self.status.setText(f"Connected receivers: {len(sessions)} • Last known positions: {len(self.nodes)}")
        # Avoid requesting external tiles before the user opens this tab.
        if self.isVisible() and not self.map_view.map_name:
            self.reload_button.setEnabled(True)
            self.reload_map()
        elif changes:
            self.fit.setEnabled(self.map_view.loaded)
            self.map_view.render_nodes(changes, fit=len(self.nodes) > previous_count)

    def update_time(self, node, stamp):
        if node not in self.rows:
            row = len(self.nodes)
            self.rows[node] = row
            self.nodes.append(node)
            self.table.insertRow(row)
            item = QTableWidgetItem(node)
            item.setToolTip(node)
            self.table.setItem(row, 0, item)
            self.table.setItem(row, 1, QTableWidgetItem())
        local = stamp.astimezone()
        item = self.table.item(self.rows[node], 1)
        item.setText(local.strftime("%Y-%m-%d %H:%M:%S"))
        item.setToolTip(local.isoformat())
