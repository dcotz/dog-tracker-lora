"""Desktop controls for the same serial capture used by position_logger.py."""

import math
import re
import sys
import time
from argparse import Namespace
from datetime import datetime, timezone
from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)
from serial.tools import list_ports

from position_logger import run_logger


class CaptureThread(QThread):
    """Own the serial connection until run_logger has closed both radio and CSV."""

    message = Signal(str)
    ready = Signal(float)
    counts = Signal(int, int)

    def __init__(self, args):
        super().__init__()
        self.args = args
        self.stop = Event()
        self.error = None

    def run(self):
        try:
            run_logger(self.args, self.stop, self.message.emit, self.ready.emit, self.counts.emit)
        except (Exception, SystemExit) as exc:
            self.error = str(exc) or type(exc).__name__


class LoggerWindow(QWidget):
    """Configure one logging run and follow its status without blocking the UI."""

    def __init__(self):
        super().__init__()
        self.worker = None
        self.closing = False
        self.setWindowTitle("Position logger")
        self.resize(900, 560)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)

        ports = QHBoxLayout()
        self.port = QComboBox()
        self.refresh = QPushButton("Refresh")
        self.refresh.clicked.connect(self.scan_ports)
        ports.addWidget(self.port, 1)
        ports.addWidget(self.refresh)
        form.addRow("LilyGo serial port", ports)
        self.node = QLineEdit()
        self.node.setPlaceholderText("!1234abcd")
        form.addRow("Heltec node ID", self.node)
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 525600)
        self.minutes.setValue(20)
        self.minutes.setSuffix(" min")
        form.addRow("Duration", self.minutes)

        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.start_button = QPushButton("Start logging")
        self.start_button.clicked.connect(self.start_logging)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.stop_logging)
        self.stop_button.setEnabled(False)
        controls.addWidget(self.start_button)
        controls.addWidget(self.stop_button)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        controls.addWidget(self.status, 1)
        progress = QHBoxLayout()
        layout.addLayout(progress)
        self.remaining = QProgressBar()
        self.remaining.setRange(0, 100)
        self.remaining.setTextVisible(False)
        self.remaining.setAccessibleName("Recording time remaining")
        self.remaining.setValue(0)
        progress.addWidget(self.remaining, 1)
        self.time_left = QLabel("Time left —")
        progress.addWidget(self.time_left)
        self.timer = QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.update_remaining)
        self.totals = QLabel()
        self.update_counts(0, 0)
        layout.addWidget(self.totals)
        self.output = QLabel("CSV files are saved in your home folder.")
        self.output.setTextFormat(Qt.TextFormat.PlainText)
        self.output.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.output.setWordWrap(True)
        layout.addWidget(self.output)
        layout.addWidget(QLabel("Live diagnostics  •  Green lines come from the selected node"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        self.log.setStyleSheet("background: #12202c; color: #e0e9ef; padding: 6px;")
        layout.addWidget(self.log, 1)
        self.scan_ports()

    def scan_ports(self):
        previous = self.port.currentData()
        self.port.clear()
        self.start_button.setEnabled(False)
        try:
            devices = sorted(list_ports.comports())
        except OSError as exc:
            self.status.setText(f"Port scan failed: {exc}")
            return
        if not devices:
            self.status.setText("No serial ports found. Connect the LilyGo and click Refresh.")
            return
        for device in devices:
            self.port.addItem(f"{device.device} — {device.description}", device.device)
        index = self.port.findData(previous) if previous else -1
        self.port.setCurrentIndex(0 if len(devices) == 1 else index)
        self.port.setPlaceholderText("Select the LilyGo port")
        self.status.setText("Idle")
        self.start_button.setEnabled(True)

    def start_logging(self):
        port = self.port.currentData()
        node = self.node.text().strip().lower()
        if not port:
            self.status.setText("Select the LilyGo serial port.")
            return
        if not re.fullmatch(r"!?[0-9a-f]{8}", node):
            self.status.setText("Enter eight hexadecimal digits, for example !1234abcd.")
            self.node.setFocus()
            return
        node = "!" + node.removeprefix("!")
        self.node.setText(node)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path = Path.home() / f"heltec-position-{stamp}.csv"
        args = Namespace(port=port, node=node, minutes=self.minutes.value(), output=path)
        self.output.setText(f"CSV: {path}")
        self.log.clear()
        self.update_counts(0, 0)
        self.remaining.setValue(0)
        self.time_left.setText("Time left —")
        self.status.setText("Connecting…")
        self.set_running(True)
        self.worker = CaptureThread(args)
        self.worker.message.connect(self.append_message)
        self.worker.ready.connect(self.capture_ready)
        self.worker.counts.connect(self.update_counts)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def set_running(self, running):
        for widget in (self.port, self.node, self.minutes, self.refresh, self.start_button):
            widget.setEnabled(not running)
        self.stop_button.setEnabled(running)

    @Slot(int, int)
    def update_counts(self, packets, saved):
        self.totals.setText(f"Packets from selected node: {packets}    •    Unique positions saved: {saved}")

    @Slot(float)
    def capture_ready(self, deadline):
        if not self.worker.stop.is_set():
            self.deadline = deadline
            self.duration = self.worker.args.minutes * 60
            self.update_remaining()
            self.timer.start()
            self.status.setText(f"Logging • {self.worker.args.port} • {self.worker.args.node}")

    @Slot()
    def update_remaining(self):
        # Recompute from the capture clock so slow redraws never accumulate drift.
        seconds = max(0, self.deadline - time.monotonic())
        self.display_remaining(seconds)

    def display_remaining(self, seconds):
        percent = math.ceil(100 * seconds / self.duration)
        minutes, seconds_left = divmod(math.ceil(seconds), 60)
        hours, minutes = divmod(minutes, 60)
        self.remaining.setValue(percent)
        self.time_left.setText(f"{percent}% left  •  {hours:02}:{minutes:02}:{seconds_left:02}")

    @Slot(str)
    def append_message(self, line):
        # Match the complete sender field, including ignored packets and duplicates.
        target = f"[RX] from={self.worker.args.node} "
        style = QTextCharFormat()
        style.setForeground(QColor("#65ed99" if target in line else "#e0e9ef"))
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.log.document().isEmpty():
            cursor.insertBlock()
        cursor.insertText(line, style)
        self.log.setTextCursor(cursor)
        self.log.ensureCursorVisible()

    def stop_logging(self):
        self.timer.stop()
        self.worker.stop.set()
        self.stop_button.setEnabled(False)
        self.status.setText("Stopping… waiting for the serial connection to close.")

    @Slot()
    def finished(self):
        self.timer.stop()
        if self.worker.error:
            self.status.setText("Error • See diagnostics")
            self.append_message(f"Logger stopped: {self.worker.error}")
        else:
            if self.worker.stop.is_set():
                self.status.setText("Stopped")
            else:
                self.display_remaining(0)
                self.status.setText("Completed")
        self.worker.deleteLater()
        self.worker = None
        self.set_running(False)
        if self.closing:
            self.close()

    def closeEvent(self, event):
        # A USB handshake can still be in progress. Never destroy a running QThread.
        if self.worker is not None:
            self.closing = True
            self.stop_logging()
            event.ignore()
        else:
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = LoggerWindow()
    window.show()
    sys.exit(app.exec())
