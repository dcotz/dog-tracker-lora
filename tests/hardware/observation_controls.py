"""Fictional snapshots, controlled time, no network, USB, BLE or app access."""
import json
import unittest
from unittest.mock import patch

import observe as o
from controls import CONFIG
from preflight import BLOCKED, PASS, FAIL, probe

T = 1800000000
A, B = CONFIG["tiff_node"], CONFIG["berry_node"]


def packet(n=1, seconds=0, kind="position", **changes):
    t = T + seconds
    fields = dict(fix=t, lat=12.34, lon=0) if kind == "position" else dict(level=0, powered=False)
    return dict(dict(fields, id=n, source=t, rx=t, imported=t), **changes)


def state(t, node=A, **fields):
    receiver = dict(generation="a"*24, node=CONFIG["sarn_node"], status="Connected", switching=False,
                    connected=True, target=dict(transport="wifi", address=CONFIG["sarn_host"], port=4403))
    return dict(now=T+t, receiver=receiver, profiles={node: dict(node=node, **fields)})


class Observations(unittest.TestCase):
    def setUp(self):
        self.w = o.Window(CONFIG, 30)
        self.w.sample(state(0, position=packet(), battery=packet(2, kind="battery")), T)
        self.assertFalse(self.w.accepted)

    def test_stationary_fix_and_zero_battery_are_independent(self):
        p = packet(3, 4)
        self.w.sample(state(5, position=p, battery=packet(2, kind="battery")), T+5)
        self.assertEqual(set(self.w.accepted), {("tiff", "position")})
        self.w.sample(state(8, position=p, battery=packet(4, 7, "battery")), T+8)
        self.assertEqual(len(self.w.accepted), 2)
        self.assertEqual(self.w.accepted["tiff", "position"]["fix"], T+4)

    def test_no_fix_cached_or_out_of_range(self):
        for i, change in enumerate([dict(fix=None), dict(fixType=1), dict(fixQuality=0),
                                    dict(lat=True), dict(lat=91), dict(lon=-181), dict(lat=0),
                                    dict(lat=float("nan")), dict(rx=None), dict(id=None),
                                    dict(source=None), dict(imported=False)], 3):
            self.w.sample(state(i, position=packet(i, i, **change)), T+i)
        self.assertFalse(self.w.accepted)

    def test_duplicate_replay_future_reorder_and_recovery(self):
        for i, p in [(2, packet(1, 2)), (4, packet(3, 1)), (6, packet(4, 7)),
                     (45, packet(5, 8, imported=T+45, rx=T+45)), (46, packet(6, 7))]:
            self.w.sample(state(i, position=p), T+i)
            self.assertFalse(self.w.accepted)
        self.w.sample(state(50, position=packet(7, 49)), T+50)
        self.assertEqual(len(self.w.accepted), 1)

    def test_telemetry_requires_own_sample_and_value(self):
        for i, change in enumerate([dict(source=None), dict(level=101), dict(level=-1),
                                    dict(level=True), dict(powered=True), dict(powered=None),
                                    dict(level=None), dict(rx=None), dict(imported=None)], 3):
            self.w.sample(state(i, battery=packet(i, i, "battery", **change)), T+i)
        self.assertFalse(self.w.accepted)
        self.w.sample(state(20, battery=packet(30, 20, "battery", powered=True, level=None)), T+20)
        self.assertEqual(set(self.w.accepted), {("tiff", "battery")})

    def test_wrong_sender_and_scoped_ids(self):
        data = state(2, position=packet(3, 2))
        data["profiles"][A]["node"] = B
        self.w.sample(data, T+2)
        self.assertFalse(self.w.accepted)
        data = state(3, position=packet(4, 3))
        data["profiles"][B] = dict(node=B, position=packet(4, 3))
        self.w.sample(data, T+3)
        self.assertEqual(len(self.w.accepted), 2)

    def test_replaced_subscription_and_redaction(self):
        self.w.sample(state(2, position=packet(3, 2)), T+2)
        text = json.dumps(o.results(self.w, "position", [], False))
        for private in (A, "12.34", "a"*24, str(T)):
            self.assertNotIn(private, text)
        s = state(3, position=packet(4, 3))
        s["receiver"]["generation"] = "b"*24
        self.w.sample(s, T+3)
        self.assertFalse(self.w.accepted)
        self.assertEqual(o.verdict([]), (BLOCKED, 2))

    def test_timeout_loss_and_recovery(self):
        def read(config):
            s = state(clock[0], position=packet(10+clock[0], clock[0]))
            if clock[0] == 4:
                s["receiver"]["connected"] = False
            return s

        for limit, count in [(6, 0), (8, 0), (10, 1)]:
            clock = [0]
            with patch("observe.time.monotonic", side_effect=lambda: clock[0]), \
                    patch("observe.time.time", side_effect=lambda: T+clock[0]), \
                    patch("observe.time.sleep", side_effect=lambda n: clock.__setitem__(0, clock[0]+n)):
                w = o.Window(CONFIG, 30)
                o.watch(w, limit, 2, False, read)
                self.assertEqual(clock[0], limit)
                self.assertEqual(len(w.accepted), count)
                self.assertEqual(o.verdict(o.results(w, "battery", [], False)), (BLOCKED, 2))

    def test_wrong_receiver_and_malformed_state(self):
        def wrong(config):
            s = state(1)
            s["receiver"]["node"] = A
            return s

        self.assertEqual(o.watch(self.w, 3, 2, False, wrong)[0], FAIL)
        self.assertIsNone(self.w.start)
        for broken in (None, {}, [], dict(state(1), now=float("inf")), dict(state(1), profiles=[])):
            self.assertEqual(probe(lambda: self.w.sample(broken, T+1))[0], BLOCKED)

    def test_tablet_connected_row_and_sample(self):
        fields = ["Berry · "+B, "Connected • Reference: Receiver", "Test · "+A, "Show on Map",
                  "Battery • 0%&#10;Phone RX 3s ago · Radio RX 4s ago&#10;Sample 5s ago",
                  "Last position • Saved", "No fix"]
        xml = "<hierarchy>" + "".join(f'<node package="{o.h.ANDROID}" text="{s}"/>' for s in fields) + "</hierarchy>"
        rows = o.android_rows(xml, CONFIG)
        self.assertEqual(rows["position"], "")
        def confirmed(text):
            return o.matches(text, "battery", packet(9, 15, "battery"), T, T+20, T+21)
        self.assertTrue(confirmed(rows["battery"]))
        for bad in ("Saved", "unknown", "1min ago", "18s ago"):
            self.assertFalse(confirmed(rows["battery"].replace("5s ago", bad)))
        self.assertFalse(confirmed(rows["battery"].replace("0%", "1%")))
        for x in (xml.replace(B,A), xml.replace("Connected","Disconnected"), xml[:-3]):
            self.assertEqual(probe(lambda: o.android_rows(x, CONFIG))[0], BLOCKED)


if __name__ == "__main__":
    unittest.main()
