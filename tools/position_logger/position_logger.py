"""Measure position packet arrivals through a USB or Bluetooth LE Meshtastic node."""

import argparse
import csv
import logging
import math
import queue
import re
import statistics
import sys
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Lock, Thread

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


def coordinate(position, axis):
    if position.get(axis) is not None:
        return position[axis]
    scaled = position.get(axis + "I")
    return scaled / 10_000_000 if scaled is not None else None


def receiver_position(radio):
    """Read the connected node's last reported coordinates without transmitting."""
    info = radio.getMyNodeInfo() or {}
    position = info.get("position") or {}
    try:
        lat = float(coordinate(position, "latitude"))
        lon = float(coordinate(position, "longitude"))
    except (TypeError, ValueError, OverflowError):
        return None
    # Radios without a fix can report a zero pair. Either axis alone may be zero.
    if (lat, lon) == (0, 0) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def receiver_connected(radio):
    """Check SDK state and, when exposed, the underlying Bluetooth link.

    The SDK may only clear its flag after a blocking disconnect finishes.
    Serial and SDK versions without a Bleak client use the SDK flag alone.
    """
    if not radio.isConnected.is_set():
        return False
    client = getattr(getattr(radio, "client", None), "bleak_client", None)
    return getattr(client, "is_connected", True)


def capture(args, stream, radio, pub, report, stop, on_ready, on_counts=None, on_position=None,
            on_receiver=None, refresh_receiver=None):
    events = queue.Queue()
    seen = set()
    gaps = []
    duplicates = unidentified = 0
    previous = None

    def on_receive(packet, interface):
        if interface is radio:
            # Timestamp on delivery, before CSV or terminal I/O can delay processing.
            events.put((time.monotonic(), datetime.now(timezone.utc), packet))

    def on_loss(interface):
        if interface is radio:
            events.put((time.monotonic(), None, None))

    writer = csv.writer(stream)
    writer.writerow(FIELDS)
    stream.flush()
    with ExitStack() as subscriptions:
        for callback, topic in ((on_loss, "meshtastic.connection.lost"),
                                (on_receive, "meshtastic.receive")):
            pub.subscribe(callback, topic)
            subscriptions.callback(pub.unsubscribe, callback, topic)
        if not radio.isConnected.is_set():
            raise ConnectionError("LilyGo disconnected before capture started")
        start = time.monotonic()
        # An open-ended run still wakes for periodic status and Stop requests.
        deadline = math.inf if args.minutes is None else start + args.minutes * 60
        next_status = start + STATUS_INTERVAL
        received = 0
        last_rx = None
        node_packets = 0
        on_ready(start)
        report(f"Listening for {args.node} on {args.port}. CSV: {args.output}")
        try:
            while not stop.is_set():
                now = time.monotonic()
                if not receiver_connected(radio):
                    raise ConnectionError("Receiver connection lost")
                if (on_receiver and refresh_receiver is not None
                        and refresh_receiver.is_set() and now < deadline):
                    refresh_receiver.clear()
                    point = receiver_position(radio)
                    if point is not None:
                        on_receiver(*point)
                if now >= next_status and now < deadline:
                    age = "none yet" if last_rx is None else f"{now - last_rx:.1f}s ago"
                    report(f"[STATUS +{now - start:.0f}s] API connected | packets={received} | "
                          f"last RX={age} | unique positions={len(seen)}")
                    next_status = now + STATUS_INTERVAL

                # Wake for status even when the mesh is quiet. Drain queued arrivals
                # by their callback timestamps at the end of the capture window.
                timeout = max(0, min(next_status, deadline) - now)
                # Bound Stop latency even if the radio is silent.
                timeout = min(timeout, 0.25)
                try:
                    arrival, utc, packet = events.get(timeout=timeout)
                except queue.Empty:
                    if time.monotonic() >= deadline:
                        break
                    continue
                if arrival < start or arrival >= deadline:
                    if arrival >= deadline:
                        break
                    continue
                if packet is None:
                    raise ConnectionError("Receiver connection lost")
                received += 1
                last_rx = arrival
                stamp = utc.isoformat(timespec="milliseconds")
                sender = packet.get("from")
                # Count all selected-node traffic before the CSV filter and deduplication.
                if sender == args.sender:
                    node_packets += 1
                    if on_counts:
                        on_counts(node_packets, len(seen))
                source = f"!{sender:08x}" if isinstance(sender, int) else NA
                decoded = packet.get("decoded") or {}
                port = decoded.get("portnum", "unknown")
                packet_id = packet.get("id")
                # Show metadata only. Other nodes' payloads can contain private messages.
                label = f"{stamp} [RX] from={source} type={port} id={packet_id or NA}"
                if sender != args.sender or port != "POSITION_APP" or packet.get("viaMqtt"):
                    reason = "MQTT" if packet.get("viaMqtt") else "outside filter"
                    report(f"{label} ignored ({reason})")
                    continue
                if not packet_id:
                    # A packet without a usable mesh ID cannot establish a unique arrival.
                    unidentified += 1
                    report(f"{label} ignored (missing ID)")
                    continue
                if packet_id in seen:
                    duplicates += 1
                    report(f"{label} ignored (duplicate)")
                    continue
                pos = decoded.get("position") or {}
                gap = None if previous is None else arrival - previous
                gap_text = NA if gap is None else f"{gap:.3f}"
                latitude = coordinate(pos, "latitude")
                longitude = coordinate(pos, "longitude")
                row = (stamp, gap_text, args.node, packet_id, latitude,
                       longitude, pos.get("altitude"), pos.get("satsInView"),
                       pos.get("precisionBits"), packet.get("rxRssi"), packet.get("rxSnr"),
                       receiver_timestamp(packet))
                writer.writerow(NA if value is None else value for value in row)
                stream.flush()
                seen.add(packet_id)
                if on_position:
                    on_position(len(seen), latitude, longitude)
                if on_counts:
                    on_counts(node_packets, len(seen))
                previous = arrival
                if gap is not None:
                    gaps.append(gap)
                report(f"{label} saved #{len(seen)} gap_s={gap_text}")
        finally:
            elapsed = min(time.monotonic(), deadline) - start
            report(f"Unique={len(seen)}  elapsed_s={elapsed:.1f}  "
                  f"duplicates={duplicates}  missing_id={unidentified}")
            if gaps:
                report(f"Gap seconds: median={statistics.median(gaps):.2f}  "
                      f"min={min(gaps):.2f}  max={max(gaps):.2f}  "
                      f"over_45s={sum(g > LONG_GAP for g in gaps)}")
            else:
                report("Gap statistics need at least two unique arrivals.")
            silence = min(time.monotonic(), deadline) - (previous if previous is not None else start)
            report(f"Seconds since last arrival (or start): {silence:.1f}")


# Translate only known milestones. Raw Meshtastic debug records can contain
# private configuration, coordinates and entire packets. Wording varies by SDK.
CONNECTION_STEPS = {
    "Scanning for BLE devices": "Scanning for the selected receiver",
    "BLE connected": "Bluetooth link established",
    "Mesh configure starting": "Starting Meshtastic configuration download",
    "No reply to want_config": "No configuration reply yet, retrying",
    "Received myinfo:": "Receiver identity received",
    "Received device metadata:": "Device metadata received",
    "Config complete ID ": "Configuration transfer complete",
}


def open_receiver(port, *, bluetooth, report):
    """Report timed setup milestones and return an open receiver for the caller to close."""
    started = time.monotonic()
    transport = "BLE" if bluetooth else "USB"
    done = Event()
    last_step = "Opening receiver"

    def write(message):
        report(f"[{transport} +{time.monotonic() - started:.1f}s] {message}")

    def waiting():
        while not done.wait(10):
            write(f"Still waiting for setup. Last step: {last_step}")

    def observe(logger, resources):
        original_level = logger.getEffectiveLevel()

        def milestone(record):
            nonlocal last_step
            for prefix, message in CONNECTION_STEPS.items():
                if str(record.msg).startswith(prefix):
                    last_step = message
                    write(message)
                    break
            # Keep newly enabled SDK debug traffic out of other log handlers.
            return record.levelno >= original_level

        logger.addFilter(milestone)
        resources.callback(logger.removeFilter, milestone)
        resources.callback(logger.setLevel, logger.level)
        logger.setLevel(logging.DEBUG)

    write(f"Opening receiver {port}")
    with ExitStack() as resources:
        for module in ("meshtastic.mesh_interface", "meshtastic.ble_interface"):
            observe(logging.getLogger(module), resources)
        # Both SDK constructors block while the radio sends its configuration.
        heartbeat = Thread(target=waiting, daemon=True)
        heartbeat.start()
        try:
            radio = _connect(port, bluetooth=bluetooth)
        except (Exception, SystemExit) as exc:
            write(f"Setup failed after '{last_step}' ({type(exc).__name__})")
            raise
        finally:
            done.set()
            heartbeat.join()
    write("Handshake complete" if radio.isConnected.is_set() else "Handshake incomplete")
    return radio


def _connect(port, *, bluetooth):
    """Open one explicit serial path or BLE address. The caller must close it."""
    if not port:
        # BLEInterface can otherwise connect to an arbitrary nearby receiver.
        raise ValueError("Select a receiver first")
    if bluetooth:
        from meshtastic.ble_interface import BLEInterface

        return BLEInterface(address=port)

    from meshtastic.serial_interface import SerialInterface

    return SerialInterface(devPath=port)


def run_logger(args, stop, report, on_ready, on_counts=None, on_position=None,
               on_receiver=None, refresh_receiver=None, radio=None):
    """Run one capture until timeout or stop. Notify readiness after the CSV header.

    args.port is a serial path unless args.bluetooth selects a BLE address.
    Set args.minutes to None for manual stop. on_ready receives the monotonic
    start time after connection. The optional on_counts callback
    receives selected-node packet and saved-position totals whenever either changes.
    on_position receives the one-based saved row number, latitude and longitude
    after flushing the row. Either coordinate may be missing.
    Set refresh_receiver to request a single receiver lookup. If available,
    on_receiver receives the reported latitude and longitude.
    A supplied radio stays open for the caller. Each capture owns its CSV,
    subscriptions, counters and duplicate history.
    Diagnostic messages may also arrive on SDK and heartbeat threads.
    """
    args.sender = int(args.node[1:], 16)
    if args.output is not None:
        args.output = args.output.expanduser().resolve()
        # Only the ignored capture directory may hold recordings in this checkout.
        if args.output.is_relative_to(DATA_DIR.parents[2]) and not args.output.is_relative_to(DATA_DIR):
            raise ValueError(f"Choose a path inside {DATA_DIR} or outside the repository")
    from pubsub import pub

    bluetooth = getattr(args, "bluetooth", False)
    transport = "BLE" if bluetooth else "USB"
    with ExitStack() as resources:
        if radio is None:
            radio = open_receiver(args.port, bluetooth=bluetooth, report=report)
            resources.callback(radio.close)
        # A stop during the handshake must not truncate an existing recording.
        if stop.is_set():
            return
        if not radio.isConnected.is_set():
            raise ConnectionError(f"Meshtastic handshake failed on {args.port}")
        report(f"[{transport}] Meshtastic connected on {args.port}")
        # Name the recording after the receiver handshake, independent of the launch directory.
        automatic = args.output is None
        if automatic or args.output.parent == DATA_DIR:
            DATA_DIR.mkdir(exist_ok=True)
        if automatic:
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
            # Manual IDs and CLI recordings can use the receiver's node database.
            info = (radio.nodesByNum or {}).get(args.sender) or {}
            short_name = getattr(args, "short_name", None) or (info.get("user") or {}).get("shortName")
            # A radio-supplied name must remain a single portable filename component.
            safe_name = re.sub(r"[^\w.-]+", "_", short_name or "").strip("._-")
            prefix = f"{safe_name}_" if safe_name else ""
            args.output = DATA_DIR / f"{stamp}_{prefix}{args.node}_rawData.csv"
        mode = "x" if automatic else "w"
        stream = resources.enter_context(args.output.open(mode, newline="", encoding="utf-8"))
        capture(args, stream, radio, pub, report, stop, on_ready, on_counts, on_position,
                on_receiver, refresh_receiver)


def read_nodes(port, bluetooth, report, progress, cleanup):
    """Return the receiver and sorted remote nodes. The caller's ExitStack owns cleanup."""
    nodes = []
    from pubsub import pub

    seen = set()

    def node_updated(node, interface):
        number = node.get("num")
        receiver = getattr(interface.myInfo, "my_node_num", None)
        if number is not None and number != receiver and number not in seen:
            seen.add(number)
            progress(len(seen))

    # Opening the interface blocks until configuration (including nodes)
    # arrives. Only one receiver can be open in this app during lookup.
    pub.subscribe(node_updated, "meshtastic.node.updated")
    try:
        radio = open_receiver(
            port, bluetooth=bluetooth, report=report,
        )
    finally:
        pub.unsubscribe(node_updated, "meshtastic.node.updated")
    cleanup.callback(radio.close)
    if not radio.isConnected.is_set():
        raise ConnectionError(f"Meshtastic handshake failed on {port}")
    receiver = radio.myInfo.my_node_num
    # The radio reader may update the database while we build the list.
    for number, info in (radio.nodesByNum or {}).copy().items():
        if number == receiver:
            continue
        user = info.get("user") or {}
        name = (user.get("shortName") or "").strip()
        nodes.append((name, f"!{number:08x}"))
    nodes.sort(key=lambda item: (item[0].casefold(), item[1]))
    return radio, nodes


def bluetooth_session(pipe, port, stop, refresh):
    """Keep one BLE link across desktop captures until disconnect or link loss.

    The parent bounds SDK teardown only after 'done', when no CSV is open.
    """
    lock = Lock()

    def send(event, *values):
        # SDK callbacks and the setup heartbeat may write concurrently.
        with lock:
            pipe.send((event, values))

    def report(line):
        send("message", line)

    with pipe, ExitStack() as cleanup:
        try:
            radio, nodes = read_nodes(port, True, report, lambda n: send("progress", n), cleanup)
            # Meshtastic keeps reading while idle. Give a burst queued during
            # configuration time to pass before enabling the first recording.
            report("[BLE] Letting queued traffic drain for 2 seconds…")
            time.sleep(2)
            if not receiver_connected(radio):
                raise ConnectionError("Bluetooth disconnected during setup")
            send("nodes", nodes)
            while receiver_connected(radio):
                if not pipe.poll(0.25):
                    continue
                args = pipe.recv()
                if args is None:
                    break
                # Only capture subscribes to packets. Nothing delivered between
                # recordings is retained for the next file.
                try:
                    run_logger(
                        args, stop, report, lambda start: send("ready", start, args.output),
                        on_counts=lambda *values: send("counts", *values),
                        on_position=lambda *values: send("position", *values),
                        on_receiver=lambda *values: send("receiver", *values),
                        refresh_receiver=refresh, radio=radio,
                    )
                except OSError as exc:
                    if isinstance(exc, ConnectionError) or not radio.isConnected.is_set():
                        raise
                    send("recorded", str(exc))
                else:
                    send("recorded", None)
            else:
                raise ConnectionError("Bluetooth receiver connection lost")
        except (Exception, SystemExit) as exc:
            send("done", str(exc) or type(exc).__name__)
        else:
            send("done", None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    receiver = parser.add_mutually_exclusive_group(required=True)
    receiver.add_argument("--port", help="Receiver USB serial device path")
    receiver.add_argument("--ble", help="Receiver Bluetooth LE address or macOS UUID")
    parser.add_argument("--node", required=True, help="Heltec node ID, e.g. '!1234abcd'")
    duration = parser.add_mutually_exclusive_group()
    duration.add_argument("--minutes", type=float, default=20, help="capture duration (default 20)")
    duration.add_argument("--until-stopped", dest="minutes", action="store_const", const=None,
                          help="record until Ctrl-C")
    parser.add_argument("--output", type=Path, help="Override the automatic data/ filename and overwrite the selected CSV")
    args = parser.parse_args()
    args.bluetooth = args.ble is not None
    if args.bluetooth:
        args.port = args.ble.strip()
    if not re.fullmatch(r"![0-9a-fA-F]{8}", args.node):
        parser.error("--node requires ! followed by eight hexadecimal digits")
    if args.minutes is not None and not 0 < args.minutes <= 525600:
        parser.error("--minutes must be positive and at most one year")
    try:
        run_logger(args, Event(), lambda line: print(line, flush=True), lambda start: None)
    except ImportError as exc:
        print(f"Install the meshtastic package in the active environment: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Capture interrupted.")
        return 130
    except Exception as exc:
        print(f"Logger stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
