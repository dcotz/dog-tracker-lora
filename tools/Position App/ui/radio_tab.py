"""Qt controls for discovering and managing shared receivers."""

import time
from html import escape

from PySide6.QtCore import QSettings, QThread, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from radio.manager import RadioManager
from radio.wifi import DEFAULT_PORT
from ui.desktop import SPACING, build_label, console_header


class Discovery(QThread):
    """Keep blocking platform discovery off the GUI thread."""

    progress = Signal(str)

    def report(self, message):
        elapsed = time.monotonic() - self.started_at
        self.progress.emit(f"[Wi-Fi refresh +{elapsed:.1f}s] {message}")

    def __init__(self, transport):
        super().__init__()
        self.transport = transport
        self.devices = []
        self.error = None

    def run(self):
        self.started_at = time.monotonic()
        try:
            if self.transport == "Wi-Fi":
                self.report("Starting discovery • no TCP connection attempted")
                self.devices = RadioManager.discover_wifi(report=self.report)
            else:
                self.devices = RadioManager.discover(self.transport == "BLE")
        except ModuleNotFoundError as exc:
            self.error = f"Missing {exc.name}. Reinstall the app requirements and restart."
        except (Exception, SystemExit) as exc:
            self.error = f"Discovery failed ({type(exc).__name__}). Check permissions and refresh."
        if self.transport == "Wi-Fi" and self.error:
            self.report(self.error)


class RadioTab(QWidget):
    """Configure receivers once and offer each ready session to both consumers."""

    def __init__(self, logger, monitor=None, telemetry=None, messages=None):
        super().__init__()
        self.logger = logger
        self.monitor = monitor
        self.telemetry = telemetry
        self.messages = messages
        self.manager = RadioManager()
        self.scan = None
        self.closing = False
        self.rows = []
        self.states = {}
        self.releasing = False
        layout = QVBoxLayout(self)
        layout.setSpacing(SPACING)
        layout.addWidget(QLabel("Connect different radios over USB, Bluetooth LE or Wi-Fi. Choose one receiver in each tab."
                                if monitor else "Connect a receiver, then open Log."))
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.transport = QComboBox()
        self.transport.addItem("USB serial", "USB")
        self.transport.addItem("Bluetooth LE", "BLE")
        self.transport.addItem("Wi-Fi (LAN)", "Wi-Fi")
        self.preferences = QSettings("dog-tracker-lora", "position-app")
        self.transport.setCurrentIndex(max(0, self.transport.findData(self.preferences.value("transport", "USB"))))
        self.host = QLineEdit()
        self.host.setPlaceholderText("Receiver LAN hostname or private IPv4")
        self.host.setAccessibleName("Receiver LAN host")
        self.host.setMaxLength(253)
        self.host.setText(str(self.preferences.value("wifi/host", "")))
        self.tcp_port = QSpinBox()
        self.tcp_port.setRange(1, 65535)
        self.tcp_port.setPrefix("TCP ")
        self.tcp_port.setAccessibleName("Receiver TCP port")
        try:
            saved_port = int(self.preferences.value("wifi/port", DEFAULT_PORT))
        except (TypeError, ValueError, OverflowError):
            saved_port = DEFAULT_PORT
        self.tcp_port.setValue(saved_port if 1 <= saved_port <= 65535 else DEFAULT_PORT)
        self.receiver = QComboBox()
        self.receiver.activated.connect(self.remember_receiver)
        self.receiver.currentIndexChanged.connect(
            lambda index: self.open_button.setEnabled(index >= 0 and self.scan is None)
        )
        self.receiver.setPlaceholderText("Select a receiver")
        self.refresh = QPushButton("Refresh")
        self.open_button = QPushButton("Connect")
        self.host.textEdited.connect(lambda: self.receiver.setCurrentIndex(-1))
        self.host.textChanged.connect(self.update_wifi_button)
        self.host.returnPressed.connect(self.open_button.click)
        controls.addWidget(self.transport)
        controls.addWidget(self.host, 1)
        controls.addWidget(self.tcp_port)
        controls.addWidget(self.receiver, 1)
        controls.addWidget(self.refresh)
        controls.addWidget(self.open_button)
        self.skip_nodes = QCheckBox("Fast connection")
        self.skip_nodes.setChecked(True)
        self.skip_nodes.setToolTip(
            "Skip the remote node database on new connections. Download it later from the selected receiver."
        )
        layout.addWidget(self.skip_nodes)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        heading = QHBoxLayout()
        layout.addLayout(heading)
        self.heading = QLabel("Receiver sessions • Disconnected")
        heading.addWidget(self.heading, 1)
        self.release = QPushButton("Disconnect selected")
        self.release.setEnabled(False)
        self.download = QPushButton("Download node database")
        self.download.setEnabled(False)
        self.download.setToolTip("Select a connected receiver row. Stop Log and Monitor first. Live traffic can pause.")
        self.download.clicked.connect(self.download_nodes)
        heading.addWidget(self.download)
        heading.addWidget(self.release)
        columns = ("Receiver short name", "Communication", "Interface", "Connection",
                   "Application", "Nodes", "Last RX")
        self.sessions = QTableWidget(0, len(columns))
        self.sessions.setHorizontalHeaderLabels(columns)
        self.sessions.verticalHeader().hide()
        self.sessions.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sessions.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.sessions.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.sessions.setAlternatingRowColors(True)
        self.sessions.setWordWrap(False)
        header = self.sessions.horizontalHeader()
        for column, width in enumerate((175, 150, 210, 170, 225, 75, 180)):
            self.sessions.setColumnWidth(column, max(width, header.sectionSizeHint(column)))
        header.setStretchLastSection(True)
        layout.addWidget(self.sessions, 1)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        layout.addLayout(console_header(QLabel("Connection diagnostics"), self.log))
        layout.addWidget(self.log, 2)
        self.transport.currentIndexChanged.connect(lambda: self.discover())
        self.refresh.clicked.connect(lambda: self.discover(refresh=True))
        self.open_button.clicked.connect(self.open_radio)
        self.release.clicked.connect(self.disconnect_selected)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.sync)
        self.timer.start(150)
        self.discover(refresh=True)

    def remember_receiver(self):
        if self.transport_key == "Wi-Fi":
            target = self.receiver.currentData()
            if target:
                self.host.setText(target[0])
                self.tcp_port.setValue(target[1])
                self.status.setText("Check the selected address, then click Connect.")
            return
        endpoint = self.receiver.currentData()
        if endpoint:
            self.preferences.setValue(f"receiver/{self.transport_key}", endpoint)

    def update_wifi_button(self):
        if self.transport.currentData() == "Wi-Fi":
            self.open_button.setEnabled(self.scan is None and bool(self.host.text().strip()))

    def discover(self, *, refresh=False):
        if self.scan or self.closing:
            return
        self.transport_key = self.transport.currentData()
        self.preferences.setValue("transport", self.transport_key)
        self.receiver.clear()
        network = self.transport_key == "Wi-Fi"
        self.host.setVisible(network)
        self.tcp_port.setVisible(network)
        self.receiver.setPlaceholderText("Discovered radios" if network else "Select a receiver")
        self.receiver.setEnabled(not network)
        if network and not refresh:
            # Switching to Wi-Fi manually leaves discovery to the Refresh button.
            self.update_wifi_button()
            self.status.setText("Click Refresh to find local radios or enter a host and TCP port.")
            return
        self.status.setText("Discovering receivers…")
        self.transport.setEnabled(False)
        self.refresh.setEnabled(False)
        self.open_button.setEnabled(False)
        self.scan = Discovery(self.transport_key)
        self.scan.progress.connect(self.log.appendPlainText, Qt.ConnectionType.QueuedConnection)
        self.scan.finished.connect(self.discovered)
        self.scan.start()

    def discovered(self):
        scan, self.scan = self.scan, None
        scan.deleteLater()
        if self.closing:
            return
        self.transport.setEnabled(True)
        self.refresh.setEnabled(True)
        if self.transport_key == "Wi-Fi":
            # Never overwrite a manual address or connect as a side effect of discovery.
            for host, port, label in scan.devices:
                self.receiver.addItem(f"{label} — {host}:{port}", (host, port))
            self.receiver.setCurrentIndex(-1)
            self.receiver.setEnabled(bool(scan.devices))
            self.update_wifi_button()
            self.status.setText(scan.error or (
                f"Found {len(scan.devices)}. Choose a discovered radio or enter a host manually."
                if scan.devices else "No Wi-Fi radios advertised. Try Refresh or enter the receiver IP manually."
            ))
            return
        for port, description in scan.devices:
            self.receiver.addItem(f"{description} — {port}", port)
        saved = self.preferences.value(f"receiver/{self.transport_key}", "")
        # Never substitute the only attached device for a missing saved endpoint.
        index = self.receiver.findData(saved) if saved else (0 if len(scan.devices) == 1 else -1)
        self.receiver.setCurrentIndex(index)
        self.remember_receiver()
        self.open_button.setEnabled(index >= 0)
        self.status.setText(scan.error or ("Choose a receiver and click Connect." if scan.devices
                                           else "No receivers found. Check the connection and refresh."))

        if saved and index < 0 and not scan.error:
            self.status.setText("Saved receiver unavailable. Choose a receiver or refresh.")

    def open_radio(self):
        try:
            if self.transport_key == "Wi-Fi":
                host = self.host.text().strip()
                port = self.tcp_port.value()
                session = self.manager.connect_wifi(
                    host, port, skip_nodes=self.skip_nodes.isChecked()
                )
                self.preferences.setValue("wifi/host", host)
                self.preferences.setValue("wifi/port", port)
            else:
                self.remember_receiver()
                session = self.manager.connect(
                    self.receiver.currentData(), self.transport_key == "BLE",
                    skip_nodes=self.skip_nodes.isChecked(),
                )
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.sync()
        # A failed connection may already have finished during sync.
        if session in self.rows:
            self.sessions.selectRow(self.rows.index(session))
            self.status.setText(f"{session.label} • {session.status}")

    def users(self, session):
        active = []
        if self.logger.worker and self.logger.session is session:
            active.append("Log")
        if self.monitor and self.monitor.session is session:
            active.append("Monitor")
        return active

    def selected_session_row(self):
        """A cleared selection can still have a current cell in Qt."""
        selected = self.sessions.selectionModel().selectedRows()
        return selected[0].row() if selected else -1

    def show_session(self, row, session, directory, connection, applications):
        """Refresh changed cells without disturbing selection or the scroll position."""
        name = directory.get(session.local_id) or session.local_id or "—"
        transport = {"USB": "USB serial", "BLE": "Bluetooth LE"}.get(session.transport, session.transport)
        last_rx = "—"
        if session.ready:
            last = session.last_packet_at
            if last is None:
                last_rx = "No packets yet"
            else:
                age = max(0, int(time.monotonic() - last))
                last_rx = ("Quiet • " if age >= 60 else "") + f"{age}s ago"
        cells = (" ".join(name.split()), transport, session.port, connection,
                 applications, str(len(directory)), last_rx)
        for column, value in enumerate(cells):
            item = self.sessions.item(row, column)
            if item is None:
                item = QTableWidgetItem()
                self.sessions.setItem(row, column, item)
            if item.text() != value:
                item.setText(value)
                item.setToolTip(f"<pre>{escape(value)}</pre>")

    def download_nodes(self):
        row = self.selected_session_row()
        if row < 0:
            return
        session = self.rows[row]
        users = self.users(session)
        if users:
            self.status.setText("Stop " + " and ".join(users) + " before downloading nodes.")
            return
        try:
            session.download_nodes()
        except (ConnectionError, RuntimeError) as exc:
            self.status.setText(str(exc))
            return
        self.sync()

    def disconnect_selected(self):
        index = self.selected_session_row()
        if index < 0:
            return
        session = self.rows[index]
        users = self.users(session)
        if users:
            self.status.setText("Stop " + " and ".join(users) + " before disconnecting this receiver.")
            return
        if self.messages and self.messages.session is session:
            self.messages.release()
        try:
            session.disconnect()
        except RuntimeError as exc:
            self.status.setText(str(exc))
            return
        self.status.setText(f"Disconnecting {session.label}…")
        self.sync()

    @staticmethod
    def offer(combo, ready):
        # Keep an existing choice stable when another endpoint connects. Never
        # silently switch a consumer to a different radio after link loss.
        previous = combo.currentData()
        existing = [combo.itemData(i) for i in range(combo.count())]
        if existing == ready:
            for index, session in enumerate(ready):
                if combo.itemText(index) != session.label:
                    combo.setItemText(index, session.label)
            return
        combo.blockSignals(True)
        combo.clear()
        for session in ready:
            combo.addItem(session.label, session)
        index = ready.index(previous) if previous in ready else -1
        if not existing and len(ready) == 1:
            index = 0
        combo.setCurrentIndex(index)
        combo.blockSignals(False)
        if previous is not combo.currentData():
            combo.currentIndexChanged.emit(index)

    def sync(self):
        # The GUI polls session snapshots. A tab with an active consumer keeps
        # its selected session until that consumer releases its subscription.
        if self.closing:
            self.window().close()
            return
        for closed in self.manager.remove_closed():
            while closed.diagnostics:
                self.log.appendPlainText(closed.diagnostics.popleft())
            message = f"{closed.label} • Disconnected"
            if closed.error:
                message += f" • {closed.error}"
            self.status.setText(message)
            self.log.appendPlainText(message)
        sessions = list(self.manager.sessions.values())
        if sessions != self.rows:
            # Keep the same receiver selected if rows above it disappear.
            # Removing the selected receiver must not arm Disconnect for another.
            row = self.selected_session_row()
            previous = self.rows[row] if row >= 0 else None
            self.sessions.setRowCount(0)
            self.rows = sessions
            self.sessions.setRowCount(len(sessions))
            if previous in sessions:
                self.sessions.selectRow(sessions.index(previous))
            self.states = {s: state for s, state in self.states.items() if s in sessions}
        self.heading.setText("Receiver sessions" if sessions else "Receiver sessions • Disconnected")
        ready = []
        for index, session in enumerate(sessions):
            while session.diagnostics:
                self.log.appendPlainText(session.diagnostics.popleft())
            if session.ready:
                ready.append(session)
            apps = self.users(session)
            if self.messages and self.messages.session is session:
                apps.append("Messages")
            # Telemetry reads snapshots and never holds a disconnect-blocking subscription.
            if self.telemetry is not None and self.telemetry.receiver.currentData() is session:
                apps.append("Telemetry")
            activity = (" + ".join(apps) or "Idle") if session.ready else "—"
            detail = session.status if session.is_alive() else "Disconnected"
            if not session.ready and detail == "Connected":
                detail = "Disconnecting…"
            directory = session.directory()
            self.show_session(index, session, directory, detail, activity)
            if session.ready:
                detail += f" • {activity}"
            state = f"{session.label} • {detail} • {len(directory)} nodes"
            if self.states.get(session) != detail:
                self.states[session] = detail
                message = session.error or state
                self.status.setText(message)
                self.log.appendPlainText(message)
        row = self.selected_session_row()
        self.release.setEnabled(row >= 0 and sessions[row].is_alive())
        self.download.setEnabled(
            row >= 0 and sessions[row].ready
            and not sessions[row].downloading_nodes
        )
        if not self.logger.worker:
            self.offer(self.logger.receiver, ready)
            self.logger.sync_directory()
        if self.monitor and self.monitor.subscription is None:
            self.offer(self.monitor.receiver, ready)
        if self.telemetry is not None:
            self.offer(self.telemetry.receiver, ready)
        if self.messages:
            self.offer(self.messages.receiver, ready)

    def request_close(self):
        """Stop consumers first and keep the event loop alive during cleanup."""
        if not self.closing:
            self.logger.save_preferences()
            self.preferences.sync()
        self.closing = True
        self.window().setEnabled(False)
        if self.messages:
            self.messages.release()
        if self.monitor and self.monitor.subscription is not None:
            self.monitor.halt()
        if self.logger.closing and self.logger.worker is not None:
            return False
        if not self.logger.request_close():
            return False
        if not self.releasing:
            self.releasing = True
            self.manager.shutdown()
        return self.scan is None and all(not s.is_alive() for s in self.manager.sessions.values())


class RadioWindow(QTabWidget):
    """Standalone logger host using the same Radio controls as the combined app."""

    def __init__(self, logger):
        super().__init__()
        self.setWindowTitle(f"Position logger • {build_label()}")
        self.resize(1280, 680)
        self.logger = logger
        self.radio = RadioTab(logger)
        self.addTab(self.radio, "Radio")
        self.addTab(logger, "Log")

    def closeEvent(self, event):
        event.setAccepted(self.radio.request_close())
