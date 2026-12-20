"""Transport selection and receiver ownership. The caller serializes manager operations."""

from . import bluetooth as ble, usb, wifi
from .session import ReceiverSession


class RadioManager:
    """Reuse one session per normalized endpoint. A closed session can be replaced."""

    def __init__(self):
        self.sessions = {}

    @staticmethod
    def discover(bluetooth):
        """Return (endpoint, description) pairs. BLE discovery blocks the caller."""
        return (ble if bluetooth else usb).discover()

    @staticmethod
    def discover_wifi():
        """Return local (IPv4, TCP port, display name) triples. Call off the UI thread."""
        return wifi.discover()

    def connect(self, port, bluetooth=False):
        """Start or reuse an asynchronous session. Check ready before subscribing."""
        if not port:
            raise ValueError("Choose a receiver first")
        transport = "BLE" if bluetooth else "USB"
        return self._connect(transport, port, (ble if bluetooth else usb).key(port))

    def connect_wifi(self, host, port=wifi.DEFAULT_PORT):
        """Start or reuse a LAN session. Resolution and handshake are asynchronous."""
        target = wifi.endpoint(host, port)
        return self._connect("Wi-Fi", target, target)

    def _connect(self, transport, port, identity):
        key = transport, identity
        for session in self.sessions.values():
            if session.is_alive() and session.transport != transport:
                raise ValueError("Disconnect other radios first. Different transports may address the same device.")
        session = self.sessions.get(key)
        if session is None or not session.is_alive():
            session = ReceiverSession(port, transport)
            self.sessions[key] = session
            session.start()
        return session

    def remove_closed(self):
        """Return finished sessions for final diagnostics after receiver cleanup."""
        closed = []
        for key, session in list(self.sessions.items()):
            if not session.is_alive():
                closed.append(self.sessions.pop(key))
        return closed

    def shutdown(self):
        """Request asynchronous shutdown after all consumers have stopped."""
        for session in self.sessions.values():
            if session.is_alive():
                session.disconnect()
