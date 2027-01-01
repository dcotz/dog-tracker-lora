"""Synthetic H01/H02 controls. No subprocess, device, network or application access."""
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import preflight as h
import mobile
import bench_server as bench
import hashlib


DEVICE = "A" * 36
CONFIG = dict(iphone_identifier=DEVICE, tablet_serial="sample", host="127.0.0.1", port=8000,
              tiff_node="!10000001", berry_node="!10000002", sarn_node="!10000003",
              sarn_host="example.invalid", sarn_port=4403)


class Controls(unittest.TestCase):
    def test_missing_tool_timeout_nonzero(self):
        for fault, message in [(FileNotFoundError(), "tool missing"),
                               (subprocess.TimeoutExpired("adb", 18), "tool timed out"),
                               (subprocess.CalledProcessError(1, "adb"), "command failed or unsupported")]:
            with self.subTest(fault=message), patch("preflight.subprocess.run", side_effect=fault):
                self.assertEqual(h.probe(lambda: h.run("adb")), (h.BLOCKED, message))

    def test_android_identity_and_install(self):
        row = "sample device usb:1 model:SM_T580"
        package = f"Package [{h.ANDROID}]\nversionName=0.1.5\nversionCode=6\nUser 0: installed=true"
        for devices, model, sdk, data, status in [
            (row, "SM-T580", "27", package, h.PASS),
            ("", "SM-T580", "27", package, h.BLOCKED),
            ("other device usb:2", "SM-T580", "27", package, h.BLOCKED),
            (row, "wrong", "27", package, h.BLOCKED),
            (row, "SM-T580", "26", package, h.BLOCKED),
            (row, "SM-T580", "27", package.replace("true", "false"), h.BLOCKED),
            (row, "SM-T580", "27", package.replace("Code=6", "Code=5"), h.BLOCKED),
        ]:
            with self.subTest(devices=devices, model=model, sdk=sdk), patch(
                    "preflight.run", side_effect=[devices, model, sdk, data]):
                result = h.probe(lambda: h.installed(h.android("sample"), ("0.1.5", "6")))
                self.assertEqual(result[0], status)

    def test_iphone_device_and_build(self):
        device = dict(identifier=DEVICE, hardwareProperties=dict(marketingName="iPhone SE"),
                      connectionProperties=dict(transportType="wired", pairingState="paired"))
        app = dict(bundleIdentifier=h.IOS, version="1.3.2", bundleVersion="42")
        for identifier, apps, status in [
            (DEVICE, [app], h.PASS), ("other", [app], h.BLOCKED),
            (DEVICE, [dict(app, bundleVersion="41")], h.BLOCKED),
            (DEVICE, [dict(app, bundleIdentifier="other")], h.BLOCKED),
            (DEVICE, [], h.BLOCKED), (DEVICE, [app, app], h.BLOCKED),
        ]:
            with self.subTest(identifier=identifier, apps=apps), patch(
                    "preflight.run", side_effect=[
                        json.dumps(dict(info=dict(outcome="success"), result=result))
                        for result in [dict(devices=[device]), dict(deviceIdentifier=identifier, apps=apps)]]):
                self.assertEqual(h.probe(lambda: h.installed(h.ios(DEVICE), ("1.3.2", "42")))[0], status)

    def test_dashboard_http_alone_is_insufficient(self):
        target = dict(transport="wifi", address=CONFIG["sarn_host"], port=4403)
        receiver = dict(node=CONFIG["sarn_node"], connected=True, target=target)
        for value, status in [(receiver, h.PASS), ({}, h.BLOCKED),
                              (dict(receiver, connected="true"), h.BLOCKED),
                              (dict(receiver, connected=False), h.BLOCKED),
                              (dict(receiver, node="!00000004"), h.BLOCKED),
                              (dict(receiver, target=dict(target, transport="ble")), h.BLOCKED),
                              (dict(receiver, target=dict(target, address="other")), h.BLOCKED)]:
            with self.subTest(value=value), patch("preflight.run", side_effect=[
                    "inet 127.0.0.1", json.dumps({"receiver": value}) + "\n200"]):
                self.assertEqual(h.probe(lambda: h.dashboard(CONFIG))[0], status)

    def test_tracking_requires_ready_handheld_not_saved_name(self):
        def node(text, kind="TextView"):
            return f'<node package="{h.ANDROID}" class="android.widget.{kind}" enabled="true" text="{text}"/>'

        begin = f'<hierarchy><node package="{h.ANDROID}">' + node("Handheld receiver")
        end = node("Saved · !10000002", "Button") + "</node></hierarchy>"
        identity = node("Old name · !10000002&#10;firmware")
        stop = node("Disconnect", "Button")
        live = begin + node("Connected") + identity + stop + end
        for raw, expected in [
                (live, h.PASS), (live.replace("Connected", "Connected • 50 records"), h.PASS),
                (live.replace("!10000002", "!10000004", 1), h.FAIL),
                (live.replace("!10000002", "!00000000", 1), h.BLOCKED),
                (live.replace(identity, ""), h.BLOCKED), (live.replace(identity, identity * 2), h.BLOCKED),
                (live.replace(stop, ""), h.BLOCKED), (live.replace("Disconnect", "Cancel"), h.BLOCKED),
                (begin + node("Disconnected") + end, h.BLOCKED),
                (live.replace(h.ANDROID, "other"), h.BLOCKED), (live[:-4], h.BLOCKED),
                (live + live, h.BLOCKED), ("<broken></hierarchy>", h.BLOCKED)]:
            status, detail = h.probe(lambda: h.tablet_screen(raw, CONFIG["berry_node"]))
            self.assertEqual(status, expected)
            self.assertNotIn("!100", detail)

    def test_foreground_required_before_dump(self):
        with patch("preflight.run", return_value="mCurrentFocus=other") as run:
            self.assertEqual(h.probe(lambda: h.tablet_sync(CONFIG))[0], h.BLOCKED)
            self.assertEqual(run.call_count, 1)

    def test_sync_requires_active_subscription(self):
        target = dict(transport="wifi", address=CONFIG["sarn_host"], port=4403)
        live = dict(connected=True, switching=False, generation="a"*24, status="Connected",
                    node=CONFIG["sarn_node"], target=target)
        for change, expected in [({}, h.PASS), (dict(switching=True), h.BLOCKED),
                                 (dict(status="Connecting"), h.BLOCKED), (dict(generation=None), h.BLOCKED),
                                 (dict(connected=False), h.BLOCKED), (dict(node="!10000004"), h.FAIL),
                                 (dict(target=dict(target, port=4404)), h.BLOCKED)]:
            body = json.dumps({"receiver": dict(live, **change)}) + "\n200"
            with patch("preflight.run", side_effect=["inet 127.0.0.1", body]):
                self.assertEqual(h.probe(lambda: h.dashboard(CONFIG, True))[0], expected)

    def test_sync_inventories_do_not_prove_iphone_or_backend(self):
        with patch.object(Path, "is_file", return_value=True), patch.object(Path, "stat") as stat, \
                patch.object(Path, "read_text", return_value=json.dumps(CONFIG)), \
                patch("preflight.platform.system", return_value="Darwin"), \
                patch("preflight.checkout", return_value=(h.PASS, "a"*40)), \
                patch("preflight.source_build", return_value=("1.0.0", "1")), \
                patch("preflight.android", return_value=("1.0.0", "1")), \
                patch("preflight.ios", return_value=("1.0.0", "1")), \
                patch("preflight.read_state", return_value={"receiver": {}, "profiles": {}}), \
                patch("bench_server.verify", side_effect=ValueError), patch("preflight.dashboard", return_value=(h.PASS, "ready")), \
                patch("preflight.tablet_sync", return_value=(h.PASS, "ready")) as tablet:
            stat.return_value.st_size = 256
            rows = h.evaluate(Path("example"), True)
            tablet.assert_called_once()
            self.assertEqual({r["check"] for r in rows if r["status"] == h.BLOCKED},
                             {"iOS BLE TIFF", "backend build"})
            self.assertEqual(h.outcome(rows), (h.BLOCKED, 2))
            with patch("preflight.android", return_value=("0.9.0", "1")):
                rows = h.evaluate(Path("example"), True)
                tablet.assert_called_once()
                self.assertIn(("Android BLE Berry", h.SKIP), [(r["check"], r["status"]) for r in rows])

    def test_saved_retry_only(self):
        raw = (f'<hierarchy><node package="{h.ANDROID}"><node package="{h.ANDROID}" text="Handheld receiver"/>'
               f'<node package="{h.ANDROID}" text="Disconnected"/><node package="{h.ANDROID}" '
               'class="android.widget.Button" enabled="true" clickable="true" text="Retry" '
               'bounds="[10,20][30,60]"/></node></hierarchy>')
        self.assertEqual(mobile.retry_target(raw), ("20", "40"))
        for bad in [raw.replace("true", "false"), raw.replace("Retry", "Scan for receivers"),
                    raw.replace("Disconnected", "Connecting"), raw.replace(h.ANDROID, "other")]:
            with patch("preflight.foreground"), patch("preflight.screen", return_value=bad), patch("preflight.run") as tap:
                self.assertEqual(h.probe(lambda: mobile.retry(CONFIG))[0], h.BLOCKED)
                tap.assert_not_called()
        with patch("preflight.foreground"), patch("preflight.screen", side_effect=[raw, raw, raw]), \
                patch("preflight.run") as tap, patch("mobile.time.sleep"):
            self.assertEqual(h.probe(lambda: mobile.retry(CONFIG))[0], h.BLOCKED)
            tap.assert_called_once_with("adb", "-s", "sample", "shell", "input", "tap", "20", "40")

    def test_signed_observation_needs_matching_live_peer(self):
        node = CONFIG["tiff_node"]
        log = "H02_LIVE_" + hashlib.sha256(node.encode()).hexdigest()
        self.assertEqual(mobile.verdict(mobile.xcproof.Observation("testLivePeer", log), node)[0], h.PASS)
        self.assertEqual(mobile.verdict(mobile.xcproof.Observation("testLivePeer", log), CONFIG["berry_node"])[0], h.FAIL)
        for bad in ["", log + "\n" + log, log.replace("H02_LIVE", "other"), log[:-1]]:
            status, detail = h.probe(lambda: mobile.verdict(mobile.xcproof.Observation("testLivePeer", bad), node))
            self.assertEqual(status, h.BLOCKED)
            self.assertNotIn(node, detail)
            self.assertNotIn("H02_LIVE", detail)

    def test_listener_identity_rejects_stale_or_modified_receipt(self):
        live = dict(pid=123, start="now", executable="/example/python")
        source = bench.digest({"main.py": b"correct"})
        record = dict(process=live, digest=source, revision="a"*40, port=8000)
        self.assertEqual(bench.validate(record, live, source, 8000), "a"*40)
        for change in [dict(process=dict(live, pid=124)), dict(process=dict(live, start="before")),
                       dict(process=dict(live, executable="other")), dict(port=8001),
                       dict(digest=bench.digest({"main.py": b"changed"})), dict(revision="invalid")]:
            with self.assertRaises(ValueError):
                bench.validate(dict(record, **change), live, source, 8000)
        with patch("bench_server.listener", return_value=123), patch("bench_server.command", return_value=""):
            with self.assertRaises(ValueError):
                bench.verify(8000)

    def test_invalid_config_and_missing_device(self):
        self.assertEqual(h.probe(lambda: h.mapping({}))[0], h.BLOCKED)
        self.assertEqual(h.probe(lambda: h.mapping(dict(CONFIG, tiff_node="!ffffffff")))[0], h.BLOCKED)
        with patch("preflight.run", return_value='{"info":{"outcome":"success"},"result":{"devices":[]}}'):
            self.assertEqual(h.probe(lambda: h.ios(DEVICE))[0], h.BLOCKED)
        with patch("preflight.run", return_value='{"info":{"outcome":"failure"}}'):
            self.assertEqual(h.probe(lambda: h.ios(DEVICE))[0], h.BLOCKED)

    def test_no_false_green_or_private_output(self):
        with patch("preflight.run", return_value="SYNTHETIC_RAW_MARKER"), \
                patch("platform.system", return_value="Darwin"), \
                patch.object(Path, "read_text", return_value=json.dumps(CONFIG)), \
                patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "stat") as stat:
            stat.return_value.st_size = 100
            rows = h.evaluate(Path("unused"))
            self.assertEqual(h.outcome(rows, sync=False), (h.BLOCKED, 2))
            self.assertNotIn("SYNTHETIC_RAW_MARKER", json.dumps(rows))
            self.assertNotIn(DEVICE, json.dumps(rows))
        complete = [dict(r, status=h.PASS) if r["required"] else r for r in rows]
        self.assertEqual(h.outcome(complete, sync=False), (h.PASS, 0))
        for status in (h.SKIP, h.NA, h.BLOCKED, "unknown"):
            self.assertEqual(h.outcome([dict(complete[0], status=status)] + complete[1:], sync=False), (h.BLOCKED, 2))
        self.assertEqual(h.outcome(complete[1:], sync=False), (h.BLOCKED, 2))
        self.assertEqual(h.mapping(dict(CONFIG, berry_node=CONFIG["tiff_node"]))[0], h.FAIL)
        self.assertEqual(h.outcome([dict(complete[0], status=h.FAIL)] + complete[1:], sync=False), (h.FAIL, 1))


if __name__ == "__main__":
    unittest.main()
