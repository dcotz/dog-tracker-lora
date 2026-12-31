"""Fictional H08 controls. No network or production storage."""
from datetime import datetime, timezone
from pathlib import Path
from queue import Queue
import tempfile
from private_paths import work
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import toolkit as t

NODE = "!00000013"


class Toolkit(unittest.TestCase):
    def test_real_recorder_filters_and_closes(self):
        events = Queue()
        radio = Mock(ready=True, progress=float("inf"), port="synthetic")
        radio.directory.return_value = {}
        radio.subscribe.return_value.events = events

        def send(*args):
            if events.empty() and not getattr(send, "done", False):
                send.done = True
                for extra in ({}, {}, {"viaMqtt": True, "id": 3}, {"id": 0},
                              {"fromId": "!00000014"}, {"decoded": {"portnum": "TELEMETRY_APP"}},
                              {"id": 4}):
                    packet = dict(fromId=NODE, id=2, decoded=dict(portnum="POSITION_APP",
                                  position=dict(latitude=3.0, longitude=4.0)))
                    packet.update(extra)
                    events.put((time.monotonic(), datetime.now(timezone.utc), packet))
            return True

        with tempfile.TemporaryDirectory(dir=work()) as directory:
            path = Path(directory) / "out.csv"
            b = SimpleNamespace(config={"tiff_node": NODE}, seconds=1)
            # Inject events just after capture begins, using the real recorder's stop poll.
            stop = t.logger.CaptureStop
            class Feed(stop):
                def is_set(self):
                    if path.exists():
                        send()
                    return False
            with patch.object(t.logger, "DATA_DIR", path.parent), patch.object(t.logger, "CaptureStop", Feed), patch.object(t.life, "owners", return_value=set()):
                self.assertEqual(t.capture(b, path, radio), 2)
            radio.unsubscribe.assert_called_once()
            self.assertEqual(len(path.read_bytes().splitlines()), 3)

    def test_csv_negative_controls(self):
        stamp = "2025-01-01T00:00:00.000+00:00"
        sample = (stamp, "1", "2", *["NA"] * 6)
        header = ",".join(t.logger.FIELDS) + "\r\n"
        row = ",".join((stamp, "NA", NODE, "1", *sample[1:])) + "\r\n"
        with tempfile.TemporaryDirectory(dir=work()) as directory:
            path = Path(directory) / "out.csv"
            for text in ("", header, header + row[:-1], header + row * 2, header + row.replace(NODE, "x"),
                         header + row.replace(",1,2,", ",99,2,"), header + row[:-8] + "\r\n"):
                path.write_bytes(text.encode())
                with self.assertRaises(t.life.Contradiction):
                    t.validate(path, NODE, {1: sample}, 0, 2e9)
            path.write_bytes(header.encode())
            with self.assertRaises(t.h.Missing):
                t.validate(path, NODE, {}, 0, 2e9)

    def test_missing_or_overlapping_owner(self):
        for lines in ("", "p3\nf5\nf6", "p3\nf5\np4\nf6"):
            with patch.object(t.bench, "command", return_value=lines):
                with self.assertRaises(t.life.Contradiction):
                    t.socket_check(dict(sarn_host="example", sarn_port=1), 7)

    def test_no_release_without_baseline(self):
        b = Mock()
        b.session.side_effect = t.h.Missing("absent")
        with patch.object(t.life, "prompt") as prompt, patch.object(t, "bounded") as runner:
            with self.assertRaises(t.h.Missing):
                t.execute(b, True, {})
            prompt.assert_not_called()
            runner.assert_not_called()

    def test_interruption_and_failed_restoration(self):
        b = Mock()
        b.session.return_value = (12, 1)
        rows = {}
        with patch.object(t, "binding", return_value=("local",)), patch.object(t, "socket_check"), \
                patch.object(t.life, "prompt"), patch.object(t, "bounded", side_effect=KeyboardInterrupt), \
                patch.object(t, "restore", side_effect=t.life.Contradiction("changed")) as restore, \
                patch.object(t.sys.stdin, "isatty", return_value=True), \
                patch.object(t.sys.stdout, "isatty", return_value=True), \
                patch.dict("sys.modules", {"meshtastic": Mock(), "meshtastic.tcp_interface": Mock()}):
            with self.assertRaises(KeyboardInterrupt):
                t.execute(b, True, rows)
            restore.assert_called_once()
            self.assertEqual(rows["restoration"][0], t.h.FAIL)


if __name__ == "__main__":
    unittest.main()
