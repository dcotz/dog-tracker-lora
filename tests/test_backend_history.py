"""Check retained dashboard state across real SQLite closes, using only invented positions."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.tracking_service.state import Store
from fixtures import EPOCH

NODE = "!20000001"


class HistoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "dashboard.sqlite"
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.db.close())
        self.store.save(dict(node=NODE, name="Example", color="#112233", kind="Dog"))

    def restart(self):
        self.store.db.close()
        self.store = Store(self.path)

    def report(self, offset, *, fix=None, cached=False, receiver=None):
        position = dict(latitude=0, longitude=offset / 100, timestamp=EPOCH + (fix or offset))
        packet = dict(fromId=NODE, id=offset, rxTime=EPOCH + offset,
                      decoded=dict(portnum=3, position=position))
        return self.store.ingest(packet, EPOCH + offset, cached=cached, receiver=receiver)

    def control(self, action, offset):
        with patch("backend.tracking_service.tracks.time.time", return_value=EPOCH + offset):
            self.store.tracks.control(NODE, action)

    def test_limit_pause_resume_clear_and_restart(self):
        self.report(1)
        self.assertNotIn(NODE, self.store.tracks.routes)
        self.store.tracks.configure(3, False)
        self.control("start", 2)
        for offset in range(3, 7):
            self.assertTrue(self.report(offset))
        self.control("stop", 7)
        self.assertTrue(self.report(8))
        self.restart()
        self.assertEqual(self.store.tracks.options, dict(limit=3, fade=False))
        route = self.store.tracks.routes[NODE]
        self.assertFalse(route["active"])
        self.assertEqual([p[2] - EPOCH for p in route["points"]], [4, 5, 6])
        self.assertEqual(self.store.profiles[NODE]["position"]["id"], 8)
        self.control("start", 9)
        self.report(10)
        self.report(11)
        points = self.store.tracks.routes[NODE]["points"]
        self.assertEqual([(p[2] - EPOCH, p[3]) for p in points],
                         [(6, False), (10, True), (11, False)])
        self.control("clear", 12)
        self.restart()
        self.assertEqual(self.store.tracks.routes[NODE]["points"], [])
        self.assertTrue(self.store.tracks.routes[NODE]["active"])
        self.assertTrue(self.report(13))
        self.assertEqual(len(self.store.tracks.routes[NODE]["points"]), 1)

    def test_replay_and_equal_or_older_fix_preserve_saved_age(self):
        self.control("start", 1)
        self.report(10)
        saved = self.store.profiles[NODE]["position"]
        self.restart()
        for arrival, fix in ((10, 11), (12, 9), (13, 10)):
            self.assertFalse(self.report(arrival, fix=fix))
        self.assertEqual(self.store.profiles[NODE]["position"], saved)
        self.assertEqual(len(self.store.tracks.routes[NODE]["points"]), 1)

    def test_cache_and_fixed_pin_are_not_route_samples(self):
        self.control("start", 1)
        self.store.set_pin(NODE, "manual", 0, 1)
        self.assertTrue(self.report(2, receiver=NODE))
        self.store.set_pin(NODE, "gps", None, None)
        self.assertTrue(self.report(3, cached=True, receiver=NODE))
        self.assertTrue(self.report(4, receiver=NODE))
        self.assertEqual(self.store.tracks.routes[NODE]["points"], [[0, 0.04, EPOCH + 4, True]])

    def test_reducing_limit_trims_stopped_routes_and_delete_survives_restart(self):
        self.control("start", 1)
        self.report(2)
        self.report(3)
        self.control("stop", 4)
        self.store.tracks.configure(1, True)
        self.restart()
        self.assertEqual(self.store.tracks.routes[NODE]["points"], [[0, 0.03, EPOCH + 3, False]])
        self.store.delete(NODE)
        self.restart()
        self.assertNotIn(NODE, self.store.profiles)
        self.assertNotIn(NODE, self.store.tracks.routes)

    def test_queued_points_before_start_are_excluded(self):
        # Worker arrival precedes the Track action but delivery to SQLite follows it.
        self.control("start", 10)
        self.assertTrue(self.report(9))
        self.assertEqual(self.store.profiles[NODE]["position"]["id"], 9)
        self.assertEqual(self.store.tracks.routes[NODE]["points"], [])
        self.assertTrue(self.report(10))
        self.control("stop", 11)
        self.control("start", 15)
        self.assertTrue(self.report(14))
        self.assertTrue(self.report(16))
        self.restart()
        points = self.store.tracks.routes[NODE]["points"]
        self.assertEqual([(point[2] - EPOCH, point[3]) for point in points], [(10, True), (16, True)])

    def test_rx_only_must_advance_both_clocks(self):
        self.control("start", 1)
        self.assertTrue(self.report(20, fix=10))
        self.restart()
        original = self.store.profiles[NODE]["position"]

        def rx_only(rx):
            packet = dict(fromId=NODE, id=100 + rx, rxTime=EPOCH + rx,
                          decoded=dict(portnum=3, position=dict(latitude=0, longitude=1)))
            return self.store.ingest(packet, EPOCH + 100 + rx)

        # Both packets beat the old fix clock but neither advances radio RX.
        for rx in (15, 20):
            self.assertFalse(rx_only(rx))
            self.assertEqual(self.store.profiles[NODE]["position"], original)
        self.assertTrue(rx_only(21))
        latest = self.store.profiles[NODE]["position"]
        self.assertEqual(latest["rx"], EPOCH + 21)
        self.assertIsNone(latest["fix"])
        self.assertEqual(len(self.store.tracks.routes[NODE]["points"]), 2)
