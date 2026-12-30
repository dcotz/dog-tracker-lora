"""Negative controls for the report gate. No application or device is started."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verify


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


if __name__ == "__main__":
    unittest.main()
