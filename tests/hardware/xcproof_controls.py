"""Synthetic structured XCTest evidence. No device, logs or Xcode required."""
import subprocess
from pathlib import Path
import unittest
from unittest.mock import patch

import mobile
import preflight as h
import xcproof as x


def fixture(method="testLivePeer"):
    device = dict(deviceId="fiction", platform="iOS")
    config = dict(name="Default")
    counts = dict(passedTests=1, failedTests=0, expectedFailures=0, skippedTests=0)
    run = dict(counts, device=device.copy(), testPlanConfiguration=config)
    summary = dict(counts, testFailures=[], result="Passed", totalTestCount=1,
                   devicesAndConfigurations=[run])
    name = method + "()"
    node = dict(name=name, nodeIdentifier="Handheld/" + name, result="Passed", nodeType="Test Case")
    for kind in ("Test Suite", "UI test bundle", "Test Plan"):
        node = dict(name="Handheld", nodeType=kind, result="Passed", children=[node])
    tests = dict(testNodes=[node], devices=[device], testPlanConfigurations=[config])
    details = dict(suiteName="Handheld", testName=name, wasSkipped=False,
                   summary=x.PREFIX[method] + "a"*64)
    action = dict(result="succeeded", subsections=[dict(result="succeeded", testDetails=details)])
    return summary, tests, action


class Proof(unittest.TestCase):
    def reject(self, data):
        result = h.probe(lambda: (h.PASS, x.verify(*data, "testLivePeer", "fiction")))
        self.assertEqual(result[0], h.BLOCKED)

    def test_named_action_without_banner(self):
        for method in x.PREFIX:
            s, t, a = fixture(method)
            marker = a["subsections"][0]["testDetails"]["summary"]
            a["testDetails"] = dict(emittedOutput=marker + "\n" + marker)
            self.assertEqual(x.payload(x.verify(s, t, a, method, "fiction"), method), marker)

    def test_skip_failure_counts_and_device(self):
        for key, value in (("failedTests", 1), ("skippedTests", 1), ("expectedFailures", 1),
                           ("passedTests", 2), ("totalTestCount", True), ("result", "Failed")):
            data = fixture()
            data[0][key] = value
            self.reject(data)
        for key in ("deviceId", "platform"):
            s, t, a = fixture()
            for device in (s["devicesAndConfigurations"][0]["device"], t["devices"][0]):
                device[key] = "other"
            self.reject((s,t,a))
        for index, key in ((0, "devicesAndConfigurations"), (1, "devices"), (1, "testNodes"), (2, "subsections")):
            data = fixture()
            data[index][key] *= 2
            self.reject(data)

    def test_named_case_and_action_required(self):
        for key, value in (("testName","testStatus()"), ("suiteName","Other"),
                           ("wasSkipped",True), ("summary","")):
            data = fixture()
            data[2]["subsections"][0]["testDetails"][key] = value
            self.reject(data)
        for key, value in (("result","Skipped"), ("result","Failed"), ("nodeIdentifier","Other/testLivePeer()")):
            data = fixture()
            data[1]["testNodes"][0]["children"][0]["children"][0]["children"][0][key] = value
            self.reject(data)

    def test_missing_duplicate_conflict_and_unbound(self):
        for suffix in ("a"*64, "b"*64, "bad"):
            data = fixture()
            data[2]["subsections"][0]["testDetails"]["summary"] += "\nH02_LIVE_" + suffix
            self.reject(data)
        data = fixture()
        data[2]["testDetails"] = dict(emittedOutput="H02_LIVE_"+"b"*64)
        self.reject(data)
        data[2]["subsections"][0]["testDetails"]["summary"] = ""
        self.reject(data)

    def test_raw_marker_cannot_pass(self):
        marker = "H02_LIVE_" + "a"*64
        for value in (marker, x.Observation("testStatus", marker)):
            self.assertEqual(h.probe(lambda: mobile.verdict(value, "!10000001"))[0], h.BLOCKED)

    def test_tool_failure(self):
        with patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "fixture")):
            self.assertEqual(h.probe(lambda: x.read("missing", "testLivePeer", "fiction"))[0], h.BLOCKED)

    def test_failed_build_cannot_consume_result(self):
        device = dict(identifier="wired", hardwareProperties=dict(udid="a"*24),
                      connectionProperties=dict(transportType="wired"))
        scratch = mobile.private_paths.work()
        with patch.dict(mobile.os.environ, {}, clear=True), patch.object(h, "core_device", return_value=dict(devices=[device])), \
                patch.object(mobile.report_paths, "evidence", return_value=Path("/fiction")), \
                patch.object(mobile.private_paths, "work", return_value=scratch), patch.object(mobile.os.path, "lexists", return_value=False), \
                patch.object(mobile.subprocess, "Popen") as launch, patch.object(x, "read") as read:
            proc = launch.return_value.__enter__.return_value
            proc.communicate.return_value = (b"** TEST SUCCEEDED **", None)
            proc.returncode = 65
            with self.assertRaises(h.Missing):
                mobile.physical_test({"iphone_identifier":"wired"}, "testLivePeer")
            launch.assert_called_once()
            read.assert_not_called()


if __name__ == "__main__":
    unittest.main()
