"""Synthetic H01 controls. No subprocess, device, network or application access."""
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import preflight as h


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
            self.assertEqual(h.outcome(rows), (h.BLOCKED, 2))
            self.assertNotIn("SYNTHETIC_RAW_MARKER", json.dumps(rows))
            self.assertNotIn(DEVICE, json.dumps(rows))
        complete = [dict(r, status=h.PASS) if r["required"] else r for r in rows]
        self.assertEqual(h.outcome(complete), (h.PASS, 0))
        for status in (h.SKIP, h.NA, h.BLOCKED, "unknown"):
            self.assertEqual(h.outcome([dict(complete[0], status=status)] + complete[1:]), (h.BLOCKED, 2))
        self.assertEqual(h.outcome(complete[1:]), (h.BLOCKED, 2))
        self.assertEqual(h.mapping(dict(CONFIG, berry_node=CONFIG["tiff_node"]))[0], h.FAIL)
        self.assertEqual(h.outcome([dict(complete[0], status=h.FAIL)] + complete[1:]), (h.FAIL, 1))


if __name__ == "__main__":
    unittest.main()
