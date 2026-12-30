"""Negative controls for the report gate. No application or device is started."""

import json
from pathlib import Path
import sys
import unittest
import subprocess
import tempfile
import zipfile
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verify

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
