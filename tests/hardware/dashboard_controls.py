"""Fictional launcher controls. No GUI, credentials or hardware required."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dashboard as ui
import hil_progress
from controls import CONFIG


class DashboardControls(unittest.TestCase):
    def test_every_button_routes_to_the_existing_runner(self):
        for cases in [(k,) for k in ui.NAMES] + [tuple(ui.NAMES), ui.suite.CASES[:4]]:
            with self.subTest(cases=cases):
                args = ui.flags(cases, 120, "both", False, Path("example.json"))
                parsed = ui.suite.options(args)
                self.assertEqual(parsed.cases, list(cases))
                self.assertEqual(parsed.automatic, bool(set(cases).intersection(ui.RISKS)))
                self.assertEqual(parsed.handoff, "H08" in cases)
                self.assertEqual(parsed.source == "dashboard", "H05" in cases)
                self.assertFalse(parsed.connect_saved)

    def test_require_plan_and_valid_target(self):
        for cases in [(), ("H05",), ("H07",), ("H09",)]:
            with self.assertRaises(ValueError):
                ui.flags(cases, 60, "invalid", True)

    def test_mapping_rejects_duplicate_and_remote_dashboard(self):
        values = {k: str(v) for k, v in CONFIG.items()}
        for host in ("127.0.0.1", "192.168.0.5"):
            sample = dict(values, host=host, sarn_host="192.168.0.3")
            self.assertEqual(ui.validate(sample)["host"], host)
            for change in (
                dict(host="8.8.8.8"),
                dict(port="0"),
                dict(tiff_node=sample["berry_node"]),
            ):
                with self.assertRaises(ValueError):
                    ui.validate(dict(sample, **change))

    def test_private_plan_is_unique_and_public_rejected(self):
        slots = dict.fromkeys(ui.suite.messages.ROLES, 2)
        self.assertNotEqual(
            ui.make_plan("Fiction", slots)["case"], ui.make_plan("Fiction", slots)["case"]
        )
        with self.assertRaises(ui.h.Missing):
            ui.make_plan("LongFast", slots)

    def test_stale_report_or_contradictory_exit_never_pass(self):
        with tempfile.TemporaryDirectory(dir=ui.private_paths.work()) as d, patch(
            "report_paths.guard"
        ):
            folder = Path(d)
            rows = {k: dict(status="NOT RUN") for k in ui.NAMES}
            rows["H02"] = dict(status="PASS", checks=dict.fromkeys(ui.suite.SYNC, "PASS"))
            data = dict(
                cases=rows, selected=["H02"], checkout_sha="a" * 40, exit_code=0, status="PASS"
            )
            (folder / "report.json").write_text(json.dumps(data))
            self.assertEqual(ui.verified_report(folder, ["H02"], 0, "a" * 40), data)
            for cases, code, sha in [
                (["H01"], 0, "a" * 40),
                (["H02"], 2, "a" * 40),
                (["H02"], 0, "b" * 40),
            ]:
                with self.assertRaises(ValueError):
                    ui.verified_report(folder, cases, code, sha)

            rows["H02"]["checks"].pop("backend build")
            (folder / "report.json").write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                ui.verified_report(folder, ["H02"], 0, "a" * 40)

    def test_lost_viewer_does_not_interrupt_cleanup(self):
        with patch.object(hil_progress, "sink", side_effect=BrokenPipeError):
            hil_progress.emit("restoring")


if __name__ == "__main__":
    unittest.main()
