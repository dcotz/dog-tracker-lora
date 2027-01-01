"""Fictional HIL scheduling, evidence and report controls. No device calls."""
import json
from pathlib import Path
import tempfile
from private_paths import work
import unittest
from unittest.mock import patch

import suite as s
from suite import h

SHA = "a" * 40


def evidence(name, args):
    return [dict(check=k, required=True, status=h.PASS, detail=SHA if k == "checkout" else "private")
            for k in sorted(s.inventory(name, args))]


def green(group, args, write):
    for name in (s.observe.KINDS if group[0] in s.observe.KINDS else group):
        write(name, evidence(name, args), h.PASS, 0)
    return 0


class Suite(unittest.TestCase):
    def test_h01_offline_receiver_and_verified_backend(self):
        from controls import CONFIG
        with tempfile.TemporaryDirectory(dir=work()) as folder:
            path = Path(folder) / "mapping.json"
            path.write_text(json.dumps(CONFIG))
            with patch("preflight.platform.system", return_value="Darwin"), \
                    patch.object(h, "checkout", return_value=(h.PASS, SHA)), \
                    patch.object(h, "source_build", return_value=("1.0.0", "1")), \
                    patch.object(h, "android", return_value=("1.0.0", "1")), \
                    patch.object(h, "ios", return_value=("1.0.0", "1")), \
                    patch.object(h, "read_state", return_value={"receiver": {"connected": False}, "profiles": {}}) as api, \
                    patch("bench_server.verify", return_value=SHA) as verify, \
                    patch.object(h, "tablet_sync") as tablet, patch("mobile.iphone") as phone:
                rows = h.evaluate(path)
                self.assertEqual(h.outcome(rows, sync=False), (h.PASS, 0))
                self.assertEqual(h.outcome(rows, sync=True), (h.BLOCKED, 2))
                self.assertFalse(h.LIVE.intersection(r["check"] for r in rows))
                tablet.assert_not_called()
                phone.assert_not_called()
                verify.side_effect = ValueError
                self.assertEqual(h.outcome(h.evaluate(path), sync=False), (h.BLOCKED, 2))
                verify.side_effect = None
                api.return_value = {}
                self.assertEqual(h.outcome(h.evaluate(path), sync=False), (h.BLOCKED, 2))

    def test_shared_preflight_scores_inventory_and_live_independently(self):
        args = s.options(["H01", "H02"])
        for check in h.LIVE:
            for status in (h.FAIL, h.BLOCKED, h.PASS):
                rows = evidence("H02", args)
                next(r for r in rows if r["check"] == check)["status"] = status
                with patch.object(h, "evaluate", return_value=rows) as evaluate:
                    results = s.run(args, SHA)
                evaluate.assert_called_once()
                self.assertEqual(results["H01"]["status"], h.PASS)
                self.assertEqual(set(results["H01"]["checks"]), h.INVENTORY)
                self.assertEqual(results["H02"]["status"], status)
                self.assertEqual(s.overall(args.cases, results), status)

    def test_default_no_actions_or_duplicate_work(self):
        calls = []
        def record(group, args, write):
            calls.append(group)
            self.assertFalse(args.handoff or args.signed_ios)
            return green(group, args, write)
        result = s.run(s.options([]), SHA, record)
        self.assertEqual(calls, [["H01", "H02"], ["H03", "H04"], ["H08"]])
        self.assertEqual(s.overall(s.CASES, result), h.BLOCKED)
        self.assertNotIn("private", json.dumps(result))

    def test_selected_scope_deduplicated(self):
        args = s.options(["H04", "H04"])
        result = s.run(args, SHA, green)
        self.assertEqual(s.overall(args.cases, result), h.PASS)
        self.assertEqual(result["H03"]["status"], h.SKIP)
        self.assertEqual(s.overall(s.CASES, result), h.BLOCKED)

    def test_early_block_and_failure_precedence(self):
        results = {key: {"status": h.PASS} for key in s.CASES}
        self.assertEqual(s.overall(s.CASES, results), h.PASS)
        del results["H01"]
        self.assertEqual(s.overall(s.CASES, results), h.BLOCKED)
        results["H01"] = {"status": h.BLOCKED}
        self.assertEqual(s.overall(s.CASES, results), h.BLOCKED)
        results["H04"] = {"status": h.FAIL}
        self.assertEqual(s.overall(s.CASES, results), h.FAIL)

    def test_missing_malformed_or_misbound(self):
        for change in (lambda rows: rows.pop(), lambda rows: rows.append(rows[0]),
                       lambda rows: rows[0].update(required=False),
                       lambda rows: rows[0].update(status=h.SKIP),
                       lambda rows: rows[0].update(check="private"),
                       lambda rows: rows[0].clear(),
                       lambda rows: next(r for r in rows if r["check"]=="checkout").update(detail="b"*40)):
            def bad(group, args, write):
                rows = evidence("H08", args)
                change(rows)
                return write("H08", rows, h.PASS, 0)
            self.assertEqual(s.run(s.options(["H08"]), SHA, bad)["H08"]["status"], h.BLOCKED)

    def test_lost_report_or_mismatched_exit(self):
        for runner in (lambda *a: 0, lambda *a: green(*a) + 1):
            self.assertEqual(s.run(s.options(["H01"]), SHA, runner)["H01"]["status"], h.BLOCKED)

    def test_restoration_failure_stops_following_actions(self):
        def failed(group, args, write):
            self.assertEqual(group, ["H06"])
            rows = evidence("H06", args)
            next(r for r in rows if r["check"].endswith("restoration"))["status"] = h.FAIL
            return write("H06", rows, h.FAIL, 1)
        with patch.object(s.sys.stdin, "isatty", return_value=True), patch.object(s.sys.stdout, "isatty", return_value=True):
            results = s.run(s.options(["H06","H07","H08","--target","dashboard","--handoff"]), SHA, failed)
        self.assertEqual(results["H06"]["status"], h.FAIL)
        self.assertEqual(results["H07"]["status"], h.SKIP)
        self.assertEqual(results["H08"]["status"], h.SKIP)

    def test_paired_window_independent_outcomes(self):
        def pair(group, args, write):
            for name in s.observe.KINDS:
                rows = evidence(name, args)
                if name == "H03":
                    rows[0]["status"] = h.BLOCKED
                    write(name, rows, h.BLOCKED, 2)
                else:
                    write(name, rows, h.PASS, 0)
            return 2
        result = s.run(s.options(["H03","H04"]), SHA, pair)
        self.assertEqual([result[c]["status"] for c in ("H03","H04")], [h.BLOCKED,h.PASS])

    @patch.object(s.report_paths, "guard", new=lambda *args: None)
    def test_blocked_guidance_and_redaction_in_both_reports(self):
        secret = "arbitrary payload !12345678 48.123456,12.345678"
        timeout = "XCTest automation timed out; unlock and check Settings > Developer > Enable UI Automation"

        def blocked(group, args, write):
            rows = evidence("H02", args)
            for row in rows:
                row["detail"] = SHA if row["check"] == "checkout" else secret
                if row["check"] == "iOS BLE TIFF":
                    row.update(status=h.BLOCKED, detail=timeout)
                if row["check"] == "Android USB":
                    row.update(status=h.BLOCKED, detail=timeout + secret)
            return write("H02", rows, h.BLOCKED, 2)

        with tempfile.TemporaryDirectory(dir=work()) as directory, patch.object(h, "ROOT", Path(directory).resolve()), \
                patch.object(h, "checkout", return_value=(h.PASS, SHA)), \
                patch.object(h, "mapping", return_value=(h.PASS, secret)), patch.object(s, "invoke", blocked):
            config = Path(directory)/"fake.json"
            config.write_text("{}")
            with patch.object(s, "options", return_value=s.argparse.Namespace(
                    cases=["H02"], config=config, auto_tabs=True, target=None, source=None)):
                self.assertEqual(s.main([]), 2)
            files = list(Path(directory).rglob("report.*"))
            self.assertEqual(len(files), 4)
            for path in files:
                text = path.read_text()
                self.assertIn("Enable UI Automation", text)
                self.assertIn("wired ADB", text)
                for value in secret.split():
                    self.assertNotIn(value, text)
                if path.suffix == ".json":
                    data = json.loads(text)
                    case = data["cases"]["H02"] if "cases" in data else data
                    self.assertEqual(set(case["checks"]), s.SYNC)
                    self.assertEqual(set(case["reasons"]), s.SYNC)
                    self.assertEqual(case["status"], h.BLOCKED)

    @patch.object(s.report_paths, "guard", new=lambda *args: None)
    def test_report_failure_and_isolation(self):
        with tempfile.TemporaryDirectory(dir=work()) as directory, patch.object(h,"ROOT",Path(directory).resolve()), \
                patch.object(h,"checkout",return_value=(h.BLOCKED,"private")):
            for _ in range(2):
                self.assertEqual(s.main(["H01"]), 2)
            reports = list(Path(directory).glob("test-reports/hardware/*/report.json"))
            self.assertEqual(len(reports),2)
            self.assertFalse(any("private" in p.read_text() for p in reports))
            with patch.object(s.report_paths,"save",side_effect=OSError):
                self.assertEqual(s.main(["H01"]),3)


if __name__ == "__main__":
    unittest.main()
