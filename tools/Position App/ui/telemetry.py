"""Read-only session dashboard for receiver and selected node measurements."""

import re
from datetime import datetime, timezone

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from shared.node_picker import NodePicker
from shared.packet_format import clean

COLUMNS = ("Node", "Battery", "External power", "Battery received", "Last GPS position", "Position received")


def timestamp(received, now):
    """Show the local callback time alongside an age, never date cached data as live."""
    if received is None:
        return "Cached • age unknown"
    seconds = max(0, int((now - received).total_seconds()))
    age = f"{seconds} s" if seconds < 60 else f"{seconds // 60} min"
    return f"{received.astimezone():%Y-%m-%d %H:%M:%S}\n{age} ago"


def values(label, sample, now):
    level = sample.level
    charge = f"{level}%" if level is not None and level <= 100 else "—"
    power = "Unknown" if level is None else ("Powered" if level > 100 else "Not indicated")
    battery_time = timestamp(sample.battery_at, now) if level is not None else "—"
    location = "No fix" if sample.no_fix else "Waiting"
    position_time = "—"
    if sample.point is not None:
        lat, lon = sample.point
        location = f"{lat:.7f}, {lon:.7f}"
        if sample.no_fix:
            location += "\nNo fix • last known"
        elif sample.fix_at:
            location += f"\nFix {sample.fix_at.astimezone():%Y-%m-%d %H:%M:%S}"
        position_time = timestamp(sample.position_at, now)
    return label, charge, power, battery_time, location, position_time


def table():
    grid = QTableWidget(0, len(COLUMNS))
    grid.setHorizontalHeaderLabels(COLUMNS)
    grid.verticalHeader().hide()
    grid.verticalHeader().setDefaultSectionSize(58)
    grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    grid.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    grid.setAlternatingRowColors(True)
    for index, width in enumerate((195, 86, 145, 180, 240, 180)):
        grid.setColumnWidth(index, width)
    grid.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    grid.horizontalHeader().setMinimumSectionSize(85)
    return grid


class Telemetry(QWidget):
    """Keep the local node pinned and refresh only the chosen session's snapshots."""

    def __init__(self):
        super().__init__()
        self.receiver = QComboBox()
        self.node = NodePicker()
        self.add = QPushButton("Add")
        self.remove = QPushButton("Remove selected")
        self.local = table()
        self.local.setFixedHeight(110)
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
        controls.addWidget(self.remove)
        layout.addLayout(controls)
        layout.addWidget(self.status)
        layout.addWidget(self.remote, 1)
        layout.addWidget(QLabel("Local time • Battery and GPS update independently • Cached readings have no known receipt time"))

        self.receiver.currentIndexChanged.connect(self.change_receiver)
        self.add.clicked.connect(self.add_node)
        self.remove.clicked.connect(self.remove_node)
        self.remote.itemSelectionChanged.connect(self.update_remove)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.change_receiver()

    def change_receiver(self):
        self.revision = -1
        self.names.clear()
        self.node.clear()
        self.local.setRowCount(0)
        self.remote.setRowCount(0)
        self.status.setText("Search by short name or enter a full node ID, then click Add.")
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
            self.status.setText("Choose a sender or enter eight hexadecimal digits, e.g. !1234abcd.")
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
        if not ready:
            self.local.setRowCount(0)
            self.remote.setRowCount(0)
            self.status.setText("Connect on Radio, then choose a receiver.")
            self.update_remove()
            return
        if self.revision != session.revision:
            self.revision = session.revision
            self.names = {key: clean(name) if isinstance(name, str) else ""
                          for key, name in session.directory().items()}
            # Keep partially typed searches intact when another sender appears.
            text = self.node.currentText()
            self.node.clear()
            for node in sorted(self.names, key=lambda key: self.label(key).casefold()):
                if node != session.local_id:
                    self.node.addItem(self.label(node), node)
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
        self.update_remove()
