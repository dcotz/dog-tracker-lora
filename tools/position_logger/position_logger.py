"""Measure position packet arrivals through a USB-connected Meshtastic node."""

import argparse
import csv
import math
import queue
import re
import statistics
import sys
import time
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

NA = "NA"
LONG_GAP = 45.0
STATUS_INTERVAL = 10.0
FIELDS = ("received_utc", "gap_s", "sender", "packet_id", "latitude_deg",
          "longitude_deg", "altitude_m", "sats_in_view", "precision_bits",
          "rx_rssi_dbm", "rx_snr_db")


def coordinate(position, axis):
    if position.get(axis) is not None:
        return position[axis]
    scaled = position.get(axis + "I")
    return scaled / 10_000_000 if scaled is not None else None


def capture(args, stream, radio, pub):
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
        deadline = start + args.minutes * 60
        next_status = start + STATUS_INTERVAL
        received = 0
        last_rx = None
        print(f"Listening for {args.node} on {args.port}. CSV: {args.output}", flush=True)
        try:
            while True:
                now = time.monotonic()
                if now >= next_status and now < deadline:
                    if not radio.isConnected.is_set():
                        raise ConnectionError("Serial connection lost")
                    age = "none yet" if last_rx is None else f"{now - last_rx:.1f}s ago"
                    print(f"[STATUS +{now - start:.0f}s] API connected | packets={received} | "
                          f"last RX={age} | unique positions={len(seen)}", flush=True)
                    next_status = now + STATUS_INTERVAL

                # Wake for status even when the mesh is quiet. Drain queued arrivals
                # by their callback timestamps at the end of the capture window.
                timeout = max(0, min(next_status, deadline) - now)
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
                    raise ConnectionError("LilyGo serial connection lost")
                received += 1
                last_rx = arrival
                stamp = utc.isoformat(timespec="milliseconds")
                sender = packet.get("from")
                source = f"!{sender:08x}" if isinstance(sender, int) else NA
                decoded = packet.get("decoded") or {}
                port = decoded.get("portnum", "unknown")
                packet_id = packet.get("id")
                # Show metadata only. Other nodes' payloads can contain private messages.
                label = f"{stamp} [RX] from={source} type={port} id={packet_id or NA}"
                if sender != args.sender or port != "POSITION_APP" or packet.get("viaMqtt"):
                    reason = "MQTT" if packet.get("viaMqtt") else "outside filter"
                    print(f"{label} ignored ({reason})", flush=True)
                    continue
                if not packet_id:
                    # A packet without a usable mesh ID cannot establish a unique arrival.
                    unidentified += 1
                    print(f"{label} ignored (missing ID)", flush=True)
                    continue
                if packet_id in seen:
                    duplicates += 1
                    print(f"{label} ignored (duplicate)", flush=True)
                    continue
                pos = decoded.get("position") or {}
                gap = None if previous is None else arrival - previous
                gap_text = NA if gap is None else f"{gap:.3f}"
                row = (stamp, gap_text, args.node, packet_id, coordinate(pos, "latitude"),
                       coordinate(pos, "longitude"), pos.get("altitude"), pos.get("satsInView"),
                       pos.get("precisionBits"), packet.get("rxRssi"), packet.get("rxSnr"))
                writer.writerow(NA if value is None else value for value in row)
                stream.flush()
                seen.add(packet_id)
                previous = arrival
                if gap is not None:
                    gaps.append(gap)
                print(f"{label} saved #{len(seen)} gap_s={gap_text}", flush=True)
        finally:
            elapsed = min(time.monotonic(), deadline) - start
            print(f"Unique={len(seen)}  elapsed_s={elapsed:.1f}  "
                  f"duplicates={duplicates}  missing_id={unidentified}")
            if gaps:
                print(f"Gap seconds: median={statistics.median(gaps):.2f}  "
                      f"min={min(gaps):.2f}  max={max(gaps):.2f}  "
                      f"over_45s={sum(g > LONG_GAP for g in gaps)}")
            else:
                print("Gap statistics need at least two unique arrivals.")
            silence = min(time.monotonic(), deadline) - (previous if previous is not None else start)
            print(f"Seconds since last arrival (or start): {silence:.1f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="LilyGo USB serial device path")
    parser.add_argument("--node", required=True, help="Heltec node ID, e.g. '!1234abcd'")
    parser.add_argument("--minutes", type=float, default=20, help="capture duration (default 20)")
    parser.add_argument("--output", type=Path, help="CSV outside the checkout (overwrites existing file after connection)")
    args = parser.parse_args()
    if not re.fullmatch(r"![0-9a-fA-F]{8}", args.node):
        parser.error("--node requires ! followed by eight hexadecimal digits")
    if not math.isfinite(args.minutes) or not 0 < args.minutes <= 525600:
        parser.error("--minutes must be positive and at most one year")
    args.sender = int(args.node[1:], 16)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    args.output = (args.output or Path.home() / f"heltec-position-{stamp}.csv").expanduser().resolve()
    if args.output.is_relative_to(Path(__file__).resolve().parents[2]):
        parser.error("choose an output path outside the repository for location privacy")
    try:
        from meshtastic.serial_interface import SerialInterface
        from pubsub import pub
    except ImportError as exc:
        print(f"Install the meshtastic package in the active environment: {exc}", file=sys.stderr)
        return 1
    try:
        with ExitStack() as resources:
            print(f"[USB] Connecting to {args.port}...", flush=True)
            radio = SerialInterface(devPath=args.port)
            resources.callback(radio.close)
            if not radio.isConnected.is_set():
                raise ConnectionError(f"Meshtastic handshake failed on {args.port}")
            print(f"[USB] Meshtastic connected on {args.port}", flush=True)
            stream = resources.enter_context(args.output.open("w", newline="", encoding="utf-8"))
            capture(args, stream, radio, pub)
    except KeyboardInterrupt:
        print("Capture interrupted.")
        return 130
    except Exception as exc:
        print(f"Logger stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
