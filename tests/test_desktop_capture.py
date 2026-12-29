"""Exercise the CLI and GUI's shared capture path with temporary CSVs and no hardware."""

import csv
import errno
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fixtures import EPOCH, scenarios
from position_logger import position_logger as logger
from radio.session import ReceiverSession


A, B = "!20000001", "!20000002"


class CaptureTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / "apps/desktop/position_logger/data"
        self.data.mkdir(parents=True)
        self.now = 1000
        # Replace module references only. The queue and test runner keep their real clocks.
        clock = SimpleNamespace(monotonic=lambda: self.now)
        for override in (patch.object(logger, "DATA_DIR", self.data),
                         patch.object(logger, "time", clock), patch("radio.session.time", clock)):
            override.start()
            self.addCleanup(override.stop)
        self.radio = ReceiverSession("synthetic", "USB")
        self.radio._handle("ready", 0x10000001)
        self.args = SimpleNamespace(port="synthetic", nodes={A: "Demo"}, output=None, minutes=1)
        self.stop = logger.CaptureStop()
        self.steps = next(case["steps"] for case in scenarios("positions") if case["case"] == "P02")

    def deliver(self, offset, packet):
        utc = datetime.fromtimestamp(EPOCH + offset, timezone.utc)
        self.radio._handle("packet", (self.start + offset, utc, packet))

    def capture(self, produce, **callbacks):
        subscribe = self.radio.subscribe

        def guarded_subscription():
            sub = subscribe()
            self.events = sub.events
            get = self.events.get

            def read(timeout):
                # The producer runs synchronously. An unexpected wait would hang CI.
                if sub.events.empty():
                    self.fail("Capture waited for an unscheduled packet")
                return get(block=False)

            self.events.get = read
            return sub

        def ready(start):
            self.start = start
            produce()

        with patch.object(self.radio, "subscribe", guarded_subscription):
            logger.run_logger(self.args, self.stop, lambda line: None, ready,
                              radio=self.radio, **callbacks)

    def rows(self, node=A):
        with self.args.outputs[node].open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_per_sender_csv_under_monitor_pressure(self):
        monitor = self.radio.subscribe(capacity=1)
        self.args.nodes[B] = "Other"
        counts = []

        def produce():
            for step in self.steps:
                self.deliver(step["at"], step["packet"])
            self.now += 60
            self.radio._handle("progress", self.now)

        self.capture(produce, on_counts=lambda total, saved: counts.append((total, saved)))
        self.assertEqual(counts[-1], (4, 3))
        self.assertEqual(monitor.dropped, 3)
        for node in (A, B):
            expected = [step for step in self.steps if step["expect"]["node"] == node
                        and step["expect"]["capture"]]
            rows = self.rows(node)
            self.assertEqual([row["packet_id"] for row in rows],
                             [str(step["packet"]["id"]) for step in expected])
            for row, step in zip(rows, expected):
                gap = step["expect"].get("gapSeconds")
                self.assertEqual(row["gap_s"], "NA" if gap is None else f"{gap:.3f}")
                self.assertEqual(row["sender"], node)
        first = self.rows()[0]
        self.assertEqual(float(first["latitude_deg"]), 0)
        self.assertEqual(first["altitude_m"], "0")
        self.assertEqual(first["rx_rssi_dbm"], "NA")
        self.assertTrue(self.radio.ready)
        self.radio.unsubscribe(monitor)
        self.radio.disconnect()

    def test_one_log_stops_while_another_continues(self):
        # Nest the shorter capture inside the longer one's ready callback. Both
        # subscriptions overlap without depending on OS thread scheduling.
        other = SimpleNamespace(port="synthetic", nodes={B: "Other"}, output=None, minutes=None)
        stop_other = logger.CaptureStop()
        monitor = self.radio.subscribe(capacity=1)

        def overlap(start):
            self.deliver(1, self.steps[0]["packet"])
            self.deliver(2, self.steps[2]["packet"])
            self.now = start + 3
            stop_other.set()
            self.radio._handle("progress", self.now)

        def produce():
            logger.run_logger(other, stop_other, lambda line: None, overlap, radio=self.radio)
            self.deliver(30, self.steps[-1]["packet"])
            self.deliver(31, dict(self.steps[2]["packet"], id=13))
            self.now += 60
            self.radio._handle("progress", self.now)

        self.capture(produce)
        self.assertEqual([row["packet_id"] for row in self.rows()], ["11", "12"])
        with other.output.open(encoding="utf-8", newline="") as stream:
            self.assertEqual([row["packet_id"] for row in csv.DictReader(stream)], ["11"])
        self.assertEqual(monitor.dropped, 3)
        self.radio.unsubscribe(monitor)
        self.radio.disconnect()

    def test_raw_display_and_csv_selection_are_independent(self):
        first, _, other, _ = [step["packet"] for step in self.steps]
        raw = []

        def produce():
            for offset, packet in enumerate((other, dict(first, id=None), dict(first, viaMqtt=True),
                                              dict(first, decoded={"portnum": "TELEMETRY_APP"}), first)):
                self.deliver(offset, packet)
            self.now += 60
            self.radio._handle("progress", self.now)

        self.capture(produce, on_raw_position=lambda packet, utc: raw.append(packet["from"]))
        self.assertEqual(raw, [other["from"]] + [first["from"]] * 3)
        row, = self.rows()
        self.assertEqual(row["received_utc"], "2023-11-14T22:13:24.000+00:00")
        self.assertEqual(row["receiver_rx_utc"], "2023-11-14T22:13:20+00:00")

    def test_stop_waits_for_in_transit_packet_and_excludes_cutoff(self):
        self.args.minutes = None

        def produce():
            self.now += 10
            self.stop.set()
            self.now += 2
            self.stop.set()
            read = self.events.get

            def pending(timeout):
                # Stop happened while the worker still had both events in transit.
                self.deliver(9.999, self.steps[0]["packet"])
                self.deliver(10, self.steps[-1]["packet"])
                self.radio._handle("progress", self.now)
                self.events.get = read
                return read(timeout)

            self.events.get = pending

        self.capture(produce)
        self.assertEqual([row["packet_id"] for row in self.rows()], ["11"])

    def test_timed_capture_excludes_exact_deadline(self):
        def produce():
            self.deliver(59.999, self.steps[0]["packet"])
            self.deliver(60, self.steps[-1]["packet"])
            self.now += 61
            self.radio._handle("progress", self.now)

        self.capture(produce)
        self.assertEqual([row["packet_id"] for row in self.rows()], ["11"])

    def test_link_loss_drains_and_closes_csv_before_unsubscribe(self):
        streams = []
        open_file = Path.open
        release = self.radio.unsubscribe

        def track_open(path, *args, **kwargs):
            stream = open_file(path, *args, **kwargs)
            streams.append(stream)
            return stream

        def check_release(sub):
            self.assertEqual(len(streams), 1)
            self.assertTrue(streams[0].closed)
            release(sub)

        def produce():
            self.deliver(1, self.steps[0]["packet"])
            self.now += 2
            self.radio._handle("closing", None)

        with patch.object(Path, "open", track_open), patch.object(self.radio, "unsubscribe", check_release):
            with self.assertRaises(ConnectionError):
                self.capture(produce)
        self.assertEqual([row["packet_id"] for row in self.rows()], ["11"])
        self.radio.disconnect()

    def test_explicit_output_requires_overwrite_opt_in(self):
        self.args.output = self.data / "existing.csv"
        self.args.output.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            self.capture(lambda: self.fail("Existing output was opened"))
        self.assertEqual(self.args.output.read_bytes(), b"keep")
        self.args.overwrite = True
        self.capture(lambda: self.radio._handle("progress", self.start + 60))
        self.assertEqual(self.rows(), [])
        self.assertTrue(self.args.output.read_bytes().startswith(b"received_utc,"))

    @patch("radio.session.Timer")
    def test_csv_advances_during_pending_and_expired_send(self, timer):
        self.radio._handle("channels", {1: "Example"})
        request = self.radio.send_text(1, "Example")
        self.radio._outgoing.get_nowait()

        def produce():
            self.now += 1
            self.deliver(1, self.steps[0]["packet"])

        def saved(node, count, latitude, longitude):
            # Inspect each flushed row before allowing the worker to reply.
            self.assertEqual(len(self.rows()), count)
            if count == 1:
                self.assertFalse(request.done())
                self.now = self.start + 15
                timer.call_args.args[1](*timer.call_args.kwargs["args"])
                self.assertIsInstance(request.exception(timeout=0), ConnectionError)
                self.now = self.start + 30
                self.deliver(30, self.steps[-1]["packet"])
            else:
                self.assertEqual(count, 2)
                self.radio._handle("sent", None)
                self.now = self.start + 60
                self.radio._handle("progress", self.now)

        self.capture(produce, on_position=saved)
        self.assertEqual([row["gap_s"] for row in self.rows()], ["NA", "29.000"])
        self.assertIsInstance(request.exception(timeout=0), ConnectionError)
        self.radio.disconnect()

    def test_csv_write_failure_isolated_to_one_recording(self):
        monitor = self.radio.subscribe(capacity=8)
        other = SimpleNamespace(port="synthetic", nodes={B: "Other"}, output=None, minutes=1)
        real_writer = csv.writer

        def failing_writer(stream):
            writer = real_writer(stream)

            rows_written = 0

            def write(row):
                nonlocal rows_written
                # Allow the header and first row through, then fail only B's next write.
                if rows_written == 2:
                    raise OSError(errno.ENOSPC, "Simulated full disk")
                result = writer.writerow(row)
                rows_written += 1
                return result

            return SimpleNamespace(writerow=write)

        def overlap(start):
            self.deliver(1, self.steps[0]["packet"])
            other_packet = self.steps[2]["packet"]
            self.deliver(2, other_packet)
            self.deliver(3, dict(other_packet, id=13))
            self.now = start + 4

        def produce():
            # A already owns a real writer. Only the new recording sees the fault.
            with patch.object(logger.csv, "writer", failing_writer):
                with self.assertRaises(OSError) as caught:
                    logger.run_logger(other, logger.CaptureStop(), lambda line: None,
                                      overlap, radio=self.radio)
            self.assertEqual(caught.exception.errno, errno.ENOSPC)
            self.assertTrue(self.radio.ready)
            self.deliver(30, self.steps[-1]["packet"])
            self.now = self.start + 60
            self.radio._handle("progress", self.now)

        self.capture(produce)
        with other.output.open(encoding="utf-8", newline="") as stream:
            self.assertEqual([row["packet_id"] for row in csv.DictReader(stream)], ["11"])
        self.assertEqual([row["packet_id"] for row in self.rows()], ["11", "12"])
        self.assertEqual([monitor.events.get_nowait()[2]["id"] for _ in range(4)],
                         [11, 11, 13, 12])
        self.radio.unsubscribe(monitor)
        self.radio.disconnect()

    def test_signal_measurements_and_missing_values(self):
        def produce():
            packet = self.steps[0]["packet"]
            self.deliver(1, dict(packet, rxRssi=-119, rxSnr=-4.25))
            self.deliver(2, dict(packet, id=90, rxRssi=0, rxSnr=0))
            self.deliver(3, dict(packet, id=91))
            self.now += 60
            self.radio._handle("progress", self.now)

        self.capture(produce)
        signals = [(row["rx_rssi_dbm"], row["rx_snr_db"]) for row in self.rows()]
        self.assertEqual(signals, [("-119", "-4.25"), ("0", "0"), ("NA", "NA")])
