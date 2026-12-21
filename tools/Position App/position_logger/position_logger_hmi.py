"""Desktop controls for the same capture used by position_logger.py."""

import math
import re
import sys
import time
from argparse import Namespace
from pathlib import Path
from threading import Event

from PySide6.QtCore import QSettings, QThread, Qt, QUrl, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
    QListWidget, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

# Direct execution starts inside position_logger/. Put the app before the script directory
# so the sibling position_logger.py cannot shadow the package of the same name.
if not __package__:
    app_dir = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(app_dir), str(app_dir.parent)]

from position_logger.position_logger import CaptureStop, DATA_DIR, run_logger
from shared.node_picker import NodePicker
from shared.packet_format import packet_row
from shared.position_map import PositionMap
from ui.desktop import SELECTED, SPACING, TEXT, configure, console_header


class CaptureThread(QThread):
    """Own a single CSV run on an already connected session."""

    message = Signal(str, bool)
    ready = Signal(float)
    counts = Signal(int, int)
    position = Signal(str, int, object, object)
    receiver = Signal(float, float)

    def __init__(self, args, session):
        super().__init__()
        self.args = args
        self.session = session
        self.stop = CaptureStop()
        self.refresh_receiver = Event()
        self.error = None

    def display_position(self, packet, received):
        """Format all positions before CSV filtering and signal the GUI thread."""
        node, _, _, line = packet_row(packet, self.session.directory(), received)
        self.message.emit(line, node in self.args.nodes)

    def run(self):
        try:
            run_logger(
                self.args, self.stop, lambda _: None, self.ready.emit,
                on_counts=self.counts.emit, on_position=self.position.emit,
                on_receiver=self.receiver.emit, refresh_receiver=self.refresh_receiver,
                radio=self.session, periodic_status=False, on_raw_position=self.display_position,
            )
        except (Exception, SystemExit) as exc:
            self.error = str(exc) or type(exc).__name__


class LoggerWindow(QWidget):
    """Configure one logging run and follow its status without blocking the UI."""

    recording_ready = Signal(object)

    def __init__(self):
        super().__init__()
        self.preferences = QSettings("dog-tracker-lora", "position-app")
        self.worker = None
        self.session = None
        self.revision = -1
        self.activity_revision = -1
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
        layout.setSpacing(SPACING)
        form = QFormLayout()
        layout.addLayout(form)

        self.receiver = QComboBox()
        self.receiver.setPlaceholderText("Connect a receiver on Radio")
        self.receiver.currentIndexChanged.connect(self.select_receiver)
        form.addRow("Connected receiver", self.receiver)
        nodes = QHBoxLayout()
        self.node = NodePicker()
        self.node.setToolTip("Bold trackers sent position packets during this connection.")
        nodes.addWidget(self.node, 1)
        self.add_node = QPushButton("Add")
        self.add_node.clicked.connect(self.add_tracker)
        nodes.addWidget(self.add_node)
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
        try:
            minutes = int(self.preferences.value("minutes", 20))
        except (TypeError, ValueError, OverflowError):
            minutes = 20
        self.minutes.setValue(minutes if 1 <= minutes <= self.minutes.maximum() else 20)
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
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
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
        self.timer.timeout.connect(self.update_clock)
        self.totals = QLabel()
        self.update_counts(0, 0)
        layout.addWidget(self.totals)
        self.output = QLabel(f"CSV folder: {DATA_DIR}")
        self.output.setTextFormat(Qt.TextFormat.PlainText)
        self.output.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.output.setWordWrap(True)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.output, 1)
        folder_button = QPushButton("Open Data Folder")
        folder_button.clicked.connect(self.open_folder)
        folder_row.addWidget(folder_button)
        layout.addLayout(folder_row)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        legend = QLabel("All positions • Selected trackers in green • Local time")
        legend.setWordWrap(True)
        layout.addLayout(console_header(legend, self.log))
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
        self.map_view = PositionMap(toolbar, wait_for_map=True)
        self.map_message = QLabel("Start logging to see positions here.")
        self.map_message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.map_message.setWordWrap(True)
        self.map_message.setTextFormat(Qt.TextFormat.PlainText)
        map_layout.addWidget(self.map_message, 1)
        map_layout.addWidget(self.map_view, 1)
        self.map_view.unavailable.connect(self.map_error)
        self.map_view.map_ready.connect(self.map_message.hide)
        self.until_stopped.setChecked(self.preferences.value("duration") == "manual")
        panes.setSizes([620, 640])
        self.start_button.setEnabled(False)
        self.status.setText("Connect a receiver on Radio")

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

    def request_receiver(self):
        if self.worker is not None:
            self.worker.refresh_receiver.set()

    @Slot(float, float)
    def plot_receiver(self, latitude, longitude):
        self.map_view.set_receiver(latitude, longitude)

    def open_folder(self):
        """Open the same directory the recorder uses, including before first use."""
        try:
            DATA_DIR.mkdir(exist_ok=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA_DIR))):
                self.status.setText(f"Could not open {DATA_DIR}")
        except OSError as exc:
            self.status.setText(f"Could not open the recordings folder. {exc}")

    def save_preferences(self):
        """Save IDs only. A USB port can be reused by a different receiver."""
        self.preferences.setValue("minutes", self.minutes.value())
        self.preferences.setValue("duration", "manual" if self.until_stopped.isChecked() else "fixed")
        if self.session and self.session.local_id:
            key = f"trackers/{self.session.local_id}"
            self.preferences.setValue(key + "/added", ",".join(self.targets))
            # A single tracker can start directly without using Add.
            choice = self.selected_id().removeprefix("!")
            pending = "!" + choice if re.fullmatch(r"[0-9a-f]{8}", choice) else ""
            self.preferences.setValue(key + "/pending", pending)
        self.preferences.sync()

    def restore_trackers(self):
        """Restore valid IDs after handshake, using current names from the radio."""
        key = f"trackers/{self.session.local_id}"
        directory = self.session.directory()
        added = str(self.preferences.value(key + "/added", "")).split(",")
        pending = self.preferences.value(key + "/pending", "")
        for node in added:
            if re.fullmatch(r"![0-9a-f]{8}", node) and node != self.session.local_id:
                self.targets[node] = directory.get(node)
        for node, name in self.targets.items():
            self.target_list.addItem(f"{name or 'Unnamed'} - {node}")
        self.selection.setVisible(bool(self.targets))
        if (isinstance(pending, str) and re.fullmatch(r"![0-9a-f]{8}", pending)
                and pending != self.session.local_id):
            self.node.setCurrentIndex(self.node.findData(pending))
            if self.node.currentIndex() < 0:
                self.node.setEditText(pending)
        restored = set(self.targets) | {self.selected_id()}
        restored.discard("")
        if restored:
            missing = sorted(restored.difference(directory))
            self.status.setText("Verify IDs absent from the directory: " + ", ".join(missing)
                                if missing else "Previous tracker selection restored")

    def select_receiver(self):
        """A different receiver has a different node directory and selection."""
        if self.session is not None:
            self.save_preferences()
        self.session = self.receiver.currentData()
        self.revision = -1
        self.targets.clear()
        self.target_list.clear()
        self.selection.hide()
        self.node.clear()
        self.node.clearEditText()
        if self.session is None and not self.status.text().startswith("Error"):
            self.status.setText("Connect a receiver on Radio")
        self.sync_directory()
        if self.session is not None:
            self.restore_trackers()
        self.start_button.setEnabled(self.session is not None and self.session.ready)

    def sync_directory(self):
        session = self.session
        if self.worker or session is None:
            return
        if self.revision == session.revision:
            if self.activity_revision != session.activity_revision:
                self.activity_revision = session.activity_revision
                self.node.highlight_senders(session.position_senders())
            return
        self.activity_revision = session.activity_revision
        self.revision = session.revision
        nodes = [(name, node) for node, name in session.directory().items()
                 if node != session.local_id]
        self.populate_nodes(sorted(nodes, key=lambda pair: (pair[0].casefold(), pair[1])))

    def selected_id(self):
        # Editable combo boxes keep the previous index while a new ID is typed.
        index = self.node.findText(self.node.currentText())
        if index >= 0:
            return self.node.itemData(index)
        return self.node.currentText().strip().lower()

    @Slot(str, bool)
    def append_position_line(self, line, selected):
        # Insert plain text so radio-supplied names cannot be interpreted as HTML.
        scroll = self.log.verticalScrollBar()
        follow = scroll.value() == scroll.maximum()
        cursor = QTextCursor(self.log.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not self.log.document().isEmpty():
            cursor.insertBlock()
        style = QTextCharFormat()
        style.setForeground(QColor(SELECTED if selected else TEXT))
        cursor.insertText(line, style)
        if follow:
            scroll.setValue(scroll.maximum())

    def bind_capture(self, worker):
        worker.message.connect(self.append_position_line)
        worker.ready.connect(self.capture_ready)
        worker.counts.connect(self.update_counts)
        worker.position.connect(self.plot_position)
        worker.receiver.connect(self.plot_receiver)

    def populate_nodes(self, nodes):
        previous = self.selected_id()
        self.node.clear()
        for index, (name, node_id) in enumerate(nodes):
            self.node.addItem(f"{name or 'Unnamed'} - {node_id}", node_id)
            self.node.setItemData(index, name, Qt.ItemDataRole.UserRole + 1)
        self.node.highlight_senders(self.session.position_senders())
        # Never silently pick the first device or change an existing target.
        index = self.node.findData(previous)
        self.node.setCurrentIndex(index)
        if index < 0:
            self.node.setEditText(previous)
        if not self.targets:
            self.status.setText(f"{len(nodes)} known nodes • Select a tracker or enter its ID")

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
        if not self.session or not self.session.ready:
            self.status.setText("Connect a receiver on Radio first.")
            return
        if self.session.downloading_nodes:
            self.status.setText("Wait for the node download before starting Log.")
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
            port=self.session.port, bluetooth=self.session.bluetooth, nodes=nodes,
            minutes=None if self.until_stopped.isChecked() else self.minutes.value(), output=None,
        )
        self.output.setText(f"CSV folder: {DATA_DIR}")
        self.map_message.setText("Waiting for tracker coordinates…")
        self.map_message.show()
        self.map_view.reset_capture()
        self.map_view.set_trackers(nodes)
        for index, (node, name) in enumerate(self.targets.items()):
            self.target_list.item(index).setText(f"{name or 'Unnamed'} - {node}    •    0 saved")
        self.log.clear()
        self.update_counts(0, 0)
        self.duration_changed(self.until_stopped.isChecked())
        self.status.setText("Starting recording…")
        self.set_running(True)
        self.worker = CaptureThread(args, self.session)
        self.bind_capture(self.worker)
        self.worker.finished.connect(self.finished)
        self.worker.start()

    def duration_changed(self, manual):
        self.minutes.setEnabled(not manual)
        self.remaining.setVisible(not manual)
        self.remaining.setValue(0)
        self.time_left.setText("Elapsed 00:00:00" if manual else "Time left —")

    def set_inputs_enabled(self, enabled):
        self.receiver.setEnabled(enabled)
        self.start_button.setEnabled(enabled and self.session is not None and self.session.ready)
        self.node.setEnabled(enabled)
        self.add_node.setEnabled(enabled)
        self.remove_node.setEnabled(enabled)
        self.until_stopped.setEnabled(enabled)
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
            self.status.setText(f"Logging • {self.session.label} • {target}")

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
            self.status.setText(f"Logger stopped: {self.worker.error}")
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
        """Let CaptureThread flush and close all files before releasing the radio."""
        self.closing = True
        if self.worker is not None:
            self.stop_logging()
            return False
        return True

    def closeEvent(self, event):
        event.setAccepted(self.request_close())


if __name__ == "__main__":
    from ui.radio_tab import RadioWindow

    app = QApplication(sys.argv)
    configure(app)
    window = RadioWindow(LoggerWindow())
    window.show()
    try:
        sys.exit(app.exec())
    finally:
        window.logger.map_view.shutdown()
