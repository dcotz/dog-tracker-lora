"""Temporary-directory controls only. Never read real mappings or contact the bench."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime, timedelta
import io
import json
from pathlib import Path
import tempfile
from private_paths import work
from threading import Barrier
import unittest
from unittest.mock import patch

import preflight as h
import report_paths
import suite


class Reports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=work())
        self.addCleanup(temp.cleanup)
        guard = patch.object(report_paths, "guard")  # Git boundary tested in private_controls.
        guard.start()
        self.addCleanup(guard.stop)
        self.root = Path(temp.name).resolve()
        self.parent = self.root / "test-reports/hardware"
        self.now = datetime.fromisoformat("2026-12-31T23:59:59+02:00")

    def reserve(self):
        return report_paths.reserve(self.root, clock=lambda: self.now)

    def test_local_midnight_not_utc(self):
        first = self.reserve()
        self.now += timedelta(seconds=1)
        second = self.reserve()
        self.assertEqual(first.folder.name, "2026-12-31_run-001")
        self.assertEqual(second.folder.name, "2027-01-01_run-001")
        self.assertEqual(second.metadata["started_utc"], "2026-12-31T22:00:00+00:00")
        self.assertEqual(second.metadata["started_local"], self.now.isoformat())
        self.assertTrue(second.metadata["timezone"])

    def test_legacy_holes_interruptions_and_large_numbers(self):
        self.parent.mkdir(parents=True)
        for name in ("suite-old", "20261231T235959Z", "2026-12-31_run-999"):
            (self.parent/name).mkdir()
            (self.parent/name/"report.txt").write_text("old")
        self.assertEqual(self.reserve().folder.name, "2026-12-31_run-1000")
        self.assertEqual(self.reserve().folder.name, "2026-12-31_run-1001")
        self.assertEqual([p.read_text() for p in self.parent.glob("*/report.txt")], ["old"]*3)

    def test_concurrent_collision(self):
        # All contenders see the same initial listing, forcing mkdir collisions.
        gate = Barrier(8)
        original = Path.iterdir
        def simultaneous(parent):
            entries = list(original(parent))
            gate.wait(timeout=10)
            return iter(entries)
        def contender(number):
            folder = self.reserve().folder
            (folder/"owner").write_text(str(number))
            return folder
        with patch.object(Path, "iterdir", simultaneous), ThreadPoolExecutor(max_workers=8) as pool:
            folders = list(pool.map(contender, range(8)))
        self.assertEqual(sorted(p.name for p in folders),
                         [f"2026-12-31_run-{n:03d}" for n in range(1, 9)])
        self.assertEqual([int((p/"owner").read_text()) for p in folders], list(range(8)))

    def test_mixed_invocations_and_integrity(self):
        rows = [dict(check="checkout", status=h.PASS, detail="a"*40, required=True)]
        with patch.object(h, "ROOT", self.root), redirect_stdout(io.StringIO()), \
                patch.object(h, "checkout", return_value=(h.BLOCKED, "private")), \
                patch.object(report_paths, "reserve", wraps=report_paths.reserve) as allocate:
            single = h.new_writer()
            self.assertEqual(single("H08", rows, h.FAIL, 1), 1)
            paired = h.new_writer(paired=True)
            for case in ("H03", "H04"):
                self.assertEqual(paired(case, rows, h.BLOCKED, 2), 2)
            self.assertEqual(suite.main(["H01", "H07"]), 2)
            self.assertEqual(allocate.call_count, 3)
        one, two, three = sorted(self.parent.iterdir())
        self.assertEqual(json.loads((one/"report.json").read_text())["exit_code"], 1)
        self.assertEqual({p.name for p in two.iterdir()}, {"H03", "H04"})
        summary = json.loads((three/"report.json").read_text())
        self.assertEqual(summary["status"], h.BLOCKED)
        self.assertEqual(summary["cases"]["H02"]["status"], h.SKIP)
        self.assertFalse((three/"H02").exists())
        for case in ("H01", "H07"):
            item = json.loads((three/case/"report.json").read_text())
            self.assertEqual(item["status"], summary["cases"][case]["status"])
            self.assertEqual(item["run"], three.name)
            self.assertEqual(item["started_local"], summary["started_local"])
            self.assertNotIn("private", (three/case/"report.txt").read_text())

    def test_no_overwrite(self):
        run = self.reserve()
        existing = run.folder / "report.txt"
        existing.write_text("keep")
        rows = [dict(check="checkout", status=h.BLOCKED, detail="blocked")]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(h.write_report("H01", rows, h.BLOCKED, 2, run=run), 3)
        self.assertEqual(existing.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
