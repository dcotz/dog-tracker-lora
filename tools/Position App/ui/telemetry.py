"""Read-only session dashboard for receiver and selected node measurements."""

import re
from datetime import datetime, timezone

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from shared.node_picker import NodePicker
from shared.packet_format import clean

COLUMNS = ("Node", "Battery / power", "Battery received", "GPS position")


class BatteryDelegate(QStyledItemDelegate):
    """Keep the text accessible while drawing the same gauge in both tables."""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        label = opt.text
        opt.text = ""
        opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        selected = opt.state & QStyle.StateFlag.State_Selected
        ink = opt.palette.highlightedText().color() if selected else opt.palette.text().color()
        paper = QColor("black" if ink.lightness() > 127 else "white")
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(opt.rect.center().x() - 36, opt.rect.center().y() - 14)
        body = QRectF(0, 0, 66, 28)
        painter.setPen(QPen(ink, 2.4))
        painter.setBrush(paper)
        painter.drawRoundedRect(body, 6, 6)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawRoundedRect(QRectF(68, 8, 4, 12), 2, 2)
        if label == "Powered":
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                                           [(37, 2), (24, 16), (32, 16), (29, 26), (42, 12), (34, 12)]]))
        else:
            font = opt.font
            font.setBold(True)
            font.setPixelSize(15)
            painter.setFont(font)
            painter.setPen(ink)
            text = "?" if label == "Unknown" else label
            painter.drawText(body, Qt.AlignmentFlag.AlignCenter, text)
            if label.endswith("%"):
                # Reverse the text colour over the filled part, even mid-digit.
                fill = QRectF(3, 3, 60 * int(label[:-1]) / 100, 22)
                painter.fillRect(fill, ink)
                painter.setClipRect(fill, Qt.ClipOperation.IntersectClip)
                painter.setPen(paper)
                painter.drawText(body, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()


def timestamp(received, now):
    """Show the local callback time alongside an age, never date cached data as live."""
    if received is None:
        return "Cached • age unknown"
    seconds = max(0, int((now - received).total_seconds()))
    age = f"{seconds} s" if seconds < 60 else f"{seconds // 60} min"
    return f"{received.astimezone():%Y-%m-%d %H:%M:%S}\n{age} ago"


def values(label, sample, now):
    level = sample.level
    charge = "Unknown" if level is None else ("Powered" if level > 100 else f"{level}%")
    battery_time = timestamp(sample.battery_at, now) if level is not None else "—"
    location = "No fix" if sample.no_fix else "Waiting"
    if sample.point is not None:
        lat, lon = sample.point
        height = "—" if sample.altitude_m is None else f"{sample.altitude_m} m MSL"
        received = timestamp(sample.position_at, now).replace("\n", " • ")
        fix = sample.fix_at.astimezone().strftime("%Y-%m-%d %H:%M:%S") if sample.fix_at else "Unavailable"
        location = (f"{lat:.7f}, {lon:.7f} • Alt {height}\n"
                    f"Last received  {received}\nLast fix  {fix}")
        if sample.no_fix:
            location = "No fix • last known\n" + location
    return label, charge, battery_time, location


def table():
    grid = QTableWidget(0, len(COLUMNS))
    grid.setHorizontalHeaderLabels(COLUMNS)
    grid.verticalHeader().hide()
    grid.setItemDelegateForColumn(1, BatteryDelegate(grid))
    grid.setWordWrap(False)
    grid.verticalHeader().setDefaultSectionSize(4 * grid.fontMetrics().lineSpacing() + 18)
    grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    grid.setAlternatingRowColors(True)
    for index, width in enumerate((175, 140, 190, 425)):
        grid.setColumnWidth(index, width)
    grid.horizontalHeader().setStretchLastSection(True)
    grid.horizontalHeader().setMinimumSectionSize(85)
    return grid


class Telemetry(QWidget):
    """Keep the local node pinned and refresh only the chosen session's snapshots."""

    def __init__(self):
        super().__init__()
        self.receiver = QComboBox()
        self.node = NodePicker()
        self.node.setToolTip("Bold nodes sent telemetry during this connection. Add all selects only those nodes.")
        self.add = QPushButton("Add")
        self.add_all = QPushButton("Add all")
        self.add_all.setToolTip("Add nodes that sent telemetry since this receiver connected.")
        self.remove = QPushButton("Remove selected")
        self.local = table()
        self.local.setFixedHeight(self.local.verticalHeader().defaultSectionSize()
                                  + self.local.horizontalHeader().sizeHint().height() + 26)
        self.remote = table()
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.targets = []
        self.visible = []
        self.names = {}
        self.revision = -1

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Connected receiver"))
        layout.addWidget(self.receiver)
        layout.addWidget(self.local)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Nodes to watch"))
        controls.addWidget(self.node, 1)
        controls.addWidget(self.add)
        controls.addWidget(self.add_all)
        controls.addWidget(self.remove)
        layout.addLayout(controls)
        layout.addWidget(self.status)
        layout.addWidget(self.remote, 1)
        layout.addWidget(QLabel("Local time • Battery and GPS update independently • Cached readings have no known receipt time"))

        self.receiver.currentIndexChanged.connect(self.change_receiver)
        self.add.clicked.connect(self.add_node)
        self.add_all.clicked.connect(self.add_telemetry_senders)
        self.remove.clicked.connect(self.remove_node)
        self.remote.itemSelectionChanged.connect(self.update_remove)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.change_receiver()

    def change_receiver(self):
        self.revision = -1
        self.senders = set()
        self.names.clear()
        self.node.clear()
        self.local.setRowCount(0)
        self.remote.setRowCount(0)
        self.status.setText("Bold nodes sent telemetry during this connection. Add any node by name or ID.")
        self.refresh()

    def update_remove(self):
        self.remove.setEnabled(bool(self.remote.selectedItems()))

    def label(self, node):
        return f"{self.names.get(node) or 'Unnamed'} - {node}"

    def add_node(self):
        # Editable combos may retain a stale index after typing a different ID.
        text = self.node.currentText().strip()
        index = self.node.findText(text)
        node = self.node.itemData(index) if index >= 0 else text.lower()
        if not node or not re.fullmatch(r"!?[0-9a-f]{8}", node):
            self.status.setText("Select a node or enter eight hexadecimal digits, e.g. !1234abcd.")
            return
        node = "!" + node.removeprefix("!")
        session = self.receiver.currentData()
        if not session or not session.ready:
            return
        if node == session.local_id:
            self.status.setText("This receiver is already shown above.")
            return
        if node not in self.targets:
            self.targets.append(node)
        self.node.setCurrentIndex(-1)
        self.node.clearEditText()
        self.status.setText("Select a watched row to remove it. Only this receiver’s readings are shown.")
        self.refresh()
        self.node.setFocus()

    def add_telemetry_senders(self):
        """Append a one-time snapshot without disturbing manual choices or the search."""
        session = self.receiver.currentData()
        if not session or not session.ready:
            return
        # Include first reports arriving between the last UI refresh and this click.
        senders = session.telemetry_senders()
        new = sorted(senders.difference(self.targets), key=lambda node: self.label(node).casefold())
        self.targets.extend(new)
        self.refresh()
        if not senders:
            self.status.setText("No remote telemetry received yet. Try Add all again later.")
        elif not new:
            self.status.setText("Already watching all telemetry senders on this receiver.")
        else:
            self.status.setText(f"Added {len(new)} of {len(senders)} telemetry senders. "
                                "Click Add all again for later arrivals.")

    def remove_node(self):
        row = self.remote.currentRow()
        if row >= 0 and self.remote.selectedItems():
            self.targets.remove(self.visible[row])
            self.remote.removeRow(row)
            self.refresh()

    def refresh(self):
        session = self.receiver.currentData()
        ready = bool(session and session.ready)
        self.node.setEnabled(ready)
        self.add.setEnabled(ready)
        self.add_all.setEnabled(ready)
        if not ready:
            self.local.setRowCount(0)
            self.remote.setRowCount(0)
            self.status.setText("Connect on Radio, then choose a receiver.")
            self.update_remove()
            return
        # A known node's first telemetry packet need not change the directory.
        senders = session.telemetry_senders()
        if self.revision != session.revision or senders != self.senders:
            self.senders = senders
            self.revision = session.revision
            self.names = {key: clean(name) if isinstance(name, str) else ""
                          for key, name in session.directory().items()}
            # Keep partially typed searches intact when another sender appears.
            text = self.node.currentText()
            self.node.clear()
            # FontRole reaches the searchable completion popup without changing the ID or label.
            active_font = self.node.font()
            active_font.setBold(True)
            candidates = (self.names.keys() | senders) - {session.local_id}
            for node in sorted(candidates, key=lambda key: self.label(key).casefold()):
                self.node.addItem(self.label(node), node)
                if node in senders:
                    self.node.setItemData(self.node.count() - 1, active_font, Qt.ItemDataRole.FontRole)
            self.node.setCurrentIndex(-1)
            self.node.setEditText(text)
        self.visible = [node for node in self.targets if node != session.local_id]
        snapshots = session.readings([session.local_id, *self.visible])
        now = datetime.now(timezone.utc)
        for grid, nodes in ((self.local, [session.local_id]), (self.remote, self.visible)):
            grid.setRowCount(len(nodes))
            for row, node in enumerate(nodes):
                label = f"{self.names.get(node) or 'Unnamed'}\n{node}"
                for column, text in enumerate(values(label, snapshots[node], now)):
                    item = grid.item(row, column)
                    if item is None:
                        item = QTableWidgetItem()
                        grid.setItem(row, column, item)
                    if item.text() != text:
                        item.setText(text)
                        item.setToolTip(text)
        self.update_remove()
