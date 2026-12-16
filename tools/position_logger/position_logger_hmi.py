"""Desktop controls for the same capture used by position_logger.py."""

import math
import re
import sys
import time
from argparse import Namespace
from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QCompleter, QFormLayout, QHBoxLayout, QLabel,
    QListWidget, QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

if __package__:
    from .position_logger import DATA_DIR, run_logger
else:
    from position_logger import DATA_DIR, run_logger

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


class CaptureThread(QThread):
    """Own a single CSV run on an already connected session."""

    message = Signal(str)
    ready = Signal(float)
    counts = Signal(int, int)
    position = Signal(str, int, object, object)
    receiver = Signal(float, float)

    def __init__(self, args, session):
        super().__init__()
        self.args = args
        self.session = session
        self.stop = Event()
        self.refresh_receiver = Event()
        self.error = None

    def run(self):
        try:
            run_logger(
                self.args, self.stop, self.message.emit, self.ready.emit,
                on_counts=self.counts.emit, on_position=self.position.emit,
                on_receiver=self.receiver.emit, refresh_receiver=self.refresh_receiver,
                radio=self.session, periodic_status=False,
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
        self.session = None
        self.revision = -1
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

        self.receiver = QComboBox()
        self.receiver.setPlaceholderText("Connect a receiver on Radio")
        self.receiver.currentIndexChanged.connect(self.select_receiver)
        form.addRow("Connected receiver", self.receiver)
        nodes = QHBoxLayout()
        self.node = NodePicker()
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

    def select_receiver(self):
        """A different receiver has a different node directory and selection."""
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
        self.start_button.setEnabled(self.session is not None and self.session.ready)

    def sync_directory(self):
        session = self.session
        if self.worker or session is None or self.revision == session.revision:
            return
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

    def bind_capture(self, worker):
        worker.message.connect(self.append_message)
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
        self.map_view.reset_capture()
        self.map_view.set_trackers(nodes)
        for index, (node, name) in enumerate(self.targets.items()):
            self.target_list.item(index).setText(f"{name or 'Unnamed'} - {node}    •    0 saved")
        self.map_message.setText("Waiting for tracker coordinates…")
        self.map_message.show()
        self.append_message("[Record] Starting a new session…")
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
    from radio_tab import RadioWindow

    app = QApplication(sys.argv)
    window = RadioWindow(LoggerWindow())
    window.show()
    try:
        sys.exit(app.exec())
    finally:
        window.logger.map_view.shutdown()
