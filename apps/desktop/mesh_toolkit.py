"""Monitor radios, inspect telemetry, record positions and review captures in one window."""

import sys
from pathlib import Path

# Resolve the shared radio backend independently of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "libraries"))

from PySide6.QtWidgets import (
    QApplication, QMenu, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from position_logger.position_logger_hmi import LoggerWindow
from position_viewer.position_viewer import Viewer
from radio_monitor.radio_monitor import RadioMonitor
from ui.desktop import build_label, configure
from ui.live_map import LiveMap
from ui.messages import Messages
from ui.radio_tab import RadioTab
from ui.telemetry import Telemetry


class MeshToolkit(QWidget):
    """Keep the live receiver session independent of the file being reviewed."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"Mesh Toolkit • {build_label()}")
        self.resize(1360, 820)
        self.recording = None
        self.recording_menu = QMenu(self)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.logger = LoggerWindow()
        self.viewer = Viewer()
        self.monitor = RadioMonitor()
        self.telemetry = Telemetry()
        self.messages = Messages()
        self.radio = RadioTab(self.logger, self.monitor, self.telemetry, self.messages)
        self.live_map = LiveMap(self.radio.manager)
        self.tabs.addTab(self.radio, "Radio")
        self.tabs.addTab(self.monitor, "Monitor")
        self.tabs.addTab(self.messages, "Messages")
        self.tabs.addTab(self.logger, "Log")
        self.tabs.addTab(self.live_map, "Map")
        self.tabs.addTab(self.telemetry, "Telemetry")
        # Keep Review last as new live tools are added.
        self.tabs.addTab(self.viewer, "Review")

        self.review_button = QPushButton("Review recording")
        self.review_button.setEnabled(False)
        self.review_button.clicked.connect(lambda: self.review_recording() if not self.review_button.menu() else None)
        self.logger.record_controls.addWidget(self.review_button)
        self.logger.recording_ready.connect(self.set_recording)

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
        # Inactive tabs do not receive their own close event. Radio coordinates
        # CSV finalisation and retries this close when the workers have exited.
        event.setAccepted(self.radio.request_close())


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationDisplayName("Mesh Toolkit")
    configure(app)
    window = MeshToolkit()
    window.show()
    try:
        sys.exit(app.exec())
    finally:
        window.logger.map_view.shutdown()
        window.viewer.map_view.shutdown()
        window.live_map.map_view.shutdown()
