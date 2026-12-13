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

    def on_position(packet, interface):
        if (interface is radio and packet.get("from") == args.sender
                and packet.get("decoded", {}).get("portnum") == "POSITION_APP"
                and not packet.get("viaMqtt")):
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
                                (on_position, "meshtastic.receive.position")):
            pub.subscribe(callback, topic)
            subscriptions.callback(pub.unsubscribe, callback, topic)
        if not radio.isConnected.is_set():
            raise ConnectionError("LilyGo disconnected before capture started")
        start = time.monotonic()
        deadline = start + args.minutes * 60
        print(f"Listening for {args.node} on {args.port}. CSV: {args.output}", flush=True)
        try:
            while True:
                try:
                    arrival, utc, packet = events.get(timeout=max(0, deadline - time.monotonic()))
                except queue.Empty:
                    break
                if arrival < start or arrival >= deadline:
                    if arrival >= deadline:
                        break
                    continue
                if packet is None:
                    raise ConnectionError("LilyGo serial connection lost")
                packet_id = packet.get("id")
                if not packet_id:
                    # A packet without a usable mesh ID cannot establish a unique arrival.
                    unidentified += 1
                    continue
                if packet_id in seen:
                    duplicates += 1
                    continue
                pos = packet["decoded"].get("position") or {}
                gap = None if previous is None else arrival - previous
                gap_text = NA if gap is None else f"{gap:.3f}"
                stamp = utc.isoformat(timespec="milliseconds")
                row = (stamp, gap_text, args.node, packet_id, coordinate(pos, "latitude"),
                       coordinate(pos, "longitude"), pos.get("altitude"), pos.get("satsInView"),
                       pos.get("precisionBits"), packet.get("rxRssi"), packet.get("rxSnr"))
                writer.writerow(NA if value is None else value for value in row)
                stream.flush()
                seen.add(packet_id)
                previous = arrival
                if gap is not None:
                    gaps.append(gap)
                print(f"{stamp}  id={packet_id}  gap_s={gap_text}", flush=True)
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
    parser.add_argument("--output", type=Path, help="new local CSV file outside the checkout")
    args = parser.parse_args()
    if not re.fullmatch(r"![0-9a-fA-F]{8}", args.node):
        parser.error("--node requires ! followed by eight hexadecimal digits")
    if not math.isfinite(args.minutes) or not 0 < args.minutes <= 525600:
        parser.error("--minutes must be positive and at most one year")
    args.sender = int(args.node[1:], 16)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    args.output = (args.output or Path.home() / f"heltec-position-{stamp}.csv").expanduser().resolve()
    if args.output.is_relative_to(Path(__file__).resolve().parents[1]):
        parser.error("choose an output path outside the repository for location privacy")
    try:
        from meshtastic.serial_interface import SerialInterface
        from pubsub import pub
    except ImportError as exc:
        print(f"Install the meshtastic package in the active environment: {exc}", file=sys.stderr)
        return 1
    try:
        with ExitStack() as resources:
            radio = SerialInterface(devPath=args.port)
            resources.callback(radio.close)
            stream = resources.enter_context(args.output.open("x", newline="", encoding="utf-8"))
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
