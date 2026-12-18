"""One receiver process and independent, timestamped packet subscriptions."""

import multiprocessing
import queue
import time
from collections import deque
from threading import Event, Lock, Thread

from .worker import serve

SETUP_SECONDS = 180
DISCONNECT_SECONDS = 10


class Subscription:
    """A private FIFO. Omit capacity for lossless consumption, or bound display work."""

    def __init__(self, capacity):
        self.events = queue.Queue(maxsize=capacity)
        self.dropped = 0
        self.started = time.monotonic()

    def deliver(self, event):
        # A packet in transit at Start belongs to the previous interval.
        if event[0] >= self.started:
            try:
                self.events.put_nowait(event)
            except queue.Full:
                self.dropped += 1


class ReceiverSession(Thread):
    """One endpoint. Only the pump thread reads IPC, never the GUI or subscribers."""

    def __init__(self, port, transport):
        super().__init__(name=f"Receiver {port}")
        self.port = port
        self.transport = transport
        self.bluetooth = transport == "BLE"  # Existing logger argument compatibility.
        self._lock = Lock()
        self._subscriptions = set()
        self._nodes = {}
        self.revision = 0
        self.local_id = None
        self.position = None
        self.last_packet_at = None  # Monotonic callback time, independent of subscribers.
        self.progress = 0.0
        self.ready = False
        self.error = None
        self.status = "Connecting…"
        self.diagnostics = deque(maxlen=100)
        self._closing = Event()
        self._released = Event()
        self._released.set()

    @property
    def label(self):
        """Human-readable receiver identity. Routing still uses the endpoint."""
        with self._lock:
            name = self._nodes.get(self.local_id) or self.local_id or "Unknown"
        return f"{self.transport}-{self.port}-{' '.join(name.split())}"

    def directory(self):
        """Return a stable ID-to-short-name snapshot, including unnamed nodes."""
        with self._lock:
            return self._nodes.copy()

    def subscribe(self, capacity=0):
        """Attach to future arrivals only. Call unsubscribe when finished."""
        with self._lock:
            if not self.ready or self._closing.is_set():
                raise ConnectionError("Receiver is not connected")
            consumer = Subscription(capacity)
            self._subscriptions.add(consumer)
            self._released.clear()
            return consumer

    def unsubscribe(self, consumer):
        """Release only this subscription, after completing any associated file I/O."""
        with self._lock:
            self._subscriptions.discard(consumer)
            if not self._subscriptions:
                self._released.set()

    def disconnect(self):
        """Refuse to disconnect a busy session, even if called outside Qt."""
        with self._lock:
            if self._subscriptions:
                raise RuntimeError("Stop active consumers before disconnecting")
            self.ready = False
            self._closing.set()

    def _handle(self, kind, value):
        # Control messages update session state directly. A full subscriber
        # queue must never conceal a disconnect or a node directory change.
        if kind == "status":
            self.status = value
            self.diagnostics.append(value)
        elif kind == "node":
            number, name = value
            with self._lock:
                node = f"!{number:08x}"
                if self._nodes.get(node) != name:
                    self._nodes[node] = name
                    self.revision += 1
        elif kind == "position":
            self.position = value
        elif kind == "ready":
            with self._lock:
                self.local_id = f"!{value:08x}"
                self.ready = not self._closing.is_set()
                self.status = "Connected"
        elif kind == "progress":
            # Only the IPC pump writes this, after all prior deliveries.
            self.progress = value
        elif kind == "packet":
            if self.ready:
                self.last_packet_at = value[0]
            with self._lock:
                for consumer in self._subscriptions:
                    consumer.deliver(value)
        elif kind in ("error", "closing"):
            if kind == "error":
                self.error = f"{value} on {self.port}. Check the receiver and reconnect."
            self.ready = False
            self._closing.set()

    def run(self):
        context = multiprocessing.get_context("spawn")
        reader, writer = context.Pipe(duplex=False)
        stop = context.Event()
        process = context.Process(target=serve, args=(self.port, self.transport, writer, stop))
        try:
            process.start()
            writer.close()
            setup_deadline = time.monotonic() + SETUP_SECONDS
            while not self._closing.is_set():
                # Heartbeat messages are diagnostics, not successful setup.
                if not self.ready and time.monotonic() >= setup_deadline:
                    self.error = f"Setup timed out after {SETUP_SECONDS}s on {self.port}. Reconnect."
                    break
                if reader.poll(0.1):
                    self._handle(*reader.recv())
                elif not process.is_alive():
                    raise EOFError()
        except (Exception, SystemExit) as exc:
            self.error = f"Receiver failed ({type(exc).__name__}). Check access and reconnect."
        finally:
            self.ready = False
            self._closing.set()
            # Link loss can happen while a CSV is open. Consumers see ready=False
            # independently of queue capacity. Never apply a kill deadline to file I/O.
            self.status = "Releasing consumers…"
            self._released.wait()
            self.status = "Disconnecting…"
            stop.set()
            writer.close()
            if process.pid is not None:
                deadline = time.monotonic() + DISCONNECT_SECONDS
                # Drain in-flight messages so an IPC writer cannot stall normal close.
                while process.is_alive() and time.monotonic() < deadline:
                    try:
                        if reader.poll(0.05):
                            reader.recv()
                    except (EOFError, OSError):
                        process.join(max(0, deadline - time.monotonic()))
                        break
                if process.is_alive():
                    process.kill()
                    self.error = self.error or "Disconnect timed out. Receiver worker released."
                process.join()
            reader.close()
            process.close()
            self.status = "Disconnected"
