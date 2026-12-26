"""Transport selection and receiver ownership. The caller serializes manager operations."""

from . import bluetooth as ble, usb, wifi
from .session import ReceiverIdentities, ReceiverSession


class RadioManager:
    """Reuse one session per normalized endpoint. A closed session can be replaced."""

    def __init__(self):
        self.sessions = {}
        self._identities = ReceiverIdentities()

    @staticmethod
    def discover(bluetooth):
        """Return (endpoint, description) pairs. BLE discovery blocks the caller."""
        return (ble if bluetooth else usb).discover()

    @staticmethod
    def discover_wifi(report=None):
        """Return local (IPv4, TCP port, display name) triples. Optional report(str) runs on the calling thread."""
        return wifi.discover(report=report)

    def connect(self, port, bluetooth=False, *, skip_nodes=False):
        """Start USB or BLE with optional fast setup. Check ready before subscribing."""
        if not port:
            raise ValueError("Choose a receiver first")
        transport = "BLE" if bluetooth else "USB"
        identity = (ble if bluetooth else usb).key(port)
        return self._connect(transport, port, identity, skip_nodes=skip_nodes)

    def connect_wifi(self, host, port=wifi.DEFAULT_PORT, *, skip_nodes=False):
        """Request a LAN session, optionally omitting the initial remote directory."""
        target = wifi.endpoint(host, port)
        return self._connect("Wi-Fi", target, target, skip_nodes=skip_nodes)

    def _connect(self, transport, port, identity, *, skip_nodes=False):
        key = transport, identity
        session = self.sessions.get(key)
        if session is None or not session.is_alive():
            session = ReceiverSession(
                port, transport, identities=self._identities, skip_nodes=skip_nodes
            )
            self.sessions[key] = session
            session.start()
        elif session.skip_nodes != skip_nodes:
            # Handshake options never create a second owner for the same endpoint.
            raise ValueError("Disconnect this receiver before changing the node download option.")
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
