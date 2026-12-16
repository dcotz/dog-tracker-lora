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
    QListWidget, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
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


class NodeLookup(QThread):
    """Read the selected receiver's node database and disconnect before capture."""

    progress = Signal(int)
    disconnecting = Signal(int)
    message = Signal(str)

    def __init__(self, port):
        super().__init__()
        self.port = port
        self.nodes = []
        self.error = None

    def run(self):
        try:
            with ExitStack() as cleanup:
                _, self.nodes = read_nodes(
                    self.port, False, self.message.emit, self.progress.emit, cleanup,
                )
                self.disconnecting.emit(len(self.nodes))
            self.message.emit("[Lookup] Receiver closed")
        except (Exception, SystemExit) as exc:
            self.error = str(exc) or type(exc).__name__


class Recorder(QThread):
    """Own the receiver connection until run_logger has closed both radio and CSV."""

    message = Signal(str)
    ready = Signal(float)
    counts = Signal(int, int)
    position = Signal(str, int, object, object)
    receiver = Signal(float, float)


class CaptureThread(Recorder):
    """Run a single USB recording."""

    def __init__(self, args):
        super().__init__()
        self.args = args
        self.stop = Event()
        self.refresh_receiver = Event()
        self.error = None

    def run(self):
        try:
            run_logger(
                self.args, self.stop, self.message.emit, self.ready.emit,
                on_counts=self.counts.emit, on_position=self.position.emit,
                on_receiver=self.receiver.emit, refresh_receiver=self.refresh_receiver,
            )
        except (Exception, SystemExit) as exc:
            self.error = str(exc) or type(exc).__name__


class BluetoothSession(Recorder):
    """Bridge the GUI to a BLE process that owns the receiver across runs."""

    progress = Signal(int)
    connected = Signal(object)
    recorded = Signal(object)
    ending = Signal(object)

    def __init__(self, port):
        super().__init__()
        self.port = port
        self.stop = BLE_CONTEXT.Event()
        self.refresh_receiver = BLE_CONTEXT.Event()
        self.link, self.child = BLE_CONTEXT.Pipe()
        self.args = None
        self.error = None
        self.failure = None

    def command(self, args):
        """Start recording, or send None to disconnect while idle."""
        if args is not None:
            self.args = args
            self.stop.clear()
            self.refresh_receiver.clear()
        try:
            self.link.send(args)
        except (OSError, EOFError):
            # The reader also observes EOF and restores the disconnected UI.
            self.message.emit("[BLE] Receiver worker unavailable")

    def run(self):
        process = BLE_CONTEXT.Process(
            target=bluetooth_session,
            args=(self.child, self.port, self.stop, self.refresh_receiver),
        )
        try:
            process.start()
            self.child.close()
            while True:
                event, values = self.link.recv()
                if event == "done":
                    self.failure = values[0]
                    break
                if event == "nodes":
                    self.connected.emit(values[0])
                elif event == "ready":
                    start, self.args.outputs = values
                    self.ready.emit(start)
                else:
                    getattr(self, event).emit(*values)
        except EOFError:
            self.failure = "Bluetooth worker exited unexpectedly"
        except Exception as exc:
            self.failure = str(exc) or type(exc).__name__
        finally:
            self.ending.emit(self.failure)
            self.link.close()
            self.child.close()
            if process.pid is not None:
                self.message.emit(f"[BLE] Disconnecting (up to {DISCONNECT_SECONDS}s)…")
                process.join(DISCONNECT_SECONDS)
                if process.is_alive():
                    process.kill()
                    process.join()
                    self.message.emit("[BLE] Disconnect timed out. Released the Bluetooth worker.")
                elif process.exitcode:
                    self.message.emit(f"[BLE] Worker exited with code {process.exitcode}")
                else:
                    self.message.emit("[BLE] Receiver closed")
            process.close()


class LoggerWindow(QWidget):
    """Configure one logging run and follow its status without blocking the UI."""

    recording_ready = Signal(object)

    def __init__(self, session_bar=None):
        """Optionally place recording status in a shared window toolbar."""
        super().__init__()
        self.receiver_guard = None
        self.worker = None
        self.ble = None
        self.connected = False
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
        self.add_node = QPushButton("Add")
        self.add_node.clicked.connect(self.add_tracker)
        nodes.addWidget(self.add_node)
        nodes.addWidget(self.load_nodes)
        self.disconnect_button = QPushButton("Disconnect")
        self.disconnect_button.clicked.connect(self.disconnect_ble)
        nodes.addWidget(self.disconnect_button)
        form.addRow("Tracker", nodes)
        self.targets = {}
        self.selection = QWidget()
        selected = QHBoxLayout(self.selection)
        selected.setContentsMargins(0, 0, 0, 0)
        self.target_list = QListWidget()
        self.target_list.setMaximumHeight(65)
        selected.addWidget(self.target_list, 1)
        self.remove_node = QPushButton("Remove")
        self.remove_node.clicked.connect(self.remove_tracker)
        selected.addWidget(self.remove_node)
        form.addRow(self.selection)
        self.selection.hide()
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

    @Slot(str, int, object, object)
    def plot_position(self, node, number, latitude, longitude):
        # The queued signal keeps WebEngine work off the capture thread.
        if node in self.targets:
            item = self.target_list.item(list(self.targets).index(node))
            item.setText(f"{self.targets[node] or 'Unnamed'} - {node}    •    {number} saved")
        self.map_view.append_position(number, latitude, longitude, node=node)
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
        bluetooth = self.connection.currentData()
        self.load_nodes.setText("Connect" if bluetooth else "Load nodes")
        self.disconnect_button.setVisible(bluetooth)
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
        self.targets.clear()
        self.target_list.clear()
        self.selection.hide()
        self.node.clear()
        self.node.clearEditText()
        self.enable_actions(self.connection.isEnabled())

    def enable_actions(self, enabled):
        available = enabled and bool(self.port.currentData())
        self.load_nodes.setEnabled(available and self.ble is None)
        self.disconnect_button.setEnabled(enabled and self.connected)
        self.start_button.setEnabled(available and (self.connected or not self.connection.currentData()))

    def selected_id(self):
        # Editable combo boxes keep the previous index while a new ID is typed.
        index = self.node.findText(self.node.currentText())
        if index >= 0:
            return self.node.itemData(index)
        return self.node.currentText().strip().lower()

    def active_receiver(self):
        """Return the locked (Bluetooth, endpoint) pair, including idle BLE."""
        if self.worker or self.lookup or self.ble:
            return self.connection.currentData(), self.port.currentData()
        return None

    def receiver_busy(self):
        if self.receiver_guard:
            issue = self.receiver_guard((self.connection.currentData(), self.port.currentData()))
            if issue:
                self.status.setText(issue)
                return True
        return False

    def read_nodes(self):
        port = self.port.currentData()
        if not port or self.worker or self.lookup or self.receiver_busy():
            return
        self.set_inputs_enabled(False)
        self.lookup_started = time.monotonic()
        self.lookup_count = 0
        if self.connection.currentData():
            self.ble = BluetoothSession(port)
            self.lookup = self.ble
            self.ble.connected.connect(self.ble_ready)
            self.ble.recorded.connect(self.ble_recorded)
            self.ble.ending.connect(self.ble_ending)
            self.ble.finished.connect(self.ble_closed)
            self.bind_capture(self.ble)
        else:
            self.lookup = NodeLookup(port)
            self.lookup.message.connect(self.append_message)
            self.lookup.disconnecting.connect(self.lookup_disconnecting)
            self.lookup.finished.connect(self.nodes_loaded)
        self.append_message("[Lookup] Loading receiver node database…")
        self.lookup.progress.connect(self.lookup_progress)
        self.show_lookup_status()
        self.lookup_timer.start()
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
        self.populate_nodes(lookup.nodes)

    def bind_capture(self, worker):
        worker.message.connect(self.append_message)
        worker.ready.connect(self.capture_ready)
        worker.counts.connect(self.update_counts)
        worker.position.connect(self.plot_position)
        worker.receiver.connect(self.plot_receiver)

    @Slot(object)
    def ble_ready(self, nodes):
        self.lookup_timer.stop()
        self.lookup = None
        self.connected = True
        if self.closing:
            self.disconnect_ble()
            return
        elapsed = time.monotonic() - self.lookup_started
        self.append_message(f"[BLE +{elapsed:.1f}s] Ready • {len(nodes)} nodes • idle traffic ignored")
        self.set_inputs_enabled(True)
        self.populate_nodes(nodes, "BLE connected • ")

    @Slot()
    def disconnect_ble(self):
        if self.connected and self.worker is None:
            self.connected = False
            self.set_inputs_enabled(False)
            self.status.setText("Disconnecting Bluetooth…")
            self.ble.command(None)

    @Slot(object)
    def ble_recorded(self, error):
        self.ble.error = error
        self.finished()

    @Slot(object)
    def ble_ending(self, error):
        self.lookup_timer.stop()
        self.lookup = None
        self.connected = False
        self.timer.stop()
        self.receiver_button.setEnabled(False)
        self.stop_button.setEnabled(False)
        self.set_inputs_enabled(False)
        if error:
            self.append_message(f"[BLE] {error}")
        self.status.setText("Bluetooth error • Disconnecting…" if error else "Disconnecting Bluetooth…")

    @Slot()
    def ble_closed(self):
        session = self.ble
        self.ble = None
        self.worker = None
        self.set_running(False)
        self.status.setText("Bluetooth disconnected" if not session.failure else
                            "Bluetooth error • See diagnostics and reconnect")
        session.deleteLater()
        if self.closing:
            self.window().close()

    def populate_nodes(self, nodes, prefix=""):
        previous = self.selected_id()
        self.node.clear()
        for index, (name, node_id) in enumerate(nodes):
            self.node.addItem(f"{name or 'Unnamed'} - {node_id}", node_id)
            self.node.setItemData(index, name, Qt.ItemDataRole.UserRole + 1)
        # Never silently pick the first device or change an existing target.
        index = self.node.findData(previous)
        self.node.setCurrentIndex(index)
        if index < 0:
            self.node.setEditText(previous)
        if nodes:
            self.status.setText(f"{prefix}{len(nodes)} known nodes loaded")
            if index < 0 and not previous and self.isVisible():
                self.node.showPopup()
        else:
            self.status.setText(prefix + "No remote nodes found. Type an ID.")

    def tracker_choice(self):
        node = self.selected_id()
        if not re.fullmatch(r"!?[0-9a-f]{8}", node):
            self.status.setText("Select a tracker or enter its full ID, for example !1234abcd.")
            self.node.setFocus()
            return None
        node = "!" + node.removeprefix("!")
        index = self.node.findData(node)
        name = self.node.itemData(index, Qt.ItemDataRole.UserRole + 1) if index >= 0 else None
        return node, name

    def add_tracker(self):
        choice = self.tracker_choice()
        if not choice:
            return
        node, name = choice
        if node not in self.targets:
            self.targets[node] = name
            self.target_list.addItem(f"{name or 'Unnamed'} - {node}")
        self.target_list.setCurrentRow(list(self.targets).index(node))
        self.selection.show()
        self.node.setCurrentIndex(-1)
        self.node.clearEditText()
        self.node.setFocus()

    def remove_tracker(self):
        row = self.target_list.currentRow()
        if row >= 0:
            del self.targets[list(self.targets)[row]]
            self.target_list.takeItem(row)
            self.selection.setVisible(bool(self.targets))

    def start_logging(self):
        port = self.port.currentData()
        if not port:
            self.status.setText("Select a receiver.")
            return
        if self.receiver_busy():
            return
        # Preserve direct single-node Start. Include a final pending selection
        # in the visible list so it cannot be silently omitted from the run.
        if self.targets and self.node.currentText().strip():
            if not self.tracker_choice():
                return
            self.add_tracker()
        nodes = self.targets.copy()
        if not nodes:
            choice = self.tracker_choice()
            if not choice:
                return
            nodes[choice[0]] = choice[1]
        args = Namespace(
            port=port, bluetooth=self.connection.currentData(), nodes=nodes,
            minutes=None if self.until_stopped.isChecked() else self.minutes.value(), output=None,
        )
        self.output.setText(f"CSV folder: {DATA_DIR}")
        self.map_view.reset_capture()
        self.map_view.set_trackers(nodes)
        for index, (node, name) in enumerate(self.targets.items()):
            self.target_list.item(index).setText(f"{name or 'Unnamed'} - {node}    •    0 saved")
        self.map_message.setText("Waiting for tracker coordinates…")
        self.map_message.show()
        self.append_message("[Record] Starting a new session…")
        self.update_counts(0, 0)
        self.duration_changed(self.until_stopped.isChecked())
        self.status.setText("Starting recording…" if self.connected else "Connecting…")
        self.set_running(True)
        if self.connected:
            self.worker = self.ble
            self.ble.command(args)
            return
        self.worker = CaptureThread(args)
        self.bind_capture(self.worker)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def duration_changed(self, manual):
        self.minutes.setEnabled(not manual)
        self.remaining.setVisible(not manual)
        self.remaining.setValue(0)
        self.time_left.setText("Elapsed 00:00:00" if manual else "Time left —")

    def set_inputs_enabled(self, enabled):
        for widget in (self.connection, self.port, self.refresh):
            widget.setEnabled(enabled and self.ble is None)
        self.node.setEnabled(enabled)
        self.add_node.setEnabled(enabled)
        self.remove_node.setEnabled(enabled)
        self.until_stopped.setEnabled(enabled)
        self.enable_actions(enabled)
        self.minutes.setEnabled(enabled and not self.until_stopped.isChecked())

    def set_running(self, running):
        self.set_inputs_enabled(not running)
        self.stop_button.setEnabled(running)

    @Slot(int, int)
    def update_counts(self, packets, saved):
        self.totals.setText(f"Selected packets: {packets}    •    Unique positions saved: {saved}")

    @Slot(float)
    def capture_ready(self, start):
        paths = self.worker.args.outputs
        self.output.setText(f"CSV: {next(iter(paths.values()))}" if len(paths) == 1
                            else f"{len(paths)} CSVs in {DATA_DIR}")
        self.recording_ready.emit(paths)
        if not self.worker.stop.is_set():
            self.receiver_button.setEnabled(True)
            self.started_at = start
            minutes = self.worker.args.minutes
            self.duration = None if minutes is None else minutes * 60
            self.update_clock()
            self.timer.start()
            target = next(iter(paths)) if len(paths) == 1 else f"{len(paths)} trackers"
            self.status.setText(f"Logging • {self.worker.args.port} • {target}")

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
        target = self.worker is not None and any(
            f"[RX] from={node} " in line for node in self.worker.args.nodes
        )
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
        self.status.setText("Stopping… closing recording.")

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
        if self.worker is self.ble:
            self.status.setText("BLE connected • " + self.status.text())
            self.append_message("[BLE] Ready • idle traffic ignored")
        else:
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
        if self.ble is not None:
            self.closing = True
            if self.worker is not None:
                self.stop_logging()
            elif self.connected:
                self.disconnect_ble()
            elif self.lookup is not None:
                self.status.setText("Waiting for Bluetooth setup before disconnecting…")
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
