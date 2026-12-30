"""Channel broadcasts on an existing session. No SDK access or persistent history."""

import queue
from collections import deque
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from shared.packet_format import application, clean, sender_info, summary
from ui.desktop import SPACING, console_header


class Messages(QWidget):
    """Listen to all enabled channels on one receiver and display one at a time."""

    def __init__(self):
        super().__init__()
        self.session = self.subscription = self.pending = None
        self.history = {}
        self.drafts = {}
        self.slot = None
        layout = QVBoxLayout(self)
        layout.setSpacing(SPACING)
        selectors = QHBoxLayout()
        self.receiver = QComboBox()
        self.receiver.setPlaceholderText("Connect a receiver on Radio")
        self.channel = QComboBox()
        self.channel.setPlaceholderText("Choose a channel")
        selectors.addWidget(QLabel("Connected receiver"))
        selectors.addWidget(self.receiver, 1)
        selectors.addWidget(QLabel("Channel"))
        selectors.addWidget(self.channel, 1)
        layout.addLayout(selectors)

        self.send_warning = ""
        self.status = QLabel("Select a receiver and channel.")
        self.console = QPlainTextEdit()
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(500)
        layout.addLayout(console_header(self.status, self.console, self.clear))
        layout.addWidget(self.console, 1)
        compose = QHBoxLayout()
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Broadcast to the selected channel")
        self.byte_count = QLabel()
        self.send = QPushButton("Send")
        compose.addWidget(self.entry, 1)
        compose.addWidget(self.byte_count)
        compose.addWidget(self.send)
        layout.addLayout(compose)
        self.entry.textChanged.connect(self.controls)
        self.entry.returnPressed.connect(self.submit)
        self.send.clicked.connect(self.submit)
        self.receiver.currentIndexChanged.connect(self.select_receiver)
        self.channel.currentIndexChanged.connect(self.select_channel)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(100)
        self.controls()

    def controls(self):
        ready = self.session is not None and self.session.ready
        enabled = ready and self.slot is not None and self.pending is None
        self.receiver.setEnabled(self.pending is None)
        self.channel.setEnabled(ready and self.pending is None)
        self.entry.setEnabled(enabled)
        text = self.entry.text()
        size = len(text.encode("utf-8"))
        self.byte_count.setText(f"{size}/200 bytes")
        self.send.setEnabled(enabled and not self.session.downloading_nodes and bool(text.strip()) and size <= 200)

    def release(self):
        """Drop session-bound drafts and slots before another receiver can be selected."""
        if self.pending is not None and (
            not self.pending.done() or self.pending.exception() is not None
        ):
            self.send_warning = "Transmission unconfirmed. Check before resending."
        if self.subscription is not None:
            self.session.unsubscribe(self.subscription)
        self.session = self.subscription = self.pending = None
        self.slot = None
        self.channel.clear()
        self.history.clear()
        self.drafts.clear()
        self.entry.clear()
        self.console.clear()
        self.status.setText(self.send_warning or "Select a receiver and channel.")
        self.controls()

    def select_receiver(self):
        self.release()
        session = self.receiver.currentData()
        if session is None:
            return
        channels = session.channels()
        if not channels:
            self.status.setText("No enabled channels reported. Check the radio and reconnect.")
            return
        try:
            self.subscription = session.subscribe(capacity=512)
        except ConnectionError as exc:
            self.status.setText(str(exc))
            return
        self.session = session
        self.send_warning = ""
        for slot, name in sorted(channels.items()):
            self.history[slot] = deque(maxlen=500)
            self.channel.addItem(f"#{slot} • {clean(name)}", slot)
        # Require a deliberate destination, including for the primary channel.
        self.channel.setCurrentIndex(-1)
        self.controls()

    def select_channel(self):
        if self.slot is not None:
            self.drafts[self.slot] = self.entry.text()
        self.slot = self.channel.currentData()
        self.entry.setText(self.drafts.get(self.slot, ""))
        self.console.clear()
        if self.slot is not None and self.history[self.slot]:
            self.console.appendPlainText("\n".join(self.history[self.slot]))
        self.controls()

    def clear(self):
        if self.slot is not None:
            self.history[self.slot].clear()
        self.console.clear()

    def line(self, slot, stamp, sender, text):
        row = f"{stamp.astimezone():%H:%M:%S}  {sender}  {text}"
        self.history[slot].append(row)
        if slot == self.slot:
            self.console.appendPlainText(row)

    def submit(self):
        if not self.send.isEnabled():
            return
        text = self.entry.text()
        try:
            self.pending = self.session.send_text(self.slot, text)
            self.send_warning = ""
        except (ConnectionError, RuntimeError, ValueError) as exc:
            self.line(self.slot, datetime.now(), "System", f"Not sent · {exc}")
            return
        self.controls()

    def poll(self):
        if self.subscription is None:
            return
        if not self.session.ready:
            self.release()
            return
        if self.pending is not None and self.pending.done():
            error = self.pending.exception()
            if error:
                self.send_warning = str(error)
                self.line(self.slot, datetime.now(), "System", str(error))
            else:
                self.line(self.slot, datetime.now(), f"You ({self.session.local_id}) [submitted]",
                          clean(self.entry.text()))
                self.entry.clear()
            self.pending = None
            self.controls()
            self.entry.setFocus()

        note = self.send_warning or "Group broadcast • Local time • Submission does not confirm delivery"
        if self.session.downloading_nodes:
            note = "Downloading nodes • Live traffic may pause"
        if self.pending is not None:
            note = "Sending…"
        self.controls()
        self.status.setText(f"{note} • {self.subscription.dropped} display packets dropped")
        directory = None
        for _ in range(128):
            try:
                _, stamp, packet = self.subscription.events.get_nowait()
            except queue.Empty:
                break
            # A direct message can also have slot zero. Require a broadcast address.
            slot = packet.get("channel", 0)
            if (slot not in self.history or packet.get("pkiEncrypted")
                    or packet.get("to") != 0xffffffff):
                continue
            port = application(packet)
            if port not in ("TEXT_MESSAGE_APP", "TEXT_MESSAGE_COMPRESSED_APP"):
                continue
            if directory is None:
                directory = self.session.directory()
            node, name = sender_info(packet, directory)
            if node == self.session.local_id:
                continue
            try:
                body = summary(port, packet.get("decoded") or {})
            except (ValueError, TypeError, AttributeError):
                body = ""
            sender = f"{name} ({node})" if name else node or "Unknown sender"
            self.line(slot, stamp, sender, body or "[Unreadable text]")
