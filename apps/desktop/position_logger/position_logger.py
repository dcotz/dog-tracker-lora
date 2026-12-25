"""Measure position packet arrivals through a USB or Bluetooth LE Meshtastic node."""

import argparse
import csv
import math
import queue
import re
import signal
import statistics
import sys
import time
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# Direct CLI launches and spawned receiver processes need the same package root.
if not __package__:
    app_dir = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(app_dir), str(app_dir.parents[1] / "libraries")]

from radio.manager import RadioManager
from radio.worker import coordinate
from shared.packet_format import application, sender_info

DATA_DIR = Path(__file__).resolve().parent / "data"
NA = "NA"
LONG_GAP = 45.0
STATUS_INTERVAL = 10.0
FIELDS = ("received_utc", "gap_s", "sender", "packet_id", "latitude_deg",
          "longitude_deg", "altitude_m", "sats_in_view", "precision_bits",
          "rx_rssi_dbm", "rx_snr_db", "receiver_rx_utc")


def receiver_timestamp(packet):
    """Format the radio's Unix reception time, if supplied, independent of GPS time."""
    seconds = packet.get("rxTime")
    if type(seconds) is not int or seconds <= 0:
        return NA
    try:
        return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return NA


class CaptureStop:
    """Keep the first Stop instant even when a CSV write delays the capture loop."""

    cutoff = math.inf

    def is_set(self):
        return self.cutoff < math.inf

    def set(self):
        self.cutoff = min(self.cutoff, time.monotonic())


@dataclass
class TrackerLog:
    """One sender's CSV and timing state. Packet IDs are scoped to this sender."""

    stream: object
    seen: set = field(default_factory=set)
    gaps: list = field(default_factory=list)
    previous: float | None = None
    duplicates: int = 0
    unidentified: int = 0
    writer: object = field(init=False)

    def __post_init__(self):
        self.writer = csv.writer(self.stream)
        self.writer.writerow(FIELDS)
        self.stream.flush()

    def summarize(self, node, start, end, report):
        report(f"{node} Unique={len(self.seen)}  elapsed_s={end - start:.1f}  "
               f"duplicates={self.duplicates}  missing_id={self.unidentified}")
        if self.gaps:
            report(f"Gap seconds: median={statistics.median(self.gaps):.2f}  "
                   f"min={min(self.gaps):.2f}  max={max(self.gaps):.2f}  "
                   f"over_45s={sum(g > LONG_GAP for g in self.gaps)}")
        else:
            report("Gap statistics need at least two unique arrivals.")
        report(f"Seconds since last arrival (or start): {end - (self.previous or start):.1f}")


def capture(args, logs, radio, events, report, stop, on_ready, on_counts=None, on_position=None,
            on_receiver=None, refresh_receiver=None, *, periodic_status=True, on_raw_position=None):
    # Aggregate counters span senders. Only the matching TrackerLog advances
    # its gap clock and packet-ID history for an accepted position.
    saved = 0
    if not radio.ready:
        raise ConnectionError("Receiver disconnected before capture started")
    start = time.monotonic()
    deadline = math.inf if args.minutes is None else start + args.minutes * 60
    next_status = start + STATUS_INTERVAL if periodic_status else math.inf
    received = 0
    last_rx = None
    node_packets = 0
    on_ready(start)
    for node, path in args.outputs.items():
        report(f"Listening for {node} on {args.port}. CSV: {path}")
    try:
        while True:
            now = time.monotonic()
            if stop.is_set():
                deadline = min(deadline, getattr(stop, "cutoff", now))
            if not radio.ready:
                deadline = min(deadline, now)
            if (on_receiver and refresh_receiver is not None
                    and refresh_receiver.is_set() and now < deadline):
                refresh_receiver.clear()
                point = radio.position
                if point is not None:
                    on_receiver(*point)
            if now >= next_status and now < deadline:
                age = "none yet" if last_rx is None else f"{now - last_rx:.1f}s ago"
                report(f"[STATUS +{now - start:.0f}s] API connected | packets={received} | "
                      f"last RX={age} | unique positions={saved}")
                next_status = now + STATUS_INTERVAL

            # An empty local FIFO alone says nothing about packets still in IPC.
            # Read progress BEFORE checking the FIFO so a delivery racing the
            # previous get cannot be skipped. No later event can predate it.
            if not radio.ready and events.empty():
                raise ConnectionError("Receiver connection lost")
            if radio.progress >= deadline and events.empty():
                break
            try:
                arrival, utc, packet = events.get(timeout=0.25)
            except queue.Empty:
                continue
            if stop.is_set():
                deadline = min(deadline, getattr(stop, "cutoff", time.monotonic()))
            if arrival < start or arrival >= deadline:
                if arrival >= deadline:
                    break
                continue
            if packet is None:
                raise ConnectionError("Receiver connection lost")
            received += 1
            last_rx = arrival
            stamp = utc.isoformat(timespec="milliseconds")
            source, _ = sender_info(packet, {})
            source = source or NA
            # Count all selected-node traffic before the CSV filter and deduplication.
            log = logs.get(source)
            if log is not None:
                node_packets += 1
                if on_counts:
                    on_counts(node_packets, saved)
            decoded = packet.get("decoded") or {}
            port = application(packet)
            if on_raw_position and port == "POSITION_APP":
                on_raw_position(packet, utc)
            packet_id = packet.get("id")
            # Show metadata only. Other nodes' payloads can contain private messages.
            label = f"{stamp} [RX] from={source} type={port} id={packet_id or NA}"
            if log is None or port != "POSITION_APP" or packet.get("viaMqtt"):
                reason = "MQTT" if packet.get("viaMqtt") else "outside filter"
                report(f"{label} ignored ({reason})")
                continue
            if not packet_id:
                # A packet without a usable mesh ID cannot establish a unique arrival.
                log.unidentified += 1
                report(f"{label} ignored (missing ID)")
                continue
            if packet_id in log.seen:
                log.duplicates += 1
                report(f"{label} ignored (duplicate)")
                continue
            pos = decoded.get("position") or {}
            gap = None if log.previous is None else arrival - log.previous
            gap_text = NA if gap is None else f"{gap:.3f}"
            latitude = coordinate(pos, "latitude")
            longitude = coordinate(pos, "longitude")
            row = (stamp, gap_text, source, packet_id, latitude,
                   longitude, pos.get("altitude"), pos.get("satsInView"),
                   pos.get("precisionBits"), packet.get("rxRssi"), packet.get("rxSnr"),
                   receiver_timestamp(packet))
            log.writer.writerow(NA if value is None else value for value in row)
            log.stream.flush()
            log.seen.add(packet_id)
            saved += 1
            if on_position:
                on_position(source, len(log.seen), latitude, longitude)
            if on_counts:
                on_counts(node_packets, saved)
            log.previous = arrival
            if gap is not None:
                log.gaps.append(gap)
            report(f"{label} saved #{len(log.seen)} gap_s={gap_text}")
    finally:
        end = min(time.monotonic(), deadline)
        for node, log in logs.items():
            log.summarize(node, start, end, report)


def release_session(session):
    """CLI owns its connection and waits for bounded cleanup before exiting."""
    session.disconnect()
    session.join()


def run_logger(args, stop, report, on_ready, on_counts=None, on_position=None,
               on_receiver=None, refresh_receiver=None, radio=None, *, periodic_status=True, on_raw_position=None):
    """Run one capture until timeout or stop. Notify readiness after the CSV header.

    args.port is a serial path unless args.bluetooth selects a BLE address.
    args.nodes maps selected IDs to optional short names. Before on_ready,
    args.outputs maps each ID to its open CSV path. Counts are combined.
    on_raw_position receives (packet, UTC arrival) for every received position
    before MQTT, packet ID and duplicate checks. Treat the packet as read-only.
    Disable periodic_status to omit timed reports while keeping event callbacks.
    Set args.minutes to None for manual stop. on_ready receives the monotonic
    start time after connection. The optional on_counts callback
    receives selected-node packet and saved-position totals whenever either changes.
    on_position receives sender ID, per-file row number, latitude and longitude
    after flushing the row. Either coordinate may be missing.
    Set refresh_receiver to request a single receiver lookup. If available,
    on_receiver receives the reported latitude and longitude.
    A supplied radio stays open for the caller. Each capture owns its CSV,
    subscriptions, counters and duplicate history.
    All recording callbacks run on the calling thread.
    """
    # Keep the original single-node namespace usable for direct callers.
    nodes = getattr(args, "nodes", None) or {args.node: getattr(args, "short_name", None)}
    nodes = {node.lower(): name for node, name in nodes.items()}
    if len(nodes) > 1 and args.output is not None:
        raise ValueError("Multiple trackers require automatic CSV filenames")
    if args.output is not None:
        args.output = args.output.expanduser().resolve()
        # Only the ignored capture directory may hold recordings in this checkout.
        if args.output.is_relative_to(DATA_DIR.parents[3]) and not args.output.is_relative_to(DATA_DIR):
            raise ValueError(f"Choose a path inside {DATA_DIR} or outside the repository")

        if args.output.exists() and not getattr(args, "overwrite", False):
            raise FileExistsError(f"{args.output} exists. Choose another file or use --overwrite.")

    bluetooth = getattr(args, "bluetooth", False)
    transport = radio.transport if radio is not None else ("BLE" if bluetooth else "USB")
    with ExitStack() as resources:
        if radio is None:
            radio = RadioManager().connect(args.port, bluetooth)
            resources.callback(release_session, radio)
            while radio.is_alive() and not radio.ready and not stop.is_set():
                while radio.diagnostics:
                    report(radio.diagnostics.popleft())
                time.sleep(0.1)
        if stop.is_set():
            return
        if not radio.ready:
            raise ConnectionError(radio.error or f"Handshake failed on {args.port}")
        # Register before opening files. LIFO cleanup closes every stream before
        # releasing the session. capture rejects events older than its start.
        subscription = radio.subscribe()
        resources.callback(radio.unsubscribe, subscription)
        directory = radio.directory()
        report(f"[{transport}] Meshtastic connected on {args.port}")
        # Name the recording after the receiver handshake, independent of the launch directory.
        automatic = args.output is None
        if automatic or args.output.parent == DATA_DIR:
            DATA_DIR.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
        args.outputs = {}
        logs = {}
        for node, short_name in nodes.items():
            path = args.output
            if automatic:
                name = short_name or directory.get(node)
                # Keep radio-supplied names within one portable filename component.
                safe_name = re.sub(r"[^\w.-]+", "_", name or "").strip("._-")
                prefix = f"{safe_name}_" if safe_name else ""
                path = DATA_DIR / f"{stamp}_{prefix}{node}_rawData.csv"
            mode = "w" if not automatic and getattr(args, "overwrite", False) else "x"
            stream = resources.enter_context(path.open(mode, newline="", encoding="utf-8"))
            logs[node] = TrackerLog(stream)
            args.outputs[node] = path
        args.output = next(iter(args.outputs.values()))
        capture(args, logs, radio, subscription.events, report, stop, on_ready, on_counts, on_position,
                on_receiver, refresh_receiver, periodic_status=periodic_status,
                on_raw_position=on_raw_position)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    receiver = parser.add_mutually_exclusive_group(required=True)
    receiver.add_argument("--port", help="Receiver USB serial device path")
    receiver.add_argument("--ble", help="Receiver Bluetooth LE address or macOS UUID")
    parser.add_argument("--node", required=True, action="append", help="Tracker ID, repeat for each tracker")
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument("--minutes", type=float, default=20, help="capture duration (default 20)")
    duration.add_argument("--until-stopped", dest="minutes", action="store_const", const=None,
                          help="record until Ctrl-C")
    parser.add_argument("--output", type=Path, help="Choose a new single-tracker CSV path")
    parser.add_argument("--overwrite", action="store_true", help="Allow replacing an existing --output file")
    args = parser.parse_args()
    if args.overwrite and not args.output:
        parser.error("--overwrite requires --output")
    args.bluetooth = args.ble is not None
    if args.bluetooth:
        args.port = args.ble.strip()
    if any(not re.fullmatch(r"![0-9a-fA-F]{8}", node) for node in args.node):
        parser.error("--node requires ! followed by eight hexadecimal digits")
    args.nodes = dict.fromkeys(node.lower() for node in args.node)
    if args.output and len(args.nodes) > 1:
        parser.error("--output is only available for one tracker")
    if args.minutes is not None and not 0 < args.minutes <= 525600:
        parser.error("--minutes must be positive and at most one year")
    stop = CaptureStop()
    # Ctrl-C requests the same ordered drain as the desktop Stop button.
    previous = signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        run_logger(args, stop, lambda line: print(line, flush=True), lambda start: None)
    except ImportError as exc:
        print(f"Install the meshtastic package in the active environment: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Capture interrupted.")
        return 130
    except Exception as exc:
        print(f"Logger stopped: {exc}", file=sys.stderr)
        return 1
    finally:
        signal.signal(signal.SIGINT, previous)
    return 130 if stop.is_set() else 0


if __name__ == "__main__":
    sys.exit(main())

