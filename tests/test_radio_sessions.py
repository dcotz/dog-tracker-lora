"""Inject worker events into the real session without starting a radio thread."""

from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from fixtures import EPOCH, scenarios
from radio.manager import RadioManager
from radio.session import ReceiverIdentities, ReceiverSession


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
        self.assertEqual(self.radio.directory()["!20000001"], "Demo")
        self.assertTrue(monitor.events.empty())
        recording = self.radio.subscribe()
        self.packet(recording.started, scenarios("positions")[0]["steps"][0]["packet"])
        self.assertEqual(self.radio.position_senders(), {"!20000001"})
        self.assertFalse(self.radio.telemetry_senders())
        self.radio.unsubscribe(recording)
        self.radio.unsubscribe(monitor)
