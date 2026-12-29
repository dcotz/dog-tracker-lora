"""Replay shared inputs through production functions with no device, sleep or user files."""

from datetime import datetime, timezone
from copy import deepcopy
import unittest
from unittest.mock import patch

from apps.desktop.shared.packet_format import application, summary
from backend.tracking_service.state import Store
from fixtures import EPOCH, fingerprint, packets, scenarios
from radio.readings import Readings, packet_reading, packet_sender, update
from radio.session import ReceiverSession


class FixtureContract(unittest.TestCase):
    def test_scenario_inventory_and_order(self):
        required = {"positions": {"P02", "P03", "P06"}, "telemetry": {"P07"},
                    "messages": {"F03"}, "connection_events": {"F04"}}
        for kind, ids in required.items():
            cases = scenarios(kind)
            self.assertTrue(ids <= {case["case"] for case in cases})
            for case in cases:
                times = [step["at"] for step in case["steps"]]
                self.assertTrue(times and times[0] == 0)
                self.assertEqual(times, sorted(times))

    def test_frame_pairs(self):
        frames = scenarios("frames")
        names = set()
        for step in packets():
            name = step["name"]
            with self.subTest(name=name):
                self.assertNotIn(name, names)
                names.add(name)
                frame = frames[name]
                raw = bytes.fromhex(frame["fromRadioHex"])
                self.assertTrue(raw)
                self.assertEqual(fingerprint(step["packet"], raw), frame["sha256"])
                self.assertEqual(packet_sender(step["packet"]), step["expect"]["node"])
        self.assertEqual(names, set(frames))


class PacketReplay(unittest.TestCase):
    def test_radio_positions(self):
        for case in scenarios("positions"):
            for step in case["steps"]:
                with self.subTest(name=step["name"]):
                    node, metrics, pos, telemetry = packet_reading(step["packet"])
                    self.assertFalse(telemetry)
                    receipt = datetime.fromtimestamp(EPOCH + step["at"], timezone.utc)
                    reading = update(Readings(), metrics, pos, receipt)
                    expected = step["expect"]
                    self.assertEqual(node, expected["node"])
                    self.assertEqual(list(reading.point) if reading.point else None, expected["point"])
                    self.assertEqual(reading.altitude_m, expected.get("altitude"))

    def replay(self, kind, key):
        for case in scenarios(kind):
            store = Store(":memory:")
            self.addCleanup(store.db.close)
            for step in case["steps"]:
                with self.subTest(name=step["name"]):
                    expected = step["expect"]
                    node = expected["node"]
                    if node not in store.profiles:
                        store.save({"node": node})
                    before = deepcopy(store.profiles[node].get(key))
                    now = EPOCH + step["at"]
                    accepted = store.ingest(step["packet"], now)
                    self.assertIs(accepted, expected["accepted"])
                    after = store.profiles[node].get(key)
                    if not accepted:
                        self.assertEqual(after, before)
                    elif key == "position":
                        self.assertEqual([after["lat"], after["lon"]], expected["point"])
                        self.assertEqual(after["alt"], expected["altitude"])
                        self.assertEqual(after["imported"], now)
                        self.assertEqual(after["rx"], step["packet"].get("rxTime"))
                        self.assertEqual(after["fix"], step["packet"]["decoded"]["position"].get("timestamp"))
                    else:
                        self.assertEqual(after["level"], expected["level"])
                        self.assertIs(after["powered"], expected["powered"])

    def test_dashboard_position_order(self):
        self.replay("positions", "position")

    def test_dashboard_battery(self):
        self.replay("telemetry", "battery")

    def test_console_text(self):
        for case in scenarios("messages"):
            for step in case["steps"]:
                with self.subTest(name=step["name"]):
                    packet = step["packet"]
                    self.assertEqual(summary(application(packet), packet["decoded"]), step["expect"]["display"])
                    self.assertIsNone(packet_reading(packet))

    @patch("radio.session.Timer")
    def test_send_lifecycle(self, timer):
        # Drive the real session callbacks manually. Never start the radio worker.
        for case in scenarios("connection_events"):
            self.assertEqual([step["event"] for step in case["steps"]],
                             ["connected", "send", "deadline", "sdk_return", "send", "disconnect"])
            session = ReceiverSession("synthetic", "USB")
            requests = {}
            for step in case["steps"]:
                event = step["event"]
                if event == "connected":
                    session.ready = True
                    session._channels = {1: "Example"}
                    continue
                request = step["request"]
                if event == "send":
                    future = session.send_text(1, "Example")
                    requests[request] = (future, timer.call_args, step["at"])
                    continue
                future, scheduled, start = requests[request]
                if event == "deadline":
                    delay, callback = scheduled.args
                    self.assertEqual(start + delay, step["at"])
                    callback(*scheduled.kwargs["args"])
                elif event == "sdk_return":
                    session._handle("sent", None)
                elif event == "disconnect":
                    session.disconnect()
                    session._finish_send("receiver disconnected")
                else:
                    self.fail(f"Unknown event {event}")
                self.assertIsInstance(future.exception(timeout=0), ConnectionError)
                self.assertIn(step["expect"], str(future.exception()))
