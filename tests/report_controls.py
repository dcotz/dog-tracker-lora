"""Negative controls for the report gate. No application or device is started."""

import json
from pathlib import Path
import sys
import unittest
import subprocess
import tempfile
import zipfile
from unittest.mock import Mock, patch
import os

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import candidate
from scripts.verification import ci_scope, verify

sys.path.insert(0, str(Path(__file__).resolve().parent / "ios"))
from run import simulator_list
sys.path.insert(0, str(Path(__file__).resolve().parent / "android"))
from preflight import resolve


class EvidenceChecks(unittest.TestCase):
    def setUp(self):
        self.suite = "ios"
        self.names = verify.inventory(self.suite)
        self.report = dict(commit="expected", result="PASS", inventory=self.names,
                           passed=len(self.names), skipped=0, failed=0)

    def test_exact_inventory(self):
        self.assertEqual(verify.validate(self.suite, self.report, "expected"), len(self.names))
        # Keep the same count while replacing a method with a duplicate.
        self.report["inventory"] = self.names[:-1] + self.names[:1]
        with self.assertRaises(ValueError):
            verify.validate(self.suite, self.report, "expected")

    def test_skip_and_wrong_commit(self):
        with self.assertRaises(ValueError):
            verify.validate(self.suite, self.report, "other")
        self.report["skipped"] = 1
        with self.assertRaises(ValueError):
            verify.validate(self.suite, self.report, "expected")

    def test_no_green_from_missing_or_failed_job(self):
        proof = dict(commit="expected", suite=self.suite, path="example", count=len(self.names))
        for result in ["skipped", "cancelled", "failure"]:
            job = dict(result=result, outputs=dict(proof=json.dumps(proof)))
            rows = verify.collect([self.suite], "expected", {self.suite: job})
            self.assertEqual(rows[0]["status"], "FAIL")
        for jobs in [{}, {self.suite: dict(result="success", outputs={})}]:
            self.assertEqual(verify.collect([self.suite], "expected", jobs)[0]["status"], "FAIL")

    def test_survivor_blocks_pass(self):
        rows = [dict(id="baseline", status="PASS")]
        rows.extend(dict(id=name, status="DETECTED") for name in verify.inventory("android_audit"))
        report = dict(runs=rows, inventory=verify.inventory("android"), commit="expected")
        for outcome in ["SURVIVED", "INVALID"]:
            rows[-1]["status"] = outcome
            with self.assertRaises(ValueError):
                verify.validate("android_audit", report, "expected")


class CandidateChecks(unittest.TestCase):
    def setUp(self):
        self.live = dict(pr=7, base="base", head="feature", merge="merge", tree="tree")
        self.receipt = dict(self.live, run=88, attempt=1)
        self.run_info = dict(id=88, run_attempt=1, head_sha="feature", event="pull_request",
                             status="completed", conclusion="success", path=candidate.WORKFLOW)
        rows = []
        for name in verify.NORMAL:
            count = len(verify.inventory(name))
            rows.append(dict(suite=name, count=count, expected=count, status="PASS", path="proof"))
        rows.extend(dict(suite=name, status="NOT REQUESTED") for name in verify.AUDITS)
        suites, reason = ci_scope.select("candidate", ["scripts/verification/verify.py"])
        self.report = dict(result="PASS", commit="merge", tree="clean", scope="ci", suites=rows,
                           selection=dict(mode="candidate", paths=["scripts/verification/verify.py"], commit="merge",
                                          suites=suites, reason=reason))

    def test_only_current_pr_and_attempt(self):
        candidate.compare(self.run_info, self.receipt, self.live)
        for key in self.receipt:
            with self.subTest(key=key), self.assertRaises(ValueError):
                candidate.compare(self.run_info, {**self.receipt, key: "stale"}, self.live)
        for change in [dict(conclusion="cancelled"), dict(conclusion="failure"), dict(status="queued"),
                       dict(event="workflow_dispatch"), dict(event="push"), dict(path="fast.yml")]:
            with self.assertRaises(ValueError):
                candidate.compare({**self.run_info, **change}, self.receipt, self.live)

    def test_live_parents_must_match_current_main(self):
        data = {
            "pulls/7": dict(state="open", draft=False, mergeable=True, merge_commit_sha="merge",
                            head=dict(sha="feature"), base=dict(ref="main", sha="base")),
            "git/commits/merge": dict(tree=dict(sha="tree"), parents=[dict(sha="base"), dict(sha="feature")]),
            "commits/main": dict(sha="base"),
        }
        self.assertEqual(candidate.live(7, data.__getitem__), self.live)
        data["commits/main"]["sha"] = "advanced"
        with self.assertRaises(ValueError):
            candidate.live(7, data.__getitem__)

    def test_each_suite_required_even_if_summary_claims_pass(self):
        candidate.check_report(self.report, "merge")
        rows = self.report["suites"]
        for index, row in enumerate(rows):
            for change in [None, dict(status="FAIL"), dict(status="skipped"), dict(status="cancelled"),
                           dict(status="PASS") if row["suite"] in verify.AUDITS else dict(count=0), dict(status="NOT REQUIRED")]:
                replacement = [] if change is None else [{**row, **change}]
                altered = rows[:index] + replacement + rows[index + 1:]
                with self.assertRaises(ValueError):
                    candidate.check_report(dict(self.report, suites=altered), "merge")


class ScopeChecks(unittest.TestCase):
    def test_impact(self):
        for path, expected in [
            ("apps/android/app/build.gradle", "android"), ("tests/android/report.py", "android"),
            ("apps/ios/DogTrackingTests/ChatCompassTests.swift", "ios"), ("tests/ios/run.py", "ios"),
            ("libraries/radio/session.py", "python"), ("apps/web/page.js", "python"),
            ("backend/tracking_service/state.py", "python"), ("apps/desktop/mesh_toolkit.py", "python"),
        ]:
            with self.subTest(path=path):
                self.assertEqual(ci_scope.select("push", [path])[0], [])
                self.assertEqual(ci_scope.select("candidate", [path])[0], [expected])

    def test_independent_changes_do_not_select_unrelated_platforms(self):
        paths = ["apps/android/app/build.gradle", "apps/desktop/mesh_toolkit.py", "README.md"]
        self.assertEqual(ci_scope.select("candidate", paths)[0], ["python", "android"])
        self.assertEqual(ci_scope.select("candidate", paths + ["tests/fixtures/contract.json"])[0], ci_scope.NORMAL)
        self.assertEqual(ci_scope.select("candidate", ["apps/ios/Example.swift", "libraries/radio/usb.py"])[0],
                         ["python", "ios"])

        bench = ["tests/hardware/preflight.py", "tests/hardware/controls.py",
                 "tests/hardware/config.example.json", "tests/hardware/README.md",
                 "README.md", "tests/README.md"]
        for mode in ("candidate", "main", "push"):
            suites, reason = ci_scope.select(mode, bench)
            self.assertEqual(suites, [])
            self.assertIn("HIL only", reason)
        for path, expected in [
            ("apps/android/app/build.gradle", ["android"]),
            ("apps/web/feed.js", ["python"]),
            ("apps/ios/DogTracking/MeshReceiver.swift", ["ios"]),
            ("libraries/radio/session.py", ["python"]),
            ("scripts/verification/ci_scope.py", ci_scope.NORMAL),
            ("tests/report_controls.py", ci_scope.NORMAL),
            (".github/workflows/fast.yml", ci_scope.NORMAL),
            ("tests/fixtures/frames.json", ci_scope.NORMAL),
            ("tests/hardware-other/tool.py", ci_scope.NORMAL),
            ("unknown", ci_scope.NORMAL),
        ]:
            with self.subTest(mixed=path):
                self.assertEqual(ci_scope.select("candidate", bench + [path])[0], expected)
        self.assertEqual(ci_scope.select("manual", bench)[0], ci_scope.NORMAL)
        self.assertEqual(ci_scope.select("manual_with_audits", bench)[0], ci_scope.ALL)

    def check_entry_points(self, root):
        self.assertEqual(verify.ROOT, root)
        self.assertEqual(ci_scope.ROOT, root)
        self.assertEqual(verify.OUTPUT, root / "test-reports")
        self.assertIs(candidate.verify, verify)
        self.assertIs(candidate.ci_scope, ci_scope)
        for script in ("run_tests", "verify", "ci_scope"):
            target = f"scripts/verification/{script}.py"
            self.assertTrue((root / target).is_file())
            self.assertEqual(ci_scope.select("candidate", [target])[0], ci_scope.NORMAL)
        self.assertEqual(verify.COMMANDS["python"][0], "scripts/verification/run_tests.py")
        launchers = {"Run Tests.command": "run_tests", "Run Tests.bat": "run_tests",
                     "Verify All.command": "verify", "Verify Windows.bat": "verify"}
        for filename, script in launchers.items():
            content = (root / filename).read_text().replace("\\", "/")
            self.assertIn(f"scripts/verification/{script}.py", content)

    def test_push_never_requests_an_expensive_suite(self):
        for mode in ("push", "main"):
            for paths in [None, [], ["scripts/verification/ci_scope.py"], ["apps/ios/app.swift"], ["apps/android/app.gradle"],
                          ["tests/fixtures/frames.json"], ["apps/web/map.js"], ["new/tool"]]:
                self.assertEqual(ci_scope.select(mode, paths)[0], [])
        workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
        self.check_entry_points(workflows.parents[1])
        fast = (workflows / "fast.yml").read_text()
        self.assertNotIn("  push:", (workflows / "verification.yml").read_text())
        self.assertIn("python3 scripts/verification/run_tests.py --all", fast)
        for forbidden in ("--dashboard", "macos-", "gradlew", "uses: ./.github/workflows/"):
            self.assertNotIn(forbidden, fast)

    def test_conservative_fallback_and_release(self):
        for paths in [None, [], ["new/tool"], ["tests/fixtures/frames.json"], ["scripts/verification/run_tests.py"],
                      [".github/workflows/ios.yml"]]:
            self.assertEqual(ci_scope.select("candidate", paths)[0], ci_scope.NORMAL)
        self.assertEqual(ci_scope.select("manual", ["README.md"])[0], ci_scope.NORMAL)
        self.assertEqual(ci_scope.select("candidate", ["docs/README.md", "apps/android/README.md"])[0], [])
        self.assertEqual(ci_scope.select("main", ["apps/ios/a"])[0], [])

    def test_complete_git_diff_including_moves_and_earlier_commits(self):
        # Only synthetic files and local commits. Never modify the caller's refs.
        with tempfile.TemporaryDirectory() as work:
            def git(*args):
                return subprocess.check_output(["git", "-c", "user.name=Fixture",
                                                "-c", "user.email=fixture@example.invalid",
                                                "-c", "commit.gpgSign=false", *args],
                                               cwd=work, text=True).strip()

            def commit():
                git("add", ".")
                git("commit", "-qm", "fixture")
                return git("rev-parse", "HEAD")

            git("init", "-q", "-b", "main")
            root = Path(work)
            old = root / "apps/ios/fixture"
            old.parent.mkdir(parents=True)
            old.write_text("sample")
            base = commit()
            git("checkout", "-qb", "feature")
            new = root / "apps/android/fixture"
            new.parent.mkdir()
            old.rename(new)
            moved = commit()
            (root / "README.md").write_text("documentation")
            head = commit()
            git("checkout", "-q", "main")
            git("merge", "--no-ff", "-qm", "candidate", head)
            merge = git("rev-parse", "HEAD")
            event = root / "event.json"
            event.write_text(json.dumps(dict(before=moved, pull_request=dict(
                head=dict(sha=head), base=dict(sha=base)))))
            with patch.dict(os.environ, GITHUB_EVENT_PATH=str(event), GITHUB_SHA=merge,
                            GITHUB_EVENT_NAME="pull_request"), patch.object(ci_scope, "git", side_effect=git):
                plan = ci_scope.plan()
                self.assertEqual(plan["paths"], ["README.md", "apps/android/fixture", "apps/ios/fixture"])
                self.assertEqual(plan["suites"], ["android", "ios"])
                os.environ.update(GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main", GITHUB_SHA=head)
                self.assertEqual(ci_scope.plan()["mode"], "main")
                self.assertEqual(ci_scope.plan()["suites"], [])
                self.assertFalse(ci_scope.plan()["light"])
                os.environ["GITHUB_EVENT_NAME"] = "workflow_dispatch"
                self.assertEqual(ci_scope.plan()["suites"], ci_scope.NORMAL)
                event.write_text(json.dumps(dict(inputs=dict(include_audits="true"))))
                self.assertEqual(ci_scope.plan()["suites"], ci_scope.ALL)
                os.environ["GITHUB_EVENT_NAME"] = "push"
                self.assertEqual(ci_scope.plan()["suites"], [])
                self.assertTrue(ci_scope.plan()["light"])

    def test_android_only_candidate_and_explicit_audit_cancellation(self):
        names, reason = ci_scope.select("candidate", ["apps/android/app/build.gradle"])
        plan = dict(mode="candidate", commit="sha", suites=names, reason=reason,
                    paths=["apps/android/app/build.gradle"])
        jobs = {name: dict(result="skipped") for name in ci_scope.ALL}
        jobs["scope"] = dict(result="success", outputs=dict(suites=json.dumps(names)))
        for name in names:
            evidence = dict(suite=name, count=len(verify.inventory(name)), commit="sha", path="proof")
            jobs[name] = dict(result="success", outputs=dict(proof=json.dumps(evidence)))
        rows = verify.scoped_rows(plan, "sha", jobs)
        report = dict(commit="sha", result="PASS", scope="ci", tree="clean", selection=plan, suites=rows)
        candidate.check_report(report, "sha")
        self.assertEqual({r["suite"] for r in rows if r["status"] == "PASS"}, {"android"})
        self.assertEqual({r["suite"] for r in rows if r["status"] == "NOT REQUESTED"}, set(ci_scope.AUDITS))
        plan["suites"] = ci_scope.ALL
        jobs["scope"]["outputs"]["suites"] = json.dumps(ci_scope.ALL)
        jobs["android_audit"]["result"] = "cancelled"
        report["suites"] = verify.scoped_rows(plan, "sha", jobs)
        self.assertEqual(next(r for r in report["suites"] if r["suite"] == "android_audit")["status"], "FAIL")

    def test_only_declared_exclusions_can_skip(self):
        plan = dict(suites=["ios"], reason="test", commit="sha")
        jobs = {name: dict(result="skipped") for name in ci_scope.ALL}
        jobs["scope"] = dict(result="success", outputs=dict(suites='["ios"]'))
        rows = verify.scoped_rows(plan, "sha", jobs)
        self.assertEqual(rows[0]["status"], "FAIL")
        self.assertTrue(all(row["status"] == "NOT REQUIRED" for row in rows[1:3]))
        self.assertTrue(all(row["status"] == "NOT REQUESTED" for row in rows[3:]))
        jobs["scope"]["outputs"]["suites"] = "[]"
        with self.assertRaises(ValueError):
            verify.scoped_rows(plan, "sha", jobs)


class RecoveryChecks(unittest.TestCase):
    throttled = "Could not HEAD 'https://repo.maven.apache.org/maven2/a.jar'. Received status code 429"

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        self.sleep = Mock()

    def simulate(self, messages):
        def run(command, stdout, **kwargs):
            self.assertEqual(command[-1], ":app:resolveDebugTestClasspath")
            self.assertNotIn(":app:testDebugUnitTest", command)
            message = messages.pop(0)
            stdout.write(message)
            return subprocess.CompletedProcess(command, int(bool(message)))
        resolve(self.folder, run, self.sleep, lambda low, high: 2)

    def test_throttle_then_success(self):
        self.simulate([self.throttled, self.throttled, ""])
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [17, 32])
        self.assertEqual(len(list(self.folder.glob("*.log"))), 3)

    def test_exhaustion_blocks_tests(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.simulate([self.throttled] * 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_no_retry_on_unrelated_errors(self):
        for error in ("AssertionError: 429", "Compilation failed", self.throttled.replace("429", "403")):
            with self.assertRaises(subprocess.CalledProcessError):
                self.simulate([error])
        self.sleep.assert_not_called()

    def test_simulator_timeout_then_success(self):
        query = Mock(side_effect=[subprocess.TimeoutExpired("list", 90), "{}"])
        self.assertEqual(simulator_list(self.folder, query, self.sleep), "{}")
        for call in query.call_args_list:
            self.assertEqual(call.args, ("xcrun", "simctl", "list", "devices", "available", "-j"))
        self.sleep.assert_called_once()

    def test_simulator_timeout_and_other_errors_fail_closed(self):
        query = Mock(side_effect=subprocess.TimeoutExpired("list", 90))
        with self.assertRaises(subprocess.TimeoutExpired):
            simulator_list(self.folder, query, self.sleep)
        self.assertEqual(query.call_count, 2)
        self.assertTrue((self.folder / "simctl-2.log").exists())
        bad = Mock(side_effect=subprocess.CalledProcessError(1, "list"))
        with self.assertRaises(subprocess.CalledProcessError):
            simulator_list(self.folder, bad, self.sleep)
        bad.assert_called_once()

    def test_mobile_failure_evidence(self):
        for suite, relative, evidence in [
            ("android", "android/report.json", {"tests": [{"assertion": True, "status": "failure"}]}),
            ("ios", "ios/current/report.json", {"assertions": ["testExample"], "failed": 1}),
        ]:
            path = self.folder / relative
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(dict(commit="head", **evidence)))
            self.assertEqual(verify.diagnose(suite, "head", self.folder), "ASSERTION_FAILURE")
            self.assertEqual(verify.diagnose(suite, "other", self.folder), "INCOMPLETE")
        audit = self.folder / "ios-audit/current"
        audit.mkdir(parents=True)
        for status, expected in [("DETECTED", "INCOMPLETE"), ("SURVIVED", "SURVIVING_FAULT")]:
            (audit / "report.json").write_text(json.dumps(dict(commit="head", runs=[dict(status=status)])))
            self.assertEqual(verify.diagnose("ios_audit", "head", self.folder), expected)
        (audit / "simctl-2.log").touch()
        self.assertEqual(verify.diagnose("ios_audit", "head", self.folder), "SETUP_FAILURE")

    def test_only_unmodified_baseline_assertions_alert(self):
        for suite, relative in [("effectiveness", "audit.json"), ("android_audit", "android-audit/run/report.json"),
                                ("ios_audit", "ios-audit/run/report.json")]:
            path = self.folder / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            if suite == "ios_audit":
                evidence = path.parent / "baseline/summary.json"
                evidence.parent.mkdir()
                evidence.write_text(json.dumps({"testFailures": [
                    dict(testIdentifierString="Case/test()", failureText="XCTAssertTrue failed")]}))
            elif suite == "android_audit":
                with zipfile.ZipFile(path.parent / "baseline.zip", "w") as archive:
                    archive.writestr("TEST-Case.xml", '<testsuite><testcase classname="Case" name="test">'
                                     '<failure type="java.lang.AssertionError">at Case.test(Case.kt:9)'
                                     '</failure></testcase></testsuite>')
            failure = dict(commit="head", runs=[dict(id="baseline", status="INVALID")])
            if suite == "effectiveness":
                failure = dict(commit="head", baseline=0, baseline_assertions=["Case.test"], cases=[])
            path.write_text(json.dumps(failure))
            self.assertEqual(verify.diagnose(suite, "head", self.folder), "ASSERTION_FAILURE")
            self.assertEqual(verify.diagnose(suite, "other", self.folder), "INCOMPLETE")
            # Even with the same evidence files present a mutated failure must not alert.
            path.write_text(json.dumps(dict(commit="head", runs=[dict(id="baseline", status="PASS"),
                                        dict(id="mutation", status="INVALID", detail="XCTAssertTrue failed")])))
            self.assertEqual(verify.diagnose(suite, "head", self.folder), "INCOMPLETE")

    def test_sdk_acquisition_is_not_an_android_test_assertion(self):
        folder = self.folder / "android-audit/run"
        folder.mkdir(parents=True)
        (folder / "report.json").write_text(json.dumps(dict(
            commit="head", runs=[dict(id="baseline", status="INVALID")])))
        with zipfile.ZipFile(folder / "baseline.zip", "w") as archive:
            archive.writestr("TEST-Example.xml", '<testsuite><testcase classname="Example" name="test">'
                             '<failure type="java.lang.AssertionError">Failed to fetch artifact'
                             '</failure></testcase></testsuite>')
        self.assertEqual(verify.diagnose("android_audit", "head", self.folder), "INCOMPLETE")

    def test_failure_classification_is_not_proof(self):
        report = self.folder / "report.json"
        report.write_text(json.dumps(dict(commit="head", components={"example": {"assertions": ["test"]}})))
        self.assertEqual(verify.diagnose("python", "head", self.folder), "ASSERTION_FAILURE")
        self.assertEqual(verify.diagnose("python", "other", self.folder), "INCOMPLETE")
        for result, expected in [("failure", "ASSERTION_FAILURE"), ("abandoned", "INCOMPLETE"),
                                 ("cancelled", "INCOMPLETE"), ("skipped", "INCOMPLETE")]:
            job = dict(result=result, outputs={"diagnosis": "ASSERTION_FAILURE"})
            row = verify.collect(["python"], "head", {"python": job})[0]
            self.assertEqual((row["status"], row["category"]), ("FAIL", expected))


if __name__ == "__main__":
    unittest.main()
