"""Record tracker positions and review saved or in-progress captures in one window."""

import sys

from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QMenu, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from position_logger.position_logger_hmi import LoggerWindow
from position_viewer.position_viewer import Viewer
from radio_monitor import RadioMonitor, conflict


class PositionApp(QWidget):
    """Keep the live receiver session independent of the file being reviewed."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Dog tracker • Positions")
        self.resize(1360, 820)
        self.recording = None
        self.recording_menu = QMenu(self)
        layout = QVBoxLayout(self)
        self.session = QHBoxLayout()
        layout.addLayout(self.session)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.logger = LoggerWindow(session_bar=self.session)
        self.viewer = Viewer()
        self.monitor = RadioMonitor(self.logger)
        self.logger.receiver_guard = lambda endpoint: conflict(
            endpoint, self.monitor.endpoint, "Radio Monitor"
        )
        self.tabs.addTab(self.logger, "Record")
        self.tabs.addTab(self.viewer, "Review")
        self.tabs.addTab(self.monitor, "Radio Monitor")
        self.tabs.currentChanged.connect(self.place_stop_button)

        self.review_button = QPushButton("Review recording")
        self.review_button.setEnabled(False)
        self.review_button.clicked.connect(lambda: self.review_recording() if not self.review_button.menu() else None)
        self.tabs.setCornerWidget(self.review_button)
        self.logger.recording_ready.connect(self.set_recording)

    def place_stop_button(self, index):
        # Move the same button so stopping and enabled state stay in sync across tabs.
        button = self.logger.stop_button
        if self.tabs.widget(index) is self.logger:
            self.session.removeWidget(button)
            self.logger.record_controls.addWidget(button)
        else:
            self.logger.record_controls.removeWidget(button)
            self.session.insertWidget(1, button)
        button.setText("Stop recording" if self.tabs.widget(index) is self.monitor else "Stop")
        button.show()

    def set_recording(self, paths):
        # All files have flushed headers, even before a tracker's first packet.
        self.recording_menu.clear()
        self.recording = next(iter(paths.values()))
        multiple = len(paths) > 1
        if multiple:
            for path in paths.values():
                action = self.recording_menu.addAction(path.name)
                action.triggered.connect(lambda checked=False, file=path: self.review_recording(file))
        self.review_button.setMenu(self.recording_menu if multiple else None)
        self.review_button.setToolTip("Choose a tracker CSV" if multiple else self.recording.name)
        self.review_button.setEnabled(True)

    def review_recording(self, path=None):
        if self.viewer.load_capture(path or self.recording):
            self.tabs.setCurrentWidget(self.viewer)

    def closeEvent(self, event):
        # Qt does not send close events to inactive tabs when their parent closes.
        # Stop both owners even if one of them needs asynchronous cleanup.
        monitor_done = self.monitor.request_close()
        logger_done = self.logger.request_close()
        event.setAccepted(monitor_done and logger_done)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PositionApp()
    window.show()
    try:
        sys.exit(app.exec())
    finally:
        window.logger.map_view.shutdown()
        window.viewer.map_view.shutdown()
