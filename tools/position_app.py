"""Record tracker positions and review saved or in-progress captures in one window."""

import sys

from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from position_logger.position_logger_hmi import LoggerWindow
from position_viewer.position_viewer import Viewer


class PositionApp(QWidget):
    """Keep the live serial session independent of the file being reviewed."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Dog tracker • Positions")
        self.resize(1360, 820)
        self.recording = None
        layout = QVBoxLayout(self)
        session = QHBoxLayout()
        layout.addLayout(session)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.logger = LoggerWindow(session_bar=session)
        self.viewer = Viewer()
        self.tabs.addTab(self.logger, "Record")
        self.tabs.addTab(self.viewer, "Review")

        self.review_button = QPushButton("Review recording")
        self.review_button.setEnabled(False)
        self.review_button.clicked.connect(self.review_recording)
        self.tabs.setCornerWidget(self.review_button)
        self.logger.recording_ready.connect(self.set_recording)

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
