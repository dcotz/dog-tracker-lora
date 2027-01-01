"""Fictional discovery and startup controls. No attached devices or real service."""
from contextlib import ExitStack
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, Mock

import private_paths
import bench_setup as b
from controls import CONFIG


class Setup(unittest.TestCase):
    def test_only_wired_paired_iphones(self):
        uid = "12345678-0000-0000-0000-123456789012"
        device = dict(identifier=uid, hardwareProperties={"marketingName": "iPhone SE"},
                      connectionProperties=dict(transportType="wired", pairingState="paired"))
        for key, value in (("transportType", "localNetwork"), ("pairingState", "unpaired")):
            other = dict(device, connectionProperties={**device["connectionProperties"], key: value})
            with patch.object(b.h, "core_device", return_value={"devices": [other]}):
                self.assertEqual(b.iphones(), {})
        with patch.object(b.h, "core_device", return_value={"devices": [device]}):
            self.assertEqual(list(b.iphones().values()), [uid])

    def test_exclude_unauthorised_and_network_adb(self):
        with patch.object(b.h, "run", return_value=(
                "abc device usb:1 model:SM-T580\nx offline usb:2\ny unauthorized usb:3\nz device transport_id:5")):
            self.assertEqual(list(b.tablets().values()), ["abc"])

    def test_wifi_discovery_only(self):
        with patch("radio.wifi.discover", return_value=[("192.168.1.1", 4404, "demo")]):
            self.assertEqual(list(b.radios().values()), [("192.168.1.1", 4404)])

    def test_local_ipv4(self):
        with patch.object(b.h, "run", return_value="inet 127.0.0.1 inet 8.8.8.8 inet 192.168.1.2"):
            self.assertEqual(set(b.addresses()), {"127.0.0.1", "192.168.1.2"})

    def test_start_or_reuse_with_verified_peer(self):
        with tempfile.TemporaryDirectory(dir=private_paths.work()) as folder, ExitStack() as stack:
            root = Path(folder)
            stack.enter_context(patch.object(b.bench, "DATA", root))
            (root/"h01.json").write_text(json.dumps(CONFIG))
            db = sqlite3.connect(root/"dashboard.sqlite3")
            db.execute("CREATE TABLE receiver(id, settings)")
            db.execute("INSERT INTO receiver VALUES(1,?)", (json.dumps(dict(
                transport="wifi", address=CONFIG["sarn_host"], port=CONFIG["sarn_port"])),))
            db.commit()
            db.close()
            def fake(target, name, value=None):
                return stack.enter_context(patch.object(target, name, return_value=value))
            fake(b.h, "checkout", ("PASS", "a"*40))
            free = fake(b.lifecycle.Bench, "absent", True)
            launch = fake(b.handoff, "resume")
            fake(b.bench, "verify", "a"*40)
            fake(b.bench, "listener", 123)
            fake(b.bench, "command", b.sys.executable+" -IB example")
            peer = fake(b.h, "dashboard", ("PASS", "ok"))
            fake(b.lifecycle, "ownership")
            fake(b.toolkit, "socket_check")
            self.assertFalse(b.start(dict(CONFIG, sarn_port=1), Mock())[0])
            launch.assert_not_called()
            self.assertTrue(b.start(CONFIG, Mock())[0])
            free.return_value = False
            self.assertTrue(b.start(CONFIG, Mock())[0])
            peer.return_value = ("FAIL", "wrong")
            with self.assertRaises(b.h.Missing):
                b.start(CONFIG, Mock())
            launch.assert_called_once()


if __name__ == "__main__":
    unittest.main()
