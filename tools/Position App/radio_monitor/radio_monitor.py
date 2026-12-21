"""Bounded, local display of a shared receiver's packet stream."""

import queue
import re
from collections import deque

from meshtastic.protobuf.portnums_pb2 import PortNum
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from ui.desktop import SPACING, console_header
from shared.node_picker import NodePicker
from shared.packet_format import LABELS, clean, packet_row


# Reuse the formatter's groups so both text encodings match one selection.
# Keep the list bounded by the installed SDK, never by arbitrary radio input.
COMMON_TYPES = {
    **LABELS,
    "Encrypted": "Encrypted",
    "NODEINFO_APP": "Node info",
    "ROUTING_APP": "Routing",
    "WAYPOINT_APP": "Waypoint",
    "TRACEROUTE_APP": "Traceroute",
}
EXTRA_PORTS = sorted(set(PortNum.keys()) - COMMON_TYPES.keys() - {"UNKNOWN_APP", "MAX"})
FILTER_KEYS = {**COMMON_TYPES, **{port: port for port in EXTRA_PORTS}}


class RadioMonitor(QWidget):
    """Filter an independent subscription without affecting another consumer."""

    def __init__(self):
        super().__init__()
        self.session = None
        self.subscription = None
        self.history = deque(maxlen=2000)
        self.names = {}
        self.filter_id = None
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.poll)

        layout = QVBoxLayout(self)
        layout.setSpacing(SPACING)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.receiver = QComboBox()
        self.receiver.setPlaceholderText("Connect a receiver on Radio")
        self.start = QPushButton("Start monitor")
        self.stop = QPushButton("Stop monitor")
        controls.addWidget(QLabel("Connected receiver"))
        controls.addWidget(self.receiver, 1)
        controls.addWidget(self.start)
        controls.addWidget(self.stop)

        filters = QHBoxLayout()
        layout.addLayout(filters)
        filters.addWidget(QLabel("Sender"))
        self.picker = NodePicker()
        self.picker.setToolTip("Bold senders sent packets during this connection.")
        self.picker.setMinimumWidth(240)
        self.picker.addItem("All nodes", None)
        self.picker.lineEdit().setPlaceholderText("Search short name or !nodeid")
        self.picker.activated.connect(self.choose)
        self.picker.completer().activated[str].connect(self.completed)
        self.picker.lineEdit().returnPressed.connect(self.typed)
        self.picker.lineEdit().textEdited.connect(self.searching)
        filters.addWidget(self.picker, 1)
        reset = QPushButton("All nodes")
        reset.clicked.connect(lambda: self.choose(0))
        filters.addWidget(reset)
        self.kind = QComboBox()
        self.kind.addItem("All messages", None)
        for key in dict.fromkeys(COMMON_TYPES.values()):
            self.kind.addItem(key, key)
        self.kind.addItem("Other", "Other")
        self.kind.insertSeparator(self.kind.count())
        for port in EXTRA_PORTS:
            self.kind.addItem(port.removesuffix("_APP").replace("_", " ").title(), port)
        self.kind.setToolTip("Other shows unknown or unrecognised application ports.")
        self.kind.setAccessibleName("Message type")
        self.kind.setMaximumWidth(220)
        self.kind.currentIndexChanged.connect(self.render_history)
        filters.addWidget(self.kind)
        self.current_filter = QLabel("Showing all nodes")
        self.current_filter.setTextFormat(Qt.TextFormat.PlainText)
        filters.addWidget(self.current_filter)
        self.count = QLabel()
        filters.addWidget(self.count)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(self.history.maxlen)
        layout.addLayout(console_header(self.status, self.console, self.clear_visible))
        layout.addWidget(self.console, 1)
        self.receiver.currentIndexChanged.connect(self.controls)
        self.start.clicked.connect(self.begin)
        self.stop.clicked.connect(self.halt)
        self.controls()

    def controls(self):
        idle = self.subscription is None
        self.receiver.setEnabled(idle)
        self.start.setEnabled(idle and self.receiver.currentData() is not None)
        self.stop.setEnabled(not idle)

    def remember(self, node, name):
        if not node or (node in self.names and (not name or name == self.names[node])):
            return
        self.names[node] = name
        label = f"{name} - {node}" if name else node
        index = self.picker.findData(node)
        if index < 0:
            self.picker.addItem(label, node)
        else:
            self.picker.setItemText(index, label)

    def searching(self, text):
        if not text.strip():
            self.filter_id = None
            self.current_filter.setText("Showing all nodes")
            self.render_history()

    def completed(self, label):
        index = self.picker.findText(label)
        if index >= 0:
            self.choose(index)

    def typed(self):
        text = self.picker.currentText().strip().casefold()
        if not text or text == "all nodes":
            self.choose(0)
            return
        if re.fullmatch(r"![0-9a-f]{8}", text):
            self.remember(text, "")
            self.choose(self.picker.findData(text))
            return
        matches = [i for i in range(1, self.picker.count())
                   if text in self.picker.itemText(i).casefold()]
        if len(matches) == 1:
            self.choose(matches[0])

    def choose(self, index):
        self.picker.setCurrentIndex(index)
        self.picker.setEditText(self.picker.itemText(index))
        self.filter_id = self.picker.itemData(index)
        self.current_filter.setText(f"Showing {self.filter_id or 'all nodes'}")
        self.render_history()

    def matches(self, node, port):
        """Apply the same ID and application filters to history and live rows."""
        kind = self.kind.currentData()
        return (not self.filter_id or self.filter_id == node) and (
            kind is None or kind == FILTER_KEYS.get(port, "Other")
        )

    def render_history(self):
        self.console.setPlainText("\n".join(
            line for node, port, line in self.history if self.matches(node, port)
        ))
        self.console.verticalScrollBar().setValue(self.console.verticalScrollBar().maximum())

    def begin(self):
        session = self.receiver.currentData()
        if not session or not session.ready:
            self.status.setText("Connect a receiver on Radio first.")
            return
        if session.downloading_nodes:
            self.status.setText("Wait for the node download before starting Monitor.")
            return
        try:
            self.subscription = session.subscribe(capacity=512)
        except ConnectionError as exc:
            self.status.setText(str(exc))
            return
        self.session = session
        self.total = 0
        # A new subscription has its own time boundary. Clear the old sender
        # directory too, since the user may have chosen a different receiver.
        self.history.clear()
        self.kind.setCurrentIndex(0)
        self.names.clear()
        self.picker.clear()
        self.picker.addItem("All nodes", None)
        self.choose(0)
        self.revision = -1
        self.activity_revision = -1
        self.status.setText(f"Listening on {session.label} • Local time • In memory only")
        self.controls()
        self.timer.start()

    def clear_visible(self):
        # Filters rebuild the console from history. Retain hidden rows and leave
        # pending subscription messages and cumulative counters untouched.
        self.history = deque(
            (row for row in self.history if not self.matches(*row[:2])),
            maxlen=self.history.maxlen,
        )
        self.console.clear()

    def halt(self):
        self.timer.stop()
        if self.subscription is not None:
            self.session.unsubscribe(self.subscription)
            self.subscription = None
            self.session = None
            self.status.setText("Stopped")
        self.controls()

    def poll(self):
        if not self.session.ready:
            error = self.session.error
            self.halt()
            self.status.setText(error or "Receiver disconnected")
            return
        if self.revision != self.session.revision:
            self.revision = self.session.revision
            self.directory = self.session.directory()
            for node, name in self.directory.items():
                if name:
                    self.remember(node, clean(name))

        if self.activity_revision != self.session.activity_revision:
            self.activity_revision = self.session.activity_revision
            heard = self.session.packet_senders()
            for node in sorted(heard):
                self.remember(node, "")
            self.picker.highlight_senders(heard)

        # Formatting and filtering run only on this bounded display queue.
        lines = []
        for _ in range(128):
            try:
                _, received, packet = self.subscription.events.get_nowait()
            except queue.Empty:
                break
            node, name, port, line = packet_row(packet, self.directory, received)
            self.total += 1
            self.remember(node, name)
            self.history.append((node, port, line))
            if self.matches(node, port):
                lines.append(line)
        if lines:
            self.console.appendPlainText("\n".join(lines))
        self.count.setText(f"{self.total} packets • {self.subscription.dropped} dropped")
