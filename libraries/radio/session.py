"""One receiver process and independent, timestamped packet subscriptions."""

import multiprocessing
import queue
import time
from collections import deque
from concurrent.futures import Future
from threading import Event, Lock, Thread, Timer

from .readings import Readings, packet_reading, packet_sender, update
from .worker import serve

SEND_SECONDS = 15
SETUP_SECONDS = 180
DISCONNECT_SECONDS = 10


class SendBusy(RuntimeError):
    """Another operation prevented queueing a new message."""


class InvalidMessage(ValueError):
    """Message validation failed before queueing."""


class SendUnavailable(ConnectionError):
    """The selected link or channel rejected the message before queueing."""


class SubmissionUnknown(ConnectionError):
    """The worker may already have submitted the broadcast. Never auto-retry."""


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


class ReceiverIdentities:
    """Reserve each reported local node ID for one session within a RadioManager."""

    def __init__(self):
        self._lock = Lock()
        self._owners = {}

    def claim(self, session):
        """Return the winning session even when two handshake threads finish together."""
        # Never acquire a session lock here. Each caller already holds its own.
        with self._lock:
            return self._owners.setdefault(session.local_id, session)

    def release(self, session):
        """A rejected duplicate must never release the original receiver's claim."""
        with self._lock:
            if self._owners.get(session.local_id) is session:
                del self._owners[session.local_id]


class ReceiverSession(Thread):
    """One endpoint. Only the pump thread reads IPC, never the GUI or subscribers."""

    def __init__(self, port, transport, *, identities=None, skip_nodes=False):
        super().__init__(name=f"Receiver {port}")
        self._identities = identities if identities is not None else ReceiverIdentities()
        self.port = port
        self.transport = transport
        self.skip_nodes = skip_nodes
        self.bluetooth = transport == "BLE"  # Existing logger argument compatibility.
        self._lock = Lock()
        self._subscriptions = set()
        self._nodes = {}
        self._channels = {}
        self._outgoing = queue.SimpleQueue()
        self._sending = None
        self._draining_send = False
        self.downloading_nodes = False
        self._download_count = 0
        self._readings = {}
        self._telemetry_senders = set()
        self._packet_senders = set()
        self._position_senders = set()
        self.activity_revision = 0
        self.revision = 0
        self.local_id = None
        self.position = None
        self.local_sample = None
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

    def sample_local(self):
        """Schedule a read-only SDK snapshot. local_sample changes on completion."""
        with self._lock:
            if self.ready and not self._closing.is_set():
                self._outgoing.put("sample_local")

    def channels(self):
        """Return enabled channel slots and names from the receiver handshake."""
        with self._lock:
            return self._channels.copy()

    def download_nodes(self):
        """Start a directory refresh. Live traffic can pause during the transfer."""
        with self._lock:
            if not self.ready or self._closing.is_set():
                raise ConnectionError("Select a connected receiver.")
            self._check_sender()
            if self.downloading_nodes:
                raise RuntimeError("Wait for the current transfer to finish.")
            if any(not sub.events.maxsize for sub in self._subscriptions):
                raise RuntimeError("Stop recording before downloading nodes.")
            self._download_count = 0
            self._download_start = self._last_node = time.monotonic()
            self.downloading_nodes = True
            self.status = "Downloading node database…"
            self.diagnostics.append(f"[{self.transport} {self.port}] Requesting node database only")
            self._outgoing.put("download_nodes")

    def _check_sender(self):
        # Caller holds the lock. A timeout releases the caller, not the SDK writer.
        if self._draining_send:
            raise SendBusy("Previous send still outstanding. Wait or reconnect the receiver.")
        if self._sending is not None:
            raise SendBusy("A message is still pending.")

    def send_text(self, slot, text):
        """Broadcast UTF-8 text. Future success means SDK submission within 15s only."""
        if not text.strip() or len(text.encode("utf-8")) > 200:
            raise InvalidMessage("Enter a message of 1–200 UTF-8 bytes.")
        with self._lock:
            if not self.ready or self._closing.is_set() or slot not in self._channels:
                raise SendUnavailable("Select an active channel on a connected receiver.")
            if self.downloading_nodes:
                raise SendBusy("Wait for the node download to finish.")
            self._check_sender()
            result = Future()
            # Submission is irrevocable once queued. Never retry on a new session.
            result.set_running_or_notify_cancel()
            deadline = time.monotonic() + SEND_SECONDS
            # Independent of the pipe and SDK. A cancelled timer may already be
            # waiting on the lock, so bind it to this exact Future.
            timer = Timer(SEND_SECONDS, self._expire_send, args=(result,))
            timer.daemon = True
            timer.start()
            self._sending = (result, deadline, timer)
            self._outgoing.put((slot, self._channels[slot], text, deadline))
            return result

    @staticmethod
    def _timeout_error():
        return SubmissionUnknown(
            f"Transmission unconfirmed ({SEND_SECONDS}s timeout). Check before resending."
        )

    def _expire_send(self, result):
        with self._lock:
            if self._sending is None or self._sending[0] is not result:
                return
            self._sending = None
            self._draining_send = True
        result.set_exception(self._timeout_error())

    def _finish_send(self, error):
        with self._lock:
            # The worker emits exactly one reply per command. No subsequent
            # send can enter this session until the expired reply is consumed.
            if self._sending is None:
                self._draining_send = False
                return
            result, deadline, timer = self._sending
            self._sending = None
            timer.cancel()
            expired = time.monotonic() >= deadline
            disconnected = self._closing.is_set() or not self.ready

        # Future callbacks can re-enter the session. Run them outside its lock.
        if expired:
            result.set_exception(self._timeout_error())
        elif error or disconnected:
            # Only display known diagnostics. Never forward arbitrary worker text.
            if disconnected or error == "receiver disconnected":
                reason = "receiver disconnected"
            elif error == "TimeoutError":
                reason = "worker timeout"
            elif error == "ConnectionError":
                reason = "link or channel unavailable"
            else:
                reason = "radio write error"
            result.set_exception(SubmissionUnknown(
                f"Transmission unconfirmed ({reason}). Check before resending."
            ))
        else:
            result.set_result(None)

    def _update_directory_locked(self, node, name=None):
        """Publish a directory change while the caller holds the session lock."""
        # Live readings carry no name. Only an explicit SDK update (including
        # an empty short name) can replace an existing directory entry.
        if name is None:
            if node in self._nodes:
                return
            name = ""
        if self._nodes.get(node) != name:
            self._nodes[node] = name
            self.revision += 1

    def directory(self):
        """Return a stable ID-to-short-name snapshot, including unnamed nodes."""
        with self._lock:
            return self._nodes.copy()

    def packet_senders(self):
        """Snapshot identifiable senders heard since ready, including encrypted traffic."""
        with self._lock:
            return self._packet_senders.copy()

    def position_senders(self):
        """Snapshot IDs heard on the position port, regardless of coordinate validity."""
        with self._lock:
            return self._position_senders.copy()

    def telemetry_senders(self):
        """Snapshot remote IDs heard on the telemetry port since this session became ready."""
        with self._lock:
            return self._telemetry_senders.difference((self.local_id,))

    def readings(self, nodes):
        """Snapshot immutable last readings by canonical ID without subscribing."""
        with self._lock:
            return {node: self._readings.get(node, Readings()) for node in nodes}

    def subscribe(self, capacity=0):
        """Attach to future arrivals only. Call unsubscribe when finished."""
        with self._lock:
            if not self.ready or self._closing.is_set():
                raise ConnectionError("Receiver is not connected")
            if self.downloading_nodes and not capacity:
                raise ConnectionError("Wait for the node download before recording.")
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
        elif kind == "channels":
            with self._lock:
                self._channels = value
        elif kind == "sent":
            self._finish_send(value)
        elif kind == "nodes_complete":
            with self._lock:
                self.downloading_nodes = False
                self.status = "Connected"
            self.diagnostics.append(
                f"[{self.transport} {self.port}] Node download complete • {self._download_count} records "
                f"in {time.monotonic() - self._download_start:.1f}s"
            )
        elif kind in ("node", "directory_node"):
            if kind == "directory_node":
                self._last_node = time.monotonic()
                self._download_count += 1
                if self._download_count == 1 or self._download_count % 25 == 0:
                    self.diagnostics.append(f"[{self.transport} {self.port}] Node records: {self._download_count}")
            number, name = value
            with self._lock:
                self._update_directory_locked(f"!{number:08x}", name)
        elif kind == "readings":
            number, sample = value
            with self._lock:
                self._readings[f"!{number:08x}"] = sample
        elif kind == "local_sample":
            self.local_sample = value
        elif kind == "position":
            self.position = value
            # The SDK can refresh the local position outside packet callbacks.
            # A matching cache poll must not replace the real receipt timestamp.
            if self.local_id and value is not None:
                with self._lock:
                    old = self._readings.get(self.local_id, Readings())
                    if old.point != value:
                        self._readings[self.local_id] = update(
                            old, None, {"latitude": value[0], "longitude": value[1]}
                        )
        elif kind == "ready":
            with self._lock:
                if self._closing.is_set():
                    return
                if type(value) is not int or not 0 < value < 0xffffffff:
                    self.error = f"Invalid receiver node ID on {self.port}. Check the radio and reconnect."
                    self._closing.set()
                    return
                self.local_id = f"!{value:08x}"
                owner = self._identities.claim(self)
                if owner is not self:
                    self.error = (f"Duplicate receiver {self.local_id} on {self.transport} {self.port}. "
                                  f"Already in use on {owner.transport} {owner.port}. "
                                  "Use the existing session or wait for it to disconnect.")
                    self.diagnostics.append(self.error)
                    self._closing.set()
                    return
                self.ready = True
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
            # Keep presentation work outside the capture queue. Only the pump
            # writes these snapshots, so idle tabs never accumulate a backlog.
            if self.ready:
                fields = packet_reading(value[2])
                sender = fields[0] if fields else packet_sender(value[2])
                with self._lock:
                    # Activity is independent of the node directory and display filters.
                    if sender and sender not in self._packet_senders:
                        self._packet_senders.add(sender)
                        self.activity_revision += 1
                    if fields:
                        node, metrics, position, is_telemetry = fields
                        # Directory snapshots can contain old metrics. Only live packets qualify.
                        if is_telemetry:
                            self._telemetry_senders.add(node)
                        elif node not in self._position_senders:
                            self._position_senders.add(node)
                            self.activity_revision += 1
                        old = self._readings.get(node, Readings())
                        self._readings[node] = update(old, metrics, position, value[1])
                        self._update_directory_locked(node)
        elif kind in ("error", "closing"):
            if kind == "error":
                self.error = f"{value} on {self.port}. Check the receiver and reconnect."
            self.ready = False
            self._closing.set()

    def run(self):
        # Hold ownership until subscribers finish their files and the worker exits.
        try:
            self._run_worker()
        finally:
            self._identities.release(self)

    def _run_worker(self):
        context = multiprocessing.get_context("spawn")
        reader, writer = context.Pipe(duplex=True)
        stop = context.Event()
        process = context.Process(
            target=serve, args=(self.port, self.transport, writer, stop),
            kwargs={"skip_nodes": self.skip_nodes},
        )
        try:
            process.start()
            writer.close()
            setup_deadline = time.monotonic() + SETUP_SECONDS
            while not self._closing.is_set():
                # Heartbeat messages are diagnostics, not successful setup.
                if not self.ready and time.monotonic() >= setup_deadline:
                    self.error = f"Setup timed out after {SETUP_SECONDS}s on {self.port}. Reconnect."
                    break
                # A stalled config transfer may leave firmware outside packet mode.
                # Never report a healthy live session until completion is confirmed.
                if self.downloading_nodes and (time.monotonic() - self._last_node >= 30
                                              or time.monotonic() - self._download_start >= SETUP_SECONDS):
                    self.error = (f"Node download timed out after {self._download_count} records "
                                  f"on {self.port}. Reconnect with Fast connection.")
                    break
                # Only this thread writes to the worker. Qt never waits on IPC.
                try:
                    command = self._outgoing.get_nowait()
                except queue.Empty:
                    pass
                else:
                    reader.send(command)
                    del command
                if reader.poll(0.1):
                    self._handle(*reader.recv())
                elif not process.is_alive():
                    raise EOFError()
        except (Exception, SystemExit) as exc:
            self.error = f"Receiver failed ({type(exc).__name__}). Check access and reconnect."
        finally:
            self.ready = False
            self._closing.set()
            self.downloading_nodes = False
            self._finish_send("receiver disconnected")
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
