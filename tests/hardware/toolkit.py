"""H08 exclusive Wi-Fi recording, attended or explicitly armed via suite."""
import active
import argparse
from hil_progress import emit
import csv
from datetime import datetime, timezone
import json
import multiprocessing
import os
from pathlib import Path
import signal
import sys
import tempfile
import time

import lifecycle as life
from lifecycle import bench, h, verify, observe

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "apps/desktop"), str(ROOT / "libraries")]
from position_logger import position_logger as logger

STAGES = ("dashboard", "release", "recording", "finalisation", "restoration")


def validate(path, node, expected, start, end):
    """Compare the reopened file with eligible live packets and recorder callbacks."""
    verify(0 < path.stat().st_size <= 8_000_000, "empty or oversized recording")
    verify(path.read_bytes().endswith(b"\r\n"), "unfinished record")
    with path.open(newline="", encoding="utf8") as stream:
        reader = csv.reader(stream, strict=True)
        verify(next(reader, []) == list(logger.FIELDS), "incorrect CSV header")
        rows = list(reader)
    verify(len(rows) == len(expected), "missing or extra rows")
    h.require(rows, "no eligible positions")
    previous = None
    for fields, (packet_id, sample) in zip(rows, expected.items()):
        verify(len(fields) == len(logger.FIELDS), "incomplete row")
        stamp, gap, sender, ident, lat, lon, *extra = fields
        verify(sender == node and ident == str(packet_id) and 0 < int(ident) <= 0xffffffff,
               "unexpected sender or packet")
        verify((stamp, lat, lon, *extra) == sample, "CSV and live packet disagree")
        received = datetime.fromisoformat(stamp)
        verify(received.utcoffset() == timezone.utc.utcoffset(None) and
               start - .001 <= received.timestamp() <= end, "receipt outside capture")
        verify(-90 <= float(lat) <= 90 and -180 <= float(lon) <= 180 and
               (float(lat), float(lon)) != (0, 0), "invalid coordinates")
        if previous is None:
            verify(gap == logger.NA, "unexpected initial gap")
        else:
            verify(0 <= float(gap) and abs(float(gap) - (received - previous).total_seconds()) < .05,
                   "incorrect arrival gap")
        previous = received
    return len(rows)


def eligible(expected, node, packet, utc):
    sender, _ = logger.sender_info(packet, {})
    ident = packet.get("id")
    if sender != node or packet.get("viaMqtt") or not ident or ident in expected:
        return
    pos = packet["decoded"].get("position") or {}
    values = (logger.coordinate(pos, "latitude"), logger.coordinate(pos, "longitude"),
              pos.get("altitude"), pos.get("satsInView"), pos.get("precisionBits"),
              packet.get("rxRssi"), packet.get("rxSnr"), logger.receiver_timestamp(packet))
    expected[ident] = (utc.isoformat(timespec="milliseconds"),
                       *(logger.NA if v is None else str(v) for v in values))


def socket_check(config, parent):
    endpoint = f'-iTCP@{config["sarn_host"]}:{config["sarn_port"]}'
    lines = bench.command("lsof", "-nP", endpoint, "-sTCP:ESTABLISHED", "-Fpfn").splitlines()
    pids = [line[1:] for line in lines if line.startswith("p")]
    verify(len(pids) == 1 and sum(line.startswith("f") for line in lines) == 1 and
           int(bench.command("ps", "-p", pids[0], "-o", "ppid=")) == parent,
           "missing or overlapping receiver connection")


def capture(b, path, radio):
    node = b.config["tiff_node"]
    expected = {}
    saved = []
    args = argparse.Namespace(node=node, output=path, minutes=b.seconds / 60, port=radio.port)
    start = time.time()
    logger.run_logger(args, logger.CaptureStop(), lambda *_: None, lambda *_: None,
                      radio=radio, on_position=lambda *row: saved.append(row),
                      on_raw_position=lambda *args: eligible(expected, node, *args))
    verify(radio.ready and len(saved) == len(expected), "incomplete recording")
    verify(not life.owners(str(path)), "CSV still open")
    try:
        return validate(path, node, expected, start, time.time())
    except (csv.Error, ValueError, OverflowError):
        raise life.Contradiction("invalid CSV") from None


def record(b, path):
    b.loss("H07", b.original)
    c = b.config
    radio = logger.RadioManager().connect_wifi(c["sarn_host"], c["sarn_port"], skip_nodes=True)
    try:
        deadline = time.monotonic() + 50
        while radio.is_alive() and not radio.ready and time.monotonic() < deadline:
            time.sleep(.2)
        h.require(radio.ready, "Wi-Fi setup incomplete")
        verify(radio.local_id == c["sarn_node"], "wrong Wi-Fi receiver")
        socket_check(c, os.getpid())
        count = capture(b, path, radio)
        socket_check(c, os.getpid())
        return h.PASS, f"{count} matching closed CSV rows"
    finally:
        radio.disconnect()
        radio.join(20)
        verify(not radio.is_alive(), "Wi-Fi shutdown incomplete")


def interrupt(*_):
    raise KeyboardInterrupt


def child(b, path, pipe):
    signal.signal(signal.SIGTERM, interrupt)
    # Keep SDK output private, including any errors inherited by its worker.
    with open(os.devnull, "w") as sink:
        for fd in (1, 2):
            os.dup2(sink.fileno(), fd)
    # Child process only. Keep the production path restriction, bind its CSV
    # directory to this run's private scratch instead of the desktop user's data.
    logger.DATA_DIR = path.parent
    pipe.send(life.checked(lambda: record(b, path)))


def bounded(b):
    ctx = multiprocessing.get_context("spawn")
    import private_paths
    with tempfile.TemporaryDirectory(prefix="H08-", dir=private_paths.work()) as directory:
        reader, writer = ctx.Pipe(False)
        with reader, writer:
            proc = ctx.Process(target=child, args=(b, Path(directory) / "capture.csv", writer))
            proc.start()
            try:
                writer.close()
                proc.join(b.seconds + 120)
                h.require(proc.exitcode == 0 and reader.poll(), "recording timeout or missing evidence")
                try:
                    return reader.recv()
                except EOFError:
                    return h.BLOCKED, "recorder exited without evidence"
            finally:
                if proc.is_alive():
                    proc.terminate()
                    proc.join(25)
                if proc.is_alive():
                    proc.kill()
                    proc.join(5)


def binding(b):
    return tuple(line for line in bench.command("lsof", "-nP", "-iTCP:" + str(b.port),
                                                "-sTCP:LISTEN", "-Fn").splitlines() if line.startswith("n"))


def restore(b, original):
    try:
        if active.enabled.get() and getattr(b, "release_requested", False) is True and not b.absent():
            import handoff
            handoff.wait_for_exit(b)
        if not b.absent():
            verify(b.session() and binding(b) == original, "dashboard binding changed")
            socket_check(b.config, bench.listener(b.port))
            return h.PASS, "original dashboard verified"
        life.ownership(b.config, None)
        if active.enabled.get():
            import handoff
            handoff.resume(b)
        else:
            life.prompt("Restore the original dashboard with its verified launcher, database and binding.")
        verify(b.session() and binding(b) == original, "dashboard binding changed")
        socket_check(b.config, bench.listener(b.port))
        return h.PASS, "dashboard and sole receiver worker restored"
    except (KeyboardInterrupt, EOFError):
        return h.BLOCKED, "verify restoration manually"


def execute(b, supervised, rows):
    b.original = b.session()[0]
    original = binding(b)
    h.require(original, "missing listener")
    socket_check(b.config, b.original)
    rows["dashboard"] = h.PASS, "verified listener, database, lock and sole Wi-Fi worker"
    if not supervised:
        rows["release"] = h.BLOCKED, "attended handoff required"
        return
    import meshtastic.tcp_interface  # Fail before requesting any handoff if the SDK is absent.
    if active.enabled.get():
        import handoff
        identity = handoff.prepare(b, original)
    else:
        h.require(sys.stdin.isatty() and sys.stdout.isatty(), "interactive terminal required")
    try:
        if active.enabled.get():
            emit("Releasing the verified dashboard and its Wi-Fi receiver")
            handoff.release(b, identity)
        else:
            life.prompt("Only with exclusive access and restart instructions, stop the verified dashboard and its supervisor.")
        b.loss("H07", b.original)
        rows["release"] = h.PASS, "dashboard exited and endpoint free"
        emit("Recording positions and checking CSV finalisation")
        rows["recording"] = bounded(b)
        life.ownership(b.config, None)
        if rows["recording"][0] == h.PASS:
            rows["finalisation"] = h.PASS, "CSV closed and socket released"
        else:
            rows["finalisation"] = h.BLOCKED, "socket released but CSV unverified"
    finally:
        if active.enabled.get():
            # A normal terminal interruption must not also kill restoration.
            previous = {sig: signal.signal(sig, lambda *_: None)
                        for sig in (signal.SIGINT, signal.SIGTERM)}
            try:
                emit("Restoring dashboard and checking exclusive ownership")
                rows["restoration"] = life.checked(lambda: restore(b, original))
            finally:
                for sig, handler in previous.items():
                    signal.signal(sig, handler)
        else:
            rows["restoration"] = life.checked(lambda: restore(b, original))


def main(argv=None, write=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="override local HIL mapping")
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--supervised", action="store_true")
    args = parser.parse_args(argv)
    import private_paths
    private_paths.configure(parser, args)
    signal.signal(signal.SIGTERM, interrupt)
    if not 5 <= args.seconds <= 900:
        parser.error("use 5–900 seconds")
    if write is None:
        write = h.new_writer()
    rows = {"checkout": life.checked(h.checkout)}
    rows.update(dict.fromkeys(STAGES, (h.SKIP, "prerequisite not met")))

    def run():
        config = json.loads(args.config.read_bytes())
        h.require(h.mapping(config)[0] == h.PASS, "invalid mapping")
        execute(life.Bench(config, "dashboard", args.seconds), args.supervised, rows)
        return h.PASS, "observations complete"

    if rows["checkout"][0] == h.PASS:
        try:
            outcome = life.checked(run)
        except (KeyboardInterrupt, EOFError, ImportError):
            outcome = h.BLOCKED, "interrupted or missing radio dependencies"
        if outcome[0] != h.PASS:
            key = next((k for k in STAGES if rows[k][0] == h.SKIP), "recording")
            rows[key] = outcome
    if args.supervised and rows["restoration"][0] != h.PASS:
        print("Verify original dashboard manually. Never start another client while ownership is uncertain.")
    statuses = {result[0] for result in rows.values()}
    code = 1 if h.FAIL in statuses else 0 if statuses == {h.PASS} else 2
    return write("H08", [observe.row(k, v) for k, v in rows.items()],
                          [h.PASS, h.FAIL, h.BLOCKED][code], code)


if __name__ == "__main__":
    raise SystemExit(main())
