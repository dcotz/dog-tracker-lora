"""Transport selection and receiver ownership. The caller serializes manager operations."""

from . import bluetooth as ble, usb
from .session import ReceiverSession


class RadioManager:
    """Reuse one session per normalized endpoint. A closed session can be replaced."""

    def __init__(self):
        self.sessions = {}

    @staticmethod
    def discover(bluetooth):
        """Return (endpoint, description) pairs. BLE discovery blocks the caller."""
        return (ble if bluetooth else usb).discover()

    def connect(self, port, bluetooth=False):
        """Start or reuse an asynchronous session. Check ready before subscribing."""
        # A USB port and BLE address cannot establish distinct physical identities.
        if not port:
            raise ValueError("Choose a receiver first")
        key = bluetooth, (ble if bluetooth else usb).key(port)
        for session in self.sessions.values():
            if session.is_alive() and session.bluetooth != bluetooth:
                raise ValueError("Disconnect other radios first. USB and BLE may address the same device.")
        session = self.sessions.get(key)
        if session is None or not session.is_alive():
            session = ReceiverSession(port, bluetooth)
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
