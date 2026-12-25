"""Desktop controls for the same capture used by position_logger.py."""

import math
import queue
import re
import sys
import time
from argparse import Namespace
from pathlib import Path

from PySide6.QtCore import QSettings, QThread, Qt, QUrl, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

# Direct execution starts inside position_logger/. Put the app before the script directory
# so the sibling position_logger.py cannot shadow the package of the same name.
if not __package__:
    app_dir = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(app_dir), str(app_dir.parents[1] / "libraries")]

from position_logger.position_logger import CaptureStop, DATA_DIR, run_logger
from shared.node_picker import NodePicker
from shared.packet_format import application, packet_row
from shared.position_map import PositionMap
from ui.desktop import SELECTED, SPACING, TEXT, configure, console_header


class CaptureThread(QThread):
    """Own a single CSV run on an already connected session."""

    ready = Signal(float)
    counts = Signal(int, int)
    position = Signal(str, int, object, object)

    def __init__(self, node, name, minutes, session):
        super().__init__()
        self.node = node
        self.args = Namespace(port=session.port, bluetooth=session.bluetooth,
                              nodes={node: name}, minutes=minutes, output=None)
        self.session = session
        self.stop = CaptureStop()
        self.error = None

    def run(self):
        try:
            run_logger(
                self.args, self.stop, lambda _: None, self.ready.emit,
                on_counts=self.counts.emit, on_position=self.position.emit,
                radio=self.session, periodic_status=False,
            )
        except (Exception, SystemExit) as exc:
            self.error = str(exc) or type(exc).__name__


class TrackerRow(QWidget):
    """Show the current or most recent run for one selected node."""

    def __init__(self, node, name):
        super().__init__()
        self.node = node
        self.started = None
        self.duration = None
        self.packets = self.saved = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        top = QHBoxLayout()
        layout.addLayout(top)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.set_name(name)
        top.addWidget(self.title, 1)
        self.start = QPushButton("Start")
        self.stop = QPushButton("Stop")
        self.remove = QPushButton("Remove")
        self.stop.setEnabled(False)
        for button in (self.start, self.stop, self.remove):
            top.addWidget(button)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.state = QLabel("Ready")
        self.state.setTextFormat(Qt.TextFormat.PlainText)
        bottom.addWidget(self.state)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setAccessibleName(f"Time remaining for {node}")
        bottom.addWidget(self.bar, 1)
        self.counts = QLabel()
        bottom.addWidget(self.counts)
        self.update_counts(0, 0)

    def set_name(self, name):
        self.title.setText(f"{name or 'Unnamed'} • {self.node}")

    def update_counts(self, packets, saved):
        self.packets, self.saved = packets, saved
        self.counts.setText(f"{packets} packets • {saved} saved")

    def clock(self, now):
        elapsed = max(0, now - self.started)
        if self.duration is None:
            prefix, seconds = "Elapsed", int(elapsed)
        else:
            remaining = max(0, self.duration - elapsed)
            self.bar.setValue(math.ceil(100 * remaining / self.duration))
            prefix, seconds = "Left", math.ceil(remaining)
        minutes, seconds = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        self.state.setText(f"{prefix} {hours:02}:{minutes:02}:{seconds:02}")


class LoggerWindow(QWidget):
    """Coordinate independent tracker files on a single shared radio."""

    recording_ready = Signal(object)

    def __init__(self):
        super().__init__()
        self.preferences = QSettings("dog-tracker-lora", "position-app")
        self.workers = {}
        self.rows = {}
        self.paths = {}
        self.display = None
        self.display_drops = 0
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
        self.target_list = QListWidget()
        self.target_list.setMinimumHeight(98)
        self.target_list.setMaximumHeight(210)
        self.target_list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        form.addRow(self.target_list)
        self.target_list.hide()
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
        form.addRow("Duration for new logs", duration)

        self.record_controls = QHBoxLayout()
        layout.addLayout(self.record_controls)
        self.start_button = QPushButton("Start all")
        self.start_button.clicked.connect(self.start_logging)
        self.stop_button = QPushButton("Stop all")
        self.stop_button.clicked.connect(self.stop_logging)
        self.stop_button.setEnabled(False)
        self.record_controls.addWidget(self.start_button)
        self.record_controls.addWidget(self.stop_button)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.poll)
        self.totals = QLabel()
        self.totals.setWordWrap(True)
        self.update_totals()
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
        legend = QLabel("All positions • Recording trackers in green • Local time")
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
        self.map_view.append_position(number, latitude, longitude, node=node)

    def request_receiver(self):
        point = self.session.position if self.session else None
        if point is not None:
            self.map_view.set_receiver(*point)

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
            self.add_row(node, name)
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
        self.rows.clear()
        self.target_list.hide()
        self.update_totals()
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
        if session is None:
            return
        if self.revision == session.revision:
            if self.activity_revision != session.activity_revision:
                self.activity_revision = session.activity_revision
                self.node.highlight_senders(session.position_senders())
            return
        self.activity_revision = session.activity_revision
        self.revision = session.revision
        directory = session.directory()
        for node, row in self.rows.items():
            if directory.get(node):
                self.targets[node] = directory[node]
                row.set_name(directory[node])
        nodes = [(name, node) for node, name in directory.items()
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
        if self.session and node == self.session.local_id:
            self.status.setText("Choose a remote tracker.")
            return None
        index = self.node.findData(node)
        name = self.node.itemData(index, Qt.ItemDataRole.UserRole + 1) if index >= 0 else None
        return node, name

    def add_row(self, node, name):
        row = TrackerRow(node, name)
        self.rows[node] = row
        item = QListWidgetItem(self.target_list)
        item.setSizeHint(row.sizeHint())
        self.target_list.setItemWidget(item, row)
        row.start.clicked.connect(lambda: self.start_nodes([node]))
        row.stop.clicked.connect(lambda: self.stop_node(node))
        row.remove.clicked.connect(lambda: self.remove_tracker(node))
        self.target_list.show()
        self.target_list.scrollToItem(item)

    def add_tracker(self):
        choice = self.tracker_choice()
        if not choice:
            return False
        node, name = choice
        if node not in self.targets:
            self.targets[node] = name
            self.add_row(node, name)
        else:
            self.target_list.scrollToItem(self.target_list.item(list(self.targets).index(node)))
        self.node.setCurrentIndex(-1)
        self.node.clearEditText()
        self.node.setFocus()
        return True

    def remove_tracker(self, node):
        if node in self.workers:
            return
        index = list(self.targets).index(node)
        self.target_list.takeItem(index)
        del self.targets[node]
        del self.rows[node]
        self.target_list.setVisible(bool(self.targets))
        self.update_totals()

    def start_logging(self):
        # Keep the quick path for a typed ID without requiring a separate Add.
        if self.node.currentText().strip() or not self.targets:
            if not self.add_tracker():
                return
        self.start_nodes(list(self.targets))

    def start_nodes(self, nodes):
        if self.closing or not self.session or not self.session.ready:
            self.status.setText("Connect a receiver on Radio first.")
            return
        if self.session.downloading_nodes:
            self.status.setText("Wait for the node download before starting Log.")
            return
        idle = [node for node in nodes if node not in self.workers]
        if not idle:
            self.status.setText("No idle trackers to start.")
            return
        if not self.workers:
            # One bounded display subscription prevents duplicate console lines.
            # Each worker owns a separate lossless subscription and file.
            try:
                self.display = self.session.subscribe(capacity=512)
            except ConnectionError as exc:
                self.status.setText(str(exc))
                return
            self.paths.clear()
            self.map_message.setText("Waiting for tracker coordinates…")
            self.map_message.show()
            self.map_view.reset_capture()
            self.log.clear()
            self.display_drops = 0
            self.receiver.setEnabled(False)
            self.timer.start()

        minutes = None if self.until_stopped.isChecked() else self.minutes.value()
        for node in idle:
            row = self.rows[node]
            row.started = None
            row.duration = None if minutes is None else minutes * 60
            row.bar.setVisible(minutes is not None)
            row.bar.setValue(100)
            row.state.setToolTip("")
            row.state.setText("Starting…")
            row.update_counts(0, 0)
            row.start.setEnabled(False)
            row.remove.setEnabled(False)
            row.stop.setEnabled(True)
            worker = CaptureThread(node, self.targets[node], minutes, self.session)
            self.workers[node] = worker
            worker.ready.connect(self.capture_ready)
            worker.counts.connect(self.update_counts)
            worker.position.connect(self.plot_position)
            worker.finished.connect(self.finished)
            worker.start()
        self.stop_button.setEnabled(True)
        self.status.setText(f"Starting {len(idle)} log(s)…")
        self.update_totals()

    def duration_changed(self, manual):
        self.minutes.setEnabled(not manual)

    @Slot(int, int)
    def update_counts(self, packets, saved):
        self.rows[self.sender().node].update_counts(packets, saved)
        self.update_totals()

    def update_totals(self):
        packets = sum(row.packets for row in self.rows.values())
        saved = sum(row.saved for row in self.rows.values())
        drops = f" • Display drops: {self.display_drops}" if self.display_drops else ""
        self.totals.setText(
            f"Active logs: {len(self.workers)} • Selected packets: {packets} • Unique positions saved: {saved}{drops}"
        )

    @Slot(float)
    def capture_ready(self, start):
        worker = self.sender()
        node = worker.node
        row = self.rows[node]
        row.started = start
        # A restarted file begins at reception 1. Leave every other track intact.
        self.map_view.begin_tracker(node, self.targets[node])
        self.paths.update(worker.args.outputs)
        self.output.setText(f"CSV: {self.paths[node]}" if len(self.paths) == 1
                            else f"Latest CSVs for {len(self.paths)} trackers in {DATA_DIR}")
        self.recording_ready.emit(self.paths.copy())
        if not worker.stop.is_set():
            self.receiver_button.setEnabled(True)
            row.clock(start)
            self.status.setText(f"Logging • {self.session.label}")

    def poll(self):
        now = time.monotonic()
        for node, worker in self.workers.items():
            row = self.rows[node]
            if row.started is not None and not worker.stop.is_set():
                row.clock(now)
        if self.display is None:
            return
        directory = None
        for _ in range(128):
            try:
                _, received, packet = self.display.events.get_nowait()
            except queue.Empty:
                break
            if application(packet) == "POSITION_APP":
                if directory is None:
                    directory = self.session.directory()
                node, _, _, line = packet_row(packet, directory, received)
                self.append_position_line(line, node in self.workers)
        if self.display.dropped != self.display_drops:
            self.display_drops = self.display.dropped
            self.update_totals()

    def stop_node(self, node):
        worker = self.workers.get(node)
        if worker and not worker.stop.is_set():
            worker.stop.set()
            row = self.rows[node]
            row.stop.setEnabled(False)
            row.state.setText("Closing…")

    def stop_logging(self):
        for node in self.workers:
            self.stop_node(node)
        self.stop_button.setEnabled(False)
        self.status.setText("Closing recordings…")

    @Slot()
    def finished(self):
        worker = self.sender()
        node = worker.node
        row = self.rows[node]
        del self.workers[node]
        row.stop.setEnabled(False)
        row.start.setEnabled(True)
        row.remove.setEnabled(True)
        if worker.error:
            row.state.setText("Error")
            row.state.setToolTip(worker.error)
            self.status.setText(f"Error • {node} • {worker.error}")
        else:
            if row.started is not None:
                row.clock(min(time.monotonic(), worker.stop.cutoff))
            row.state.setText("Stopped" if worker.stop.is_set() else "Completed")
            self.status.setText(f"{node} • {row.state.text()}")
        worker.deleteLater()
        self.update_totals()
        if self.workers:
            return
        self.timer.stop()
        self.session.unsubscribe(self.display)
        self.display = None
        self.receiver_button.setEnabled(False)
        self.receiver.setEnabled(True)
        self.stop_button.setEnabled(False)
        if not self.map_view.locations and self.map_view.receiver is None:
            self.map_message.setText("No valid coordinates received.")
        if self.closing:
            self.window().close()

    def request_close(self):
        """Keep the radio alive until every CSV worker has released its subscription."""
        self.closing = True
        if self.workers:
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
