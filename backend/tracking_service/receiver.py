"""Own one Mesh Toolkit subscription independently of browser lifetimes."""
import asyncio
from collections import deque
import queue
import secrets
import time

from .selection import Selection
from radio.manager import RadioManager
from radio.session import SendBusy, SendUnavailable, SubmissionUnknown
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
        self.local_id = self.checked = None
        self.next_read = 0

    def info(self):
        session = self.session
        ready = bool(session and session.ready and self.sub)
        target = self.selection.target
        local = self.local_id
        return dict(node=local, **self.store.appearance(local), checked=self.checked, pin=self.store.pin(local),
                    target=target.model_dump() if target else None, switching=self.switching,
                    label=session.label if session and not self.switching else None, status=self.status,
                    connected=ready, last=self.last_rx, warning=self.warning,
                    generation=self.generation, channels=session.channels() if ready else {})

    def observations(self):
        """Only the configured receiver needs a reading outside registered profiles."""
        node = self.local_id
        if not node or node in self.store.profiles or node not in self.store.observed:
            return {}
        return {node: self.store.observed[node]}

    def poll_local(self):
        session = self.session
        if time.monotonic() >= self.next_read:
            session.sample_local()
            self.next_read = time.monotonic() + 60
        sample = session.local_sample
        if not sample or sample[0] == self.checked:
            return
        self.checked, level, position = sample
        for data in (dict(portnum=3, position=position),
                     dict(portnum=67, telemetry=dict(deviceMetrics=dict(batteryLevel=level)))):
            try:
                self.store.ingest(dict(fromId=self.local_id, decoded=data), self.checked, cached=True, receiver=self.local_id)
            except (TypeError, ValueError, OverflowError):
                continue

    def receive(self, packet, now):
        self.last_rx = now
        data = packet.get("decoded") or {}
        if packet.get("encrypted") or packet.get("viaMqtt"):
            return
        if data.get("portnum") not in ("TEXT_MESSAGE_APP", 1):
            self.store.ingest(packet, now, receiver=self.local_id)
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
            raise SendUnavailable("Receiver changed. Select the channel again.")
        # Never retry a broadcast. The SDK may already have submitted it.
        if self.sending:
            raise SendBusy("Wait for the pending message")
        self.sending = True
        try:
            await asyncio.wrap_future(self.session.send_text(slot, text))
        finally:
            self.sending = False
        if generation != self.generation:
            raise SubmissionUnknown("Transmission unconfirmed (receiver changed). Check before resending.")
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
        self.store.observed.clear()
        self.local_id = self.checked = None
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
            if self.local_id != session.local_id:
                self.store.observed.clear()
            self.local_id = session.local_id
            self.checked = None
            self.next_read = 0
            self.generation = secrets.token_hex(12)
            self.messages.clear()
            self.last_rx = None
            self.status = "Connected"
        if self.sub:
            self.drain()
            if session.ready:
                self.poll_local()
            else:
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
