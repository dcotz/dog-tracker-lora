"""Live packet console for the combined position app."""

import os
import queue
import re
import time
from collections import deque

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)
from serial.tools import list_ports

from position_logger.position_logger_hmi import (
    BLE_CONTEXT, DISCONNECT_SECONDS, BluetoothScan, NodePicker,
)
from position_logger.monitor_receiver import listen


def conflict(first, second, owner):
    """Check two (Bluetooth, endpoint) selections before either tab opens a radio."""
    if not first or not second:
        return ""
    bluetooth, port = first
    if bluetooth != second[0]:
        return f"{owner} is using another transport. Release it first to avoid opening one radio twice."
    same = port.casefold() == second[1].casefold() if bluetooth else (
        os.path.normcase(os.path.realpath(port)) == os.path.normcase(os.path.realpath(second[1]))
    )
    return f"Receiver in use by {owner}. Release it there first." if same else ""


class RadioMonitor(QWidget):
    """Show a bounded, filterable history without writing packets to disk."""

    def __init__(self, logger):
        super().__init__()
        self.logger = logger
        self.scan = self.process = self.endpoint = None
        self.closing = False
        self.history = deque(maxlen=2000)
        self.names = {}
        self.filter_id = None
        self.timer = QTimer(self)
        self.timer.setInterval(60)
        self.timer.timeout.connect(self.poll)

        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.transport = QComboBox()
        self.transport.addItem("USB serial", False)
        self.transport.addItem("Bluetooth LE", True)
        self.receiver = QComboBox()
        self.receiver.setPlaceholderText("Choose receiver")
        self.refresh = QPushButton("Refresh")
        self.start = QPushButton("Start monitor")
        self.stop = QPushButton("Stop monitor")
        controls.addWidget(self.transport)
        controls.addWidget(self.receiver, 1)
        for button in (self.refresh, self.start, self.stop):
            controls.addWidget(button)

        filters = QHBoxLayout()
        layout.addLayout(filters)
        filters.addWidget(QLabel("Sender"))
        self.picker = NodePicker()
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
        self.current_filter = QLabel("Showing all nodes")
        self.current_filter.setTextFormat(Qt.TextFormat.PlainText)
        filters.addWidget(self.current_filter)
        self.count = QLabel()
        filters.addWidget(self.count)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(self.history.maxlen)
        self.console.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.console.setStyleSheet("background: #12202c; color: #e0e9ef; padding: 8px;")
        layout.addWidget(self.console, 1)
        self.transport.currentIndexChanged.connect(self.discover)
        self.receiver.currentIndexChanged.connect(self.controls)
        self.refresh.clicked.connect(self.discover)
        self.start.clicked.connect(self.begin)
        self.stop.clicked.connect(self.halt)
        self.discover()

    def controls(self):
        idle = self.process is None and self.scan is None and not self.closing
        for widget in (self.transport, self.receiver, self.refresh):
            widget.setEnabled(idle)
        self.start.setEnabled(idle and bool(self.receiver.currentData()))
        self.stop.setEnabled(self.process is not None and self.deadline is None)

    def discover(self):
        self.receiver.clear()
        if self.transport.currentData():
            self.status.setText("Scanning for Meshtastic Bluetooth receivers…")
            self.scan = BluetoothScan()
            self.scan.finished.connect(self.discovered)
            self.scan.start()
        else:
            try:
                for device in sorted(list_ports.comports()):
                    self.receiver.addItem(f"{device.device} — {device.description}", device.device)
                self.available()
            except OSError:
                self.status.setText("Port scan failed. Check USB access and refresh.")
        self.controls()

    def discovered(self):
        scan, self.scan = self.scan, None
        scan.deleteLater()
        if self.closing:
            self.window().close()
            return
        if scan.error:
            self.status.setText("Scan failed. Check Bluetooth permissions and refresh.")
        else:
            for name, address in scan.devices:
                self.receiver.addItem(f"{name} — {address}", address)
            self.available()
        self.controls()

    def available(self):
        self.receiver.setCurrentIndex(0 if self.receiver.count() == 1 else -1)
        self.status.setText("Idle" if self.receiver.count() else "No receivers found. Check the connection and refresh.")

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

    def render_history(self):
        self.console.setPlainText("\n".join(
            line for node, line in self.history if not self.filter_id or node == self.filter_id
        ))
        self.console.verticalScrollBar().setValue(self.console.verticalScrollBar().maximum())

    def begin(self):
        endpoint = self.transport.currentData(), self.receiver.currentData()
        issue = conflict(endpoint, self.logger.active_receiver(), "Record")
        if issue:
            self.status.setText(issue)
            return
        self.deadline = None
        self.error = None
        self.total = self.dropped = 0
        self.history.clear()
        self.names.clear()
        self.picker.clear()
        self.picker.addItem("All nodes", None)
        self.choose(0)
        self.events = BLE_CONTEXT.Queue(maxsize=512)
        self.cancel = BLE_CONTEXT.Event()
        self.process = BLE_CONTEXT.Process(
            target=listen, args=(endpoint[1], endpoint[0], self.events, self.cancel),
        )
        try:
            self.process.start()
        except (OSError, RuntimeError):
            self.events.close()
            self.process.close()
            self.process = None
            self.status.setText("Could not start the receiver process. Retry Start monitor.")
            self.controls()
            return
        self.endpoint = endpoint
        self.status.setText("Connecting…")
        self.started = time.monotonic()
        self.ready = False
        self.controls()
        self.timer.start()

    def halt(self):
        if self.process and self.deadline is None:
            self.deadline = time.monotonic() + DISCONNECT_SECONDS
            self.cancel.set()
            self.status.setText("Stopping monitor…")
            self.controls()

    def poll(self):
        # Bound both the IPC backlog and the work per GUI tick. Batch text
        # insertion so one burst does not enqueue thousands of Qt signals.
        lines = []
        for _ in range(128):
            try:
                event, data, dropped = self.events.get_nowait()
            except (queue.Empty, EOFError, OSError):
                break
            self.dropped = max(self.dropped, dropped)
            if event == "error":
                self.error = f"Connection failed or lost ({data}). Check receiver access and retry."
            elif event == "closing":
                self.halt()
            elif self.deadline is None and event == "ready":
                self.ready = True
                for node, name in data.items():
                    self.remember(node, name)
            elif self.deadline is None and event == "packet":
                node, name, line = data
                self.total += 1
                self.remember(node, name)
                self.history.append((node, line))
                if not self.filter_id or self.filter_id == node:
                    lines.append(line)
        if lines:
            self.console.appendPlainText("\n".join(lines))
        self.count.setText(f"{self.total} packets • {self.dropped} dropped")
        if not self.process.is_alive():
            self.finish()
        elif self.deadline is not None:
            if time.monotonic() >= self.deadline:
                # This isolated process owns no CSV or Record connection.
                self.process.kill()
                self.error = self.error or "Stopped after receiver cleanup timed out."
                self.timer.stop()
                QTimer.singleShot(100, self.reap)
        elif self.ready:
            self.status.setText(f"Listening on {self.endpoint[1]} • Local time • In memory only")
        else:
            self.status.setText(f"Connecting… {int(time.monotonic() - self.started)}s")

    def reap(self):
        if self.process.is_alive():
            QTimer.singleShot(100, self.reap)
        else:
            self.finish()

    def finish(self):
        self.timer.stop()
        if self.deadline is None and not self.error:
            self.error = "Receiver worker exited unexpectedly. Retry Start monitor."
        self.process.join()
        self.process.close()
        self.events.close()
        self.endpoint = self.process = None
        self.status.setText(self.error or "Stopped")
        self.controls()
        if self.closing:
            self.window().close()

    def request_close(self):
        """Delay window destruction until discovery and the worker have exited."""
        self.closing = True
        self.halt()
        self.controls()
        return self.scan is None and self.process is None
