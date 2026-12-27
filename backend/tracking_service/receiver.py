"""Own one Mesh Toolkit subscription independently of browser lifetimes."""
import asyncio
from collections import deque
import queue
import secrets
import time

from .selection import Selection
from radio.manager import RadioManager
from radio.readings import packet_sender


class Receiver:
    def __init__(self, store, override):
        self.store = store
        self.selection = Selection(store.db, override)
        self.switching = False
        self.sending = False
        self.manager = RadioManager()
        self.session = self.sub = None
        self.generation = None
        self.retry_at = 0
        self.messages = deque(maxlen=100)
        self.status = "Starting" if self.selection.target else "No receiver configured"
        self.last_rx = None
        self.warning = None

    def info(self):
        session = self.session
        ready = bool(session and session.ready and self.sub)
        target = self.selection.target
        return dict(target=target.model_dump() if target else None, switching=self.switching,
                    label=session.label if session and not self.switching else None, status=self.status,
                    connected=ready, last=self.last_rx, warning=self.warning,
                    generation=self.generation, channels=session.channels() if ready else {})

    def receive(self, packet, now):
        self.last_rx = now
        data = packet.get("decoded") or {}
        if packet.get("encrypted") or packet.get("viaMqtt"):
            return
        if data.get("portnum") not in ("TEXT_MESSAGE_APP", 1):
            self.store.ingest(packet, now)
            return
        slot = packet.get("channel", 0)
        sender = packet_sender(packet)
        if (packet.get("to") != 0xffffffff or packet.get("pkiEncrypted") or
                slot not in self.session.channels() or not sender):
            return
        text = data.get("text")
        if text is None:
            text = data.get("payload", b"").decode("utf8")
        if isinstance(text, str) and text.strip():
            self.messages.append(dict(at=now, node=sender, slot=slot, text=text[:512],
                                      name=self.session.directory().get(sender), sent=False))

    async def send(self, slot, text, generation):
        if not self.sub or generation != self.generation:
            raise ConnectionError("Receiver changed")
        # Never retry a broadcast. The SDK may already have submitted it.
        if self.sending:
            raise RuntimeError("Wait for the pending message")
        self.sending = True
        try:
            await asyncio.wrap_future(self.session.send_text(slot, text))
        finally:
            self.sending = False
        if generation != self.generation:
            raise ConnectionError("Session changed during submission")
        self.messages.append(dict(at=time.time(), slot=slot, text=text, sent=True))

    def drain(self):
        for _ in range(256):
            try:
                _, utc, packet = self.sub.events.get_nowait()
            except queue.Empty:
                return
            try:
                self.receive(packet, utc.timestamp())
            except (TypeError, ValueError, AttributeError, OverflowError):
                continue

    def release(self):
        if self.sub:
            self.session.unsubscribe(self.sub)
            self.sub = None

    def select(self, target):
        """Invalidate the old channel generation before starting teardown."""
        if self.sending or self.switching:
            raise RuntimeError("Wait for the pending send or receiver change")
        self.selection.save(target)
        self.release()
        self.manager.shutdown()
        self.switching = True
        self.generation = self.last_rx = self.warning = None
        self.messages.clear()
        self.retry_at = 0
        self.status = "Switching receiver" if target else "Disconnecting"

    def tick(self):
        if self.switching:
            # The worker may still own the serial port or BLE link.
            if self.session and self.session.is_alive():
                return
            self.session = None
            self.switching = False
            self.status = "Connecting" if self.selection.target else "No receiver configured"
        if not self.selection.target or time.monotonic() < self.retry_at:
            return
        if not self.session:
            self.manager.remove_closed()
            self.session = self.selection.target.connect(self.manager)
            self.status = "Connecting"
        session = self.session
        if session.ready and not self.sub:
            self.sub = session.subscribe()
            self.generation = secrets.token_hex(12)
            self.messages.clear()
            self.last_rx = None
            self.status = "Connected"
        if self.sub:
            self.drain()
            if not session.ready:
                self.release()
                self.status = "Disconnecting"
        if not session.is_alive():
            self.status = (session.error or "Disconnected") + " · retrying in 10s"
            self.session = None
            self.retry_at = time.monotonic() + 10

    async def run(self):
        try:
            while True:
                try:
                    self.tick()
                except ConnectionError:
                    pass  # Lost the link between ready and subscribe.
                except Exception as error:
                    self.warning = f"Receiver processing error ({type(error).__name__})"
                    self.release()
                    self.manager.shutdown()
                    self.retry_at = time.monotonic() + 10
                await asyncio.sleep(.2)
        finally:
            self.release()
            self.manager.shutdown()
            if self.session:
                await asyncio.to_thread(self.session.join)
