"""Inject worker events into the real session without starting a radio thread."""

from datetime import datetime, timezone
from queue import Empty
import unittest
from unittest.mock import patch

from fixtures import EPOCH, scenarios
from radio.manager import RadioManager
from radio.session import InvalidMessage, ReceiverIdentities, ReceiverSession, SendBusy, SendUnavailable, SubmissionUnknown


LOCAL = 0x10000001


class OwnershipTests(unittest.TestCase):
    def test_endpoint_reuse_and_handshake_conflict(self):
        manager = RadioManager()
        with patch.object(ReceiverSession, "start") as start, \
                patch.object(ReceiverSession, "is_alive", return_value=True):
            usb = manager.connect("COM7")
            self.assertIs(manager.connect("COM7"), usb)
            ble = manager.connect("AA:BB:CC:DD:EE:FF", bluetooth=True)
            self.assertIs(manager.connect("aa:bb:cc:dd:ee:ff", bluetooth=True), ble)
            wifi = manager.connect_wifi("Example.local")
            self.assertIs(manager.connect_wifi("example.local", 4403), wifi)
            with self.assertRaises(ValueError):
                manager.connect_wifi("example.local", skip_nodes=True)
            self.assertEqual(start.call_count, 3)

    def test_duplicate_cleanup_cannot_release_another_transport(self):
        identities = ReceiverIdentities()
        owner = ReceiverSession("COM7", "USB", identities=identities)
        owner._handle("ready", LOCAL)
        for transport in ("BLE", "Wi-Fi"):
            duplicate = ReceiverSession("other", transport, identities=identities)
            duplicate._handle("ready", LOCAL)
            self.assertFalse(duplicate.ready)
            self.assertIn("!10000001", duplicate.error)
            identities.release(duplicate)
        self.assertTrue(owner.ready)
        owner.disconnect()
        identities.release(owner)
        replacement = ReceiverSession("other", "BLE", identities=identities)
        replacement._handle("ready", LOCAL)
        self.assertTrue(replacement.ready)

    def test_late_ready_after_cancel_cannot_reopen_session(self):
        radio = ReceiverSession("fake", "USB")
        radio.disconnect()
        radio._handle("ready", LOCAL)
        with self.assertRaises(ConnectionError):
            radio.subscribe()
        self.assertFalse(radio.ready)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.radio = ReceiverSession("fake", "USB")
        self.radio._handle("ready", LOCAL)

    def packet(self, arrival, packet):
        self.radio._handle("packet", (arrival, datetime.fromtimestamp(EPOCH, timezone.utc), packet))

    def test_full_monitor_and_independent_capture_lifetimes(self):
        monitor = self.radio.subscribe(capacity=1)
        first = self.radio.subscribe()
        second = self.radio.subscribe()
        start = second.started
        self.packet(monitor.started - 1, {"id": 9})
        self.packet(start, {"id": 10})
        self.radio.unsubscribe(first)
        self.packet(start + 1, {"id": 11})
        self.assertEqual(monitor.dropped, 1)
        for sub, ids in ((monitor, [10]), (first, [10]), (second, [10, 11])):
            self.assertEqual([sub.events.get_nowait()[2]["id"] for _ in ids], ids)
            self.assertTrue(sub.events.empty())
        self.radio.unsubscribe(second)
        with self.assertRaises(RuntimeError):
            self.radio.disconnect()
        self.radio.unsubscribe(monitor)
        self.radio.disconnect()
        self.assertFalse(self.radio.ready)

    def test_download_interlock_and_directory_activity(self):
        recording = self.radio.subscribe()
        with self.assertRaises(RuntimeError):
            self.radio.download_nodes()
        self.radio.unsubscribe(recording)
        self.radio.download_nodes()
        with self.assertRaises(ConnectionError):
            self.radio.subscribe()
        monitor = self.radio.subscribe(capacity=1)
        self.radio._handle("directory_node", (0x20000001, "Demo"))
        self.radio._handle("nodes_complete", None)
        self.assertFalse(self.radio.packet_senders())
        snapshot = self.radio.directory()
        self.assertEqual(snapshot["!20000001"], "Demo")
        self.assertEqual(self.radio.revision, 1)
        self.assertTrue(monitor.events.empty())
        recording = self.radio.subscribe()
        self.packet(recording.started, scenarios("positions")[0]["steps"][0]["packet"])
        self.assertEqual(self.radio.position_senders(), {"!20000001"})
        self.assertFalse(self.radio.telemetry_senders())
        self.assertEqual(self.radio.directory(), snapshot)
        self.assertEqual(self.radio.revision, 1)
        self.radio.unsubscribe(recording)
        self.radio.unsubscribe(monitor)

        # A previously unknown sender can be heard before the SDK supplies its name.
        node = "!20000002"
        telemetry = dict(fromId=node, decoded=dict(portnum=67))
        self.packet(recording.started + 1, telemetry)
        unnamed = self.radio.directory()
        self.assertEqual(unnamed, {**snapshot, node: ""})
        self.assertEqual(self.radio.revision, 2)
        self.radio._handle("node", (0x20000002, "Echo"))
        self.radio._handle("node", (0x20000002, "Echo"))
        self.assertEqual(self.radio.revision, 3)
        self.assertEqual(unnamed[node], "")
        self.packet(recording.started + 2, telemetry)
        self.assertEqual(self.radio.directory()[node], "Echo")
        self.assertEqual(self.radio.revision, 3)
        self.radio._handle("node", (0x20000002, ""))
        self.assertEqual(self.radio.directory()[node], "")
        self.assertEqual(self.radio.revision, 4)

    def test_independent_position_and_battery_clocks(self):
        node = "!20000001"
        position = next(case for case in scenarios("positions") if case["case"] == "P02")
        telemetry = dict(fromId=node, id=90, decoded=dict(
            portnum=67, telemetry=dict(deviceMetrics=dict(batteryLevel=0))))

        def receive(offset, packet):
            receipt = datetime.fromtimestamp(EPOCH + offset, timezone.utc)
            self.radio._handle("packet", (offset, receipt, packet))
            return self.radio.readings([node])[node]

        battery = receive(0, telemetry)
        self.assertEqual(battery.level, 0)
        self.assertEqual(battery.battery_at, datetime.fromtimestamp(EPOCH, timezone.utc))
        self.assertIsNone(battery.position_at)
        updated = receive(30, position["steps"][-1]["packet"])
        self.assertEqual(updated.battery_at, battery.battery_at)
        self.assertEqual(updated.position_at, datetime.fromtimestamp(EPOCH + 30, timezone.utc))
        again = receive(60, dict(telemetry, id=91))
        self.assertEqual(again.position_at, updated.position_at)
        self.assertEqual(again.battery_at, datetime.fromtimestamp(EPOCH + 60, timezone.utc))

    def test_bad_fixes_do_not_refresh_previous_position(self):
        node = "!20000001"
        cases = {case["case"]: case["steps"] for case in scenarios("positions")}
        first = cases["P02"][0]["packet"]
        self.packet(0, first)
        original = self.radio.readings([node])[node]
        self.assertEqual(original.point, (0, 1))
        self.assertEqual(original.position_at, datetime.fromtimestamp(EPOCH, timezone.utc))
        self.assertEqual(original.fix_at, datetime.fromtimestamp(EPOCH - 1, timezone.utc))
        self.assertEqual(original.altitude_m, 0)
        self.assertFalse(original.no_fix)

        for step in cases["P03"][1:]:
            with self.subTest(report=step["name"]):
                offset = step["at"]
                receipt = datetime.fromtimestamp(EPOCH + offset, timezone.utc)
                self.radio._handle("packet", (offset, receipt, step["packet"]))
                current = self.radio.readings([node])[node]
                self.assertTrue(current.no_fix)
                self.assertEqual(current.point, original.point)
                self.assertEqual(current.fix_at, original.fix_at)
                self.assertEqual(current.position_at, original.position_at)
                self.assertEqual(current.altitude_m, original.altitude_m)

        # A recovered 2D fix must not inherit the previous altitude.
        position = dict(latitude=2, longitude=3, timestamp=EPOCH + 28, fixType=2)
        recovered = dict(first, id=99, decoded=dict(first["decoded"], position=position))
        receipt = datetime.fromtimestamp(EPOCH + 30, timezone.utc)
        self.radio._handle("packet", (30, receipt, recovered))
        current = self.radio.readings([node])[node]
        self.assertFalse(current.no_fix)
        self.assertEqual(current.point, (2, 3))
        self.assertEqual(current.position_at, receipt)
        self.assertEqual(current.fix_at, datetime.fromtimestamp(EPOCH + 28, timezone.utc))
        self.assertIsNone(current.altitude_m)


class SendRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.radio = ReceiverSession("synthetic", "USB")
        self.radio._handle("ready", LOCAL)
        self.radio._handle("channels", {1: "Example"})
        timer = patch("radio.session.Timer")
        self.timer = timer.start()
        self.addCleanup(timer.stop)
        self.first = self.radio.send_text(1, "First")
        self.expiry = self.timer.call_args
        # Act as the worker taking exactly one command before it stalls.
        self.assertEqual(self.radio._outgoing.get_nowait()[:3], (1, "Example", "First"))

    def expire_first(self):
        delay, callback = self.expiry.args
        self.assertEqual(delay, 15)
        callback(*self.expiry.kwargs["args"])
        self.assertIsInstance(self.first.exception(timeout=0), SubmissionUnknown)
        self.assertIn("15s timeout", str(self.first.exception()))

    def test_block_overlap_until_worker_returns(self):
        with self.assertRaises(InvalidMessage):
            self.radio.send_text(1, "é" * 101)
        with self.assertRaises(SendUnavailable):
            self.radio.send_text(2, "Unknown slot")
        for state in ("pending", "timed out"):
            if state == "timed out":
                self.expire_first()
            with self.subTest(state=state):
                with self.assertRaises(SendBusy):
                    self.radio.send_text(1, "Overlap")
                with self.assertRaises(RuntimeError):
                    self.radio.download_nodes()
                with self.assertRaises(Empty):
                    self.radio._outgoing.get_nowait()

    def test_late_reply_neither_retries_nor_changes_outcome(self):
        self.expire_first()
        failure = self.first.exception(timeout=0)
        with self.assertRaises(Empty):
            self.radio._outgoing.get_nowait()
        self.radio._handle("sent", None)
        self.assertIs(self.first.exception(timeout=0), failure)
        with self.assertRaises(Empty):
            self.radio._outgoing.get_nowait()

    def test_fresh_send_owns_its_reply_after_timeout(self):
        self.expire_first()
        self.radio._handle("sent", None)
        second = self.radio.send_text(1, "Second")
        self.assertEqual(self.radio._outgoing.get_nowait()[:3], (1, "Example", "Second"))
        # Replay an old timer callback while a different request owns the writer.
        self.expire_first()
        self.assertFalse(second.done())
        self.radio._handle("sent", None)
        self.assertIsNone(second.result(timeout=0))
        for reason, expected in (("sensitive SDK detail", "radio write error"),
                                 ("ConnectionError", "link or channel unavailable"),
                                 ("receiver disconnected", "receiver disconnected")):
            with self.subTest(reason=reason):
                attempt = self.radio.send_text(1, "Private draft")
                self.radio._outgoing.get_nowait()
                self.radio._handle("sent", reason)
                with self.assertRaises(SubmissionUnknown) as failure:
                    attempt.result(timeout=0)
                self.assertEqual(str(failure.exception),
                                 f"Transmission unconfirmed ({expected}). Check before resending.")
        with self.assertRaises(Empty):
            self.radio._outgoing.get_nowait()
