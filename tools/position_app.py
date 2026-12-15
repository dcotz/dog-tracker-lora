"""Record tracker positions and review saved or in-progress captures in one window."""

import sys

from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from position_logger.position_logger_hmi import LoggerWindow
from position_viewer.position_viewer import Viewer


class PositionApp(QWidget):
    """Keep the live receiver session independent of the file being reviewed."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Dog tracker • Positions")
        self.resize(1360, 820)
        self.recording = None
        layout = QVBoxLayout(self)
        self.session = QHBoxLayout()
        layout.addLayout(self.session)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.logger = LoggerWindow(session_bar=self.session)
        self.viewer = Viewer()
        self.tabs.addTab(self.logger, "Record")
        self.tabs.addTab(self.viewer, "Review")
        self.tabs.currentChanged.connect(self.place_stop_button)

        self.review_button = QPushButton("Review recording")
        self.review_button.setEnabled(False)
        self.review_button.clicked.connect(self.review_recording)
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
        button.show()

    def set_recording(self, path):
        # The logger emits this only after opening the CSV and flushing the header.
        self.recording = path
        self.review_button.setToolTip(f"Open a fresh snapshot of {path.name}")
        self.review_button.setEnabled(True)

    def review_recording(self):
        if self.viewer.load_capture(self.recording):
            self.tabs.setCurrentWidget(self.viewer)

    def closeEvent(self, event):
        # Qt does not send close events to inactive tabs when their parent closes.
        event.setAccepted(self.logger.request_close())


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PositionApp()
    window.show()
    try:
        sys.exit(app.exec())
    finally:
        window.logger.map_view.shutdown()
        window.viewer.map_view.shutdown()
