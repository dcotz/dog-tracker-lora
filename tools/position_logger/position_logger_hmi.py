"""Desktop controls for the same capture used by position_logger.py."""

import math
import multiprocessing
import re
import sys
import time
from argparse import Namespace
from contextlib import ExitStack
from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QCompleter, QFormLayout, QHBoxLayout, QLabel,
    QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)
from serial.tools import list_ports

if __package__:
    from .position_logger import DATA_DIR, bluetooth_session, read_nodes, run_logger
else:
    from position_logger import DATA_DIR, bluetooth_session, read_nodes, run_logger

# Share the viewer's map while keeping both scripts directly executable.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from position_map import PositionMap


class NodePicker(QComboBox):
    """Filter known node labels while allowing an unlisted ID to be typed."""

    def __init__(self):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.lineEdit().setPlaceholderText("Search by short name or enter a node ID")
        completion = self.completer()
        completion.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completion.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completion.setFilterMode(Qt.MatchFlag.MatchContains)

    def showPopup(self):
        # The standard combo popup takes keyboard focus away from the editor.
        # Use the same completion list for the arrow and for subsequent typing.
        self.setFocus()
        self.lineEdit().selectAll()
        if self.count():
            self.completer().setCompletionPrefix("")
            self.completer().complete()


class BluetoothScan(QThread):
    """Discover advertising Meshtastic receivers without blocking the Qt event loop."""

    def __init__(self):
        super().__init__()
        self.devices = []
        self.error = None

    def run(self):
        try:
            from meshtastic.ble_interface import BLEInterface

            # Names need not be unique. Keep the platform's address intact, including
            # CoreBluetooth UUIDs on macOS, for lookup and subsequent recording.
            self.devices = sorted(
                (device.name or "Unnamed", device.address) for device in BLEInterface.scan()
            )
        except (Exception, SystemExit) as exc:
            self.error = str(exc) or type(exc).__name__


# Spawn avoids inheriting Qt and Bluetooth threads. A thread timeout alone
# would leave the SDK's blocked disconnect and exit handlers in the GUI.
BLE_CONTEXT = multiprocessing.get_context("spawn")
DISCONNECT_SECONDS = 10


def run_bluetooth(worker, port, *capture_args):
    """Relay one BLE session to Qt, bounding only the final disconnect."""
    reader, writer = BLE_CONTEXT.Pipe(duplex=False)
    process = BLE_CONTEXT.Process(target=bluetooth_session, args=(writer, port, *capture_args))
    with reader, writer:
        process.start()
        writer.close()
        try:
            while True:
                event, values = reader.recv()
                if event == "done":
                    worker.error = values[0]
                    break
                if event == "nodes":
                    worker.nodes = values[0]
                    worker.disconnecting.emit(len(worker.nodes))
                elif event == "ready":
                    start, worker.args.output = values
                    worker.ready.emit(start)
                else:
                    getattr(worker, event).emit(*values)
        except EOFError as exc:
            raise ConnectionError("Bluetooth worker exited before returning a result") from exc
        finally:
            worker.message.emit(f"[BLE] Disconnecting (up to {DISCONNECT_SECONDS}s)…")
            process.join(DISCONNECT_SECONDS)
            if process.is_alive():
                process.kill()
                process.join()
                worker.message.emit("[BLE] Disconnect timed out. Released the Bluetooth worker.")
            elif process.exitcode:
                worker.message.emit(f"[BLE] Worker exited with code {process.exitcode}")
            else:
                worker.message.emit("[BLE] Receiver closed")
            process.close()


class NodeLookup(QThread):
    """Read the selected receiver's node database and disconnect before capture."""

    progress = Signal(int)
    disconnecting = Signal(int)
    message = Signal(str)

    def __init__(self, port, bluetooth):
        super().__init__()
        self.port = port
        self.bluetooth = bluetooth
        self.nodes = []
        self.error = None

    def run(self):
        try:
            if self.bluetooth:
                run_bluetooth(self, self.port)
                return
            with ExitStack() as cleanup:
                self.nodes = read_nodes(
                    self.port, False, self.message.emit, self.progress.emit, cleanup,
                )
                self.disconnecting.emit(len(self.nodes))
            self.message.emit("[Lookup] Receiver closed")
        except (Exception, SystemExit) as exc:
            self.error = str(exc) or type(exc).__name__


class CaptureThread(QThread):
    """Own the receiver connection until run_logger has closed both radio and CSV."""

    message = Signal(str)
    ready = Signal(float)
    counts = Signal(int, int)
    position = Signal(int, object, object)
    receiver = Signal(float, float)

    def __init__(self, args):
        super().__init__()
        self.args = args
        event = BLE_CONTEXT.Event if args.bluetooth else Event
        self.stop = event()
        self.refresh_receiver = event()
        self.error = None

    def run(self):
        try:
            if self.args.bluetooth:
                run_bluetooth(self, self.args.port, self.args, self.stop, self.refresh_receiver)
                return
            run_logger(
                self.args, self.stop, self.message.emit, self.ready.emit,
                on_counts=self.counts.emit, on_position=self.position.emit,
                on_receiver=self.receiver.emit, refresh_receiver=self.refresh_receiver,
            )
        except (Exception, SystemExit) as exc:
            self.error = str(exc) or type(exc).__name__


class LoggerWindow(QWidget):
    """Configure one logging run and follow its status without blocking the UI."""

    recording_ready = Signal(object)

    def __init__(self, session_bar=None):
        """Optionally place recording status in a shared window toolbar."""
        super().__init__()
        self.worker = None
        self.scan = None
        self.lookup_timer = QTimer(self)
        self.lookup_timer.setInterval(1000)
        self.lookup_timer.timeout.connect(self.show_lookup_status)
        self.lookup = None
        self.closing = False
        self.setWindowTitle("Position logger")
        self.resize(1280, 680)
        window_layout = QHBoxLayout(self)
        panes = QSplitter(Qt.Orientation.Horizontal)
        panes.setChildrenCollapsible(False)
        window_layout.addWidget(panes)
        controls_panel = QWidget()
        panes.addWidget(controls_panel)
        layout = QVBoxLayout(controls_panel)
        form = QFormLayout()
        layout.addLayout(form)

        self.connection = QComboBox()
        self.connection.addItem("USB serial", False)
        self.connection.addItem("Bluetooth LE", True)
        self.connection.currentIndexChanged.connect(self.scan_ports)
        form.addRow("Connection", self.connection)

        ports = QHBoxLayout()
        self.port = QComboBox()
        self.refresh = QPushButton("Refresh")
        self.refresh.clicked.connect(self.scan_ports)
        ports.addWidget(self.port, 1)
        ports.addWidget(self.refresh)
        form.addRow("Receiver", ports)
        nodes = QHBoxLayout()
        self.node = NodePicker()
        self.load_nodes = QPushButton("Load nodes")
        self.load_nodes.clicked.connect(self.read_nodes)
        self.port.currentIndexChanged.connect(self.port_changed)
        nodes.addWidget(self.node, 1)
        nodes.addWidget(self.load_nodes)
        form.addRow("Node to record", nodes)
        self.minutes = QSpinBox()
        self.minutes.setRange(1, 525600)
        self.minutes.setValue(20)
        self.minutes.setSuffix(" min")
        duration = QHBoxLayout()
        duration.addWidget(self.minutes, 1)
        self.until_stopped = QCheckBox("Run until stopped")
        self.until_stopped.toggled.connect(self.duration_changed)
        duration.addWidget(self.until_stopped)
        form.addRow("Duration", duration)

        self.record_controls = QHBoxLayout()
        layout.addLayout(self.record_controls)
        self.start_button = QPushButton("Start logging")
        self.start_button.clicked.connect(self.start_logging)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.stop_logging)
        self.stop_button.setEnabled(False)
        self.record_controls.addWidget(self.start_button)
        self.record_controls.addWidget(self.stop_button)
        # In the combined app these controls stay accessible during CSV review.
        status_bar = self.record_controls if session_bar is None else session_bar
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        status_bar.addWidget(self.status, 1)
        progress = QHBoxLayout()
        if session_bar is None:
            layout.addLayout(progress)
        else:
            session_bar.addLayout(progress, 1)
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
        self.timer.timeout.connect(self.update_clock)
        self.totals = QLabel()
        self.update_counts(0, 0)
        if session_bar is None:
            layout.addWidget(self.totals)
        else:
            session_bar.addWidget(self.totals)
        self.output = QLabel(f"CSV folder: {DATA_DIR}")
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

        map_panel = QWidget()
        panes.addWidget(map_panel)
        map_layout = QVBoxLayout(map_panel)
        toolbar = QHBoxLayout()
        map_layout.addLayout(toolbar)
        self.receiver_button = QPushButton("Get receiver position")
        self.receiver_button.setToolTip("Show the receiver's latest reported position")
        self.receiver_button.setEnabled(False)
        self.receiver_button.clicked.connect(self.request_receiver)
        toolbar.addWidget(self.receiver_button)
        self.map_view = PositionMap(toolbar)
        self.map_message = QLabel("Start logging to see positions here.")
        self.map_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.map_message.setWordWrap(True)
        self.map_message.setTextFormat(Qt.TextFormat.PlainText)
        map_layout.addWidget(self.map_message, 1)
        map_layout.addWidget(self.map_view, 1)
        self.map_view.unavailable.connect(self.map_error)
        panes.setSizes([620, 640])
        self.load_nodes.setEnabled(False)
        self.scan_ports()

    @Slot(str)
    def map_error(self, message):
        self.map_view.distance.setEnabled(False)
        self.map_view.hide()
        self.map_message.setText(message)
        self.map_message.show()

    @Slot(int, object, object)
    def plot_position(self, number, latitude, longitude):
        # The queued signal keeps WebEngine work off the capture thread.
        self.map_view.append_position(number, latitude, longitude)
        if not self.map_view.isHidden():
            self.map_message.hide()

    def request_receiver(self):
        if self.worker is not None:
            self.worker.refresh_receiver.set()

    @Slot(float, float)
    def plot_receiver(self, latitude, longitude):
        self.map_view.set_receiver(latitude, longitude)
        if not self.map_view.isHidden():
            self.map_message.hide()

    @Slot()
    def scan_ports(self):
        self.previous_port = self.port.currentData()
        self.port.clear()
        self.port_changed()
        self.port.setPlaceholderText("Select a receiver")
        if self.connection.currentData():
            self.set_inputs_enabled(False)
            self.status.setText("Scanning for Meshtastic Bluetooth LE receivers…")
            self.scan_started = time.monotonic()
            self.append_message("[BLE] Starting receiver discovery…")
            self.scan = BluetoothScan()
            self.scan.finished.connect(self.scan_finished)
            self.scan.start()
            return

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
        self.restore_receiver()

    @Slot()
    def scan_finished(self):
        scan = self.scan
        self.scan = None
        scan.deleteLater()
        if self.closing:
            self.window().close()
            return
        elapsed = time.monotonic() - self.scan_started
        result = f"Scan failed: {scan.error}" if scan.error else f"Receivers found: {len(scan.devices)}"
        self.append_message(f"[BLE +{elapsed:.1f}s] {result}")
        if scan.error:
            self.status.setText(f"Bluetooth scan failed: {scan.error}")
        elif not scan.devices:
            self.status.setText("No receivers found. Check Bluetooth and click Refresh.")
        else:
            for name, address in scan.devices:
                self.port.addItem(f"{name} — {address}", address)
            self.restore_receiver()
        self.set_inputs_enabled(True)

    def restore_receiver(self):
        index = self.port.findData(self.previous_port) if self.previous_port else -1
        self.port.setCurrentIndex(0 if self.port.count() == 1 else index)
        self.status.setText("Idle")

    def port_changed(self):
        self.node.clear()
        self.node.clearEditText()
        self.enable_actions(self.connection.isEnabled())

    def enable_actions(self, enabled):
        available = enabled and bool(self.port.currentData())
        self.load_nodes.setEnabled(available)
        self.start_button.setEnabled(available)

    def selected_id(self):
        # Editable combo boxes keep the previous index while a new ID is typed.
        index = self.node.findText(self.node.currentText())
        if index >= 0:
            return self.node.itemData(index)
        return self.node.currentText().strip().lower()

    def read_nodes(self):
        port = self.port.currentData()
        if not port or self.worker or self.lookup:
            return
        self.set_inputs_enabled(False)
        self.lookup_started = time.monotonic()
        self.lookup_count = 0
        self.lookup = NodeLookup(port, self.connection.currentData())
        self.append_message("[Lookup] Loading receiver node database…")
        self.lookup.message.connect(self.append_message)
        self.lookup.disconnecting.connect(self.lookup_disconnecting)
        self.lookup.progress.connect(self.lookup_progress)
        self.show_lookup_status()
        self.lookup_timer.start()
        self.lookup.finished.connect(self.nodes_loaded)
        self.lookup.start()

    @Slot(int)
    def lookup_disconnecting(self, count):
        self.lookup_timer.stop()
        if not self.closing:
            self.status.setText(f"{count} nodes loaded • Disconnecting…")

    @Slot(int)
    def lookup_progress(self, count):
        if self.sender() is self.lookup and self.lookup_timer.isActive():
            if count == 1 or count % 25 == 0:
                elapsed = time.monotonic() - self.lookup_started
                self.append_message(f"[Lookup +{elapsed:.1f}s] Remote nodes received: {count}")
            self.lookup_count = count
            self.show_lookup_status()

    @Slot()
    def show_lookup_status(self):
        if self.closing or self.lookup is None:
            return
        elapsed = int(time.monotonic() - self.lookup_started)
        if self.lookup_count:
            phase = f"Reading nodes • {self.lookup_count} received"
        else:
            phase = "Connecting / waiting for nodes • 0 received"
        self.status.setText(f"{phase} • {elapsed}s")

    @Slot()
    def nodes_loaded(self):
        self.lookup_timer.stop()
        lookup = self.lookup
        self.lookup = None
        lookup.deleteLater()
        if self.closing:
            self.window().close()
            return
        self.set_inputs_enabled(True)
        elapsed = time.monotonic() - self.lookup_started
        result = f"Failed: {lookup.error}" if lookup.error else f"Loaded {len(lookup.nodes)} nodes"
        self.append_message(f"[Lookup +{elapsed:.1f}s] {result}")
        if lookup.error:
            self.status.setText(f"Node lookup failed: {lookup.error}")
            return
        previous = self.selected_id()
        self.node.clear()
        for index, (name, node_id) in enumerate(lookup.nodes):
            self.node.addItem(f"{name or 'Unnamed'} - {node_id}", node_id)
            self.node.setItemData(index, name, Qt.ItemDataRole.UserRole + 1)
        # Never silently pick the first device or change an existing target.
        index = self.node.findData(previous)
        self.node.setCurrentIndex(index)
        if index < 0:
            self.node.setEditText(previous)
        if lookup.nodes:
            self.status.setText(f"{len(lookup.nodes)} known nodes loaded")
            if index < 0 and not previous and self.isVisible():
                self.node.showPopup()
        else:
            self.status.setText("No remote nodes found. Type an ID or try Load nodes again.")

    def start_logging(self):
        port = self.port.currentData()
        node = self.selected_id()
        if not port:
            self.status.setText("Select a receiver.")
            return
        if not re.fullmatch(r"!?[0-9a-f]{8}", node):
            self.status.setText("Select a matching node or enter its full ID, for example !1234abcd.")
            self.node.setFocus()
            return
        node = "!" + node.removeprefix("!")
        index = self.node.findData(node)
        if index >= 0:
            self.node.setCurrentIndex(index)
            self.node.setEditText(self.node.itemText(index))
        else:
            self.node.setEditText(node)
        minutes = None if self.until_stopped.isChecked() else self.minutes.value()
        short_name = self.node.itemData(index, Qt.ItemDataRole.UserRole + 1) if index >= 0 else None
        args = Namespace(
            port=port, bluetooth=self.connection.currentData(), node=node,
            minutes=minutes, output=None, short_name=short_name,
        )
        self.output.setText(f"CSV folder: {DATA_DIR}")
        self.map_view.reset_capture()
        self.map_message.setText("Waiting for tracker coordinates…")
        self.map_message.show()
        self.append_message("[Record] Starting a new session…")
        self.update_counts(0, 0)
        self.duration_changed(self.until_stopped.isChecked())
        self.status.setText("Connecting…")
        self.set_running(True)
        self.worker = CaptureThread(args)
        self.worker.message.connect(self.append_message)
        self.worker.ready.connect(self.capture_ready)
        self.worker.counts.connect(self.update_counts)
        self.worker.position.connect(self.plot_position)
        self.worker.receiver.connect(self.plot_receiver)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def duration_changed(self, manual):
        self.minutes.setEnabled(not manual)
        self.remaining.setVisible(not manual)
        self.remaining.setValue(0)
        self.time_left.setText("Elapsed 00:00:00" if manual else "Time left —")

    def set_inputs_enabled(self, enabled):
        for widget in (self.connection, self.port, self.node, self.until_stopped, self.refresh):
            widget.setEnabled(enabled)
        self.enable_actions(enabled)
        self.minutes.setEnabled(enabled and not self.until_stopped.isChecked())

    def set_running(self, running):
        self.set_inputs_enabled(not running)
        self.stop_button.setEnabled(running)

    @Slot(int, int)
    def update_counts(self, packets, saved):
        self.totals.setText(f"Packets from selected node: {packets}    •    Unique positions saved: {saved}")

    @Slot(float)
    def capture_ready(self, start):
        self.output.setText(f"CSV: {self.worker.args.output}")
        self.recording_ready.emit(self.worker.args.output)
        if not self.worker.stop.is_set():
            self.receiver_button.setEnabled(True)
            self.started_at = start
            minutes = self.worker.args.minutes
            self.duration = None if minutes is None else minutes * 60
            self.update_clock()
            self.timer.start()
            self.status.setText(f"Logging • {self.worker.args.port} • {self.worker.args.node}")

    @Slot()
    def update_clock(self):
        # Use the capture clock so handshake time and delayed redraws do not count.
        elapsed = time.monotonic() - self.started_at
        if self.duration is None:
            prefix = "Elapsed"
            seconds = int(elapsed)
        else:
            remaining = max(0, self.duration - elapsed)
            percent = math.ceil(100 * remaining / self.duration)
            self.remaining.setValue(percent)
            prefix = f"{percent}% left  •"
            seconds = math.ceil(remaining)
        minutes, seconds_left = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        self.time_left.setText(f"{prefix} {hours:02}:{minutes:02}:{seconds_left:02}")

    @Slot(str)
    def append_message(self, line):
        # Match the complete sender field, including ignored packets and duplicates.
        target = self.worker is not None and f"[RX] from={self.worker.args.node} " in line
        style = QTextCharFormat()
        style.setForeground(QColor("#65ed99" if target else "#e0e9ef"))
        cursor = self.log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.log.document().isEmpty():
            cursor.insertBlock()
        cursor.insertText(line, style)
        self.log.setTextCursor(cursor)
        self.log.ensureCursorVisible()

    def stop_logging(self):
        if self.timer.isActive():
            self.update_clock()
        self.timer.stop()
        self.receiver_button.setEnabled(False)
        self.worker.stop.set()
        self.stop_button.setEnabled(False)
        self.status.setText("Stopping… waiting for the receiver connection to close.")

    @Slot()
    def finished(self):
        self.receiver_button.setEnabled(False)
        self.timer.stop()
        if self.worker.error:
            self.status.setText("Error • See diagnostics")
            self.append_message(f"Logger stopped: {self.worker.error}")
        else:
            if self.worker.stop.is_set():
                self.status.setText("Stopped")
            else:
                self.update_clock()
                self.status.setText("Completed")
        if not self.map_view.locations and self.map_view.receiver is None:
            self.map_message.setText("No valid coordinates received.")
        self.worker.deleteLater()
        self.worker = None
        self.set_running(False)
        if self.closing:
            self.window().close()

    def request_close(self):
        """Return True when safe to exit, otherwise close the host after receiver cleanup."""
        # Discovery or a handshake can still be in progress. Never destroy a running QThread.
        if self.scan is not None:
            self.closing = True
            self.status.setText("Waiting for Bluetooth discovery to finish…")
            return False
        if self.lookup is not None:
            self.closing = True
            self.status.setText("Waiting for node lookup to disconnect…")
            return False
        if self.worker is not None:
            self.closing = True
            self.stop_logging()
            return False
        return True

    def closeEvent(self, event):
        event.setAccepted(self.request_close())


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = LoggerWindow()
    window.show()
    try:
        sys.exit(app.exec())
    finally:
        window.map_view.shutdown()
