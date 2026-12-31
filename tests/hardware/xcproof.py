"""Verify one physical Handheld result. Never surface XCTest log contents."""
from dataclasses import dataclass, field
import json
import re

import preflight as h

PREFIX = {"testBenchControl": "HIL_ACTION_", "testLivePeer": "H02_LIVE_", "testStatus": "H03_ROW_", "testChannel": "H05_CHAT_",
          "testLifecycleTracking": "H06_STATE_", "testLifecycleProfile": "H07_ROW_"}


@dataclass(frozen=True)
class Observation:
    method: str
    summary: str = field(repr=False)


def payload(proof, method):
    h.require(isinstance(proof, Observation) and proof.method == method, "named XCTest proof required")
    return proof.summary


def single(items):
    h.require(isinstance(items, list) and len(items) == 1, "missing or ambiguous XCTest evidence")
    return items[0]


def counts(data):
    for key, value in (("passedTests", 1), ("failedTests", 0), ("skippedTests", 0), ("expectedFailures", 0)):
        h.require(type(data[key]) is int and data[key] == value, "incomplete XCTest counts")


def verify(summary, tests, action, method, udid):
    h.require(method in PREFIX and summary["result"] == "Passed" and summary["testFailures"] == []
              and type(summary["totalTestCount"]) is int and summary["totalTestCount"] == 1,
              "expected one passing physical test")
    run = single(summary["devicesAndConfigurations"])
    counts(summary)
    counts(run)
    device = single(tests["devices"])
    h.require(device == run["device"] and device["deviceId"] == udid and device["platform"] == "iOS"
              and single(tests["testPlanConfigurations"]) == run["testPlanConfiguration"],
              "unexpected XCTest destination or configuration")
    children = tests["testNodes"]
    for kind in ("Test Plan", "UI test bundle", "Test Suite", "Test Case"):
        node = single(children)
        name = method + "()" if kind == "Test Case" else "Handheld"
        h.require(node["nodeType"] == kind and node["name"] == name and node["result"] == "Passed",
                  "unexpected or unsuccessful named test")
        children = node.get("children", [])
    h.require(children == [] and node["nodeIdentifier"] == "Handheld/" + method + "()",
              "wrong or repeated physical test")

    details = []
    def visit(section):
        if "testName" in section.get("testDetails", {}):
            h.require(section["result"] == "succeeded", "unsuccessful XCTest action")
            details.append(section["testDetails"])
        for child in section.get("subsections", []):
            visit(child)

    h.require(action["result"] == "succeeded", "unsuccessful XCTest action")
    visit(action)
    case = single(details)
    h.require(case["testName"] == method + "()" and case["suiteName"] == "Handheld"
              and case["wasSkipped"] is False, "missing named action evidence")
    text = case["summary"]
    prefix = PREFIX[method]
    markers = [line for line in text.splitlines() if line.startswith(prefix)]
    # Status/profile samples can repeat the prefix. A chat has one header and multiple items.
    h.require(markers and (len(markers) == 1 or method in ("testStatus", "testLifecycleProfile"))
              and text.count(prefix) == len(markers), "missing or conflicting test markers")
    # Xcode repeats emittedOutput in parent groups. Only the named summary is
    # authoritative. Never count those mirrors as additional observations.
    if method == "testLivePeer":
        mirrors = re.findall(r"H02_LIVE_[a-f0-9]{64}", json.dumps(action))
        h.require(set(mirrors) == {markers[0]}, "conflicting live identity")
        h.require(re.fullmatch(r"H02_LIVE_[a-f0-9]{64}", markers[0]), "malformed live marker")
    return Observation(method, text)


def read(path, method, udid):
    def get(*args):
        return json.loads(h.run("xcrun", "xcresulttool", "get", *args, "--path", str(path), "--compact"))
    return verify(get("test-results", "summary"), get("test-results", "tests"),
                  get("log", "--type", "action"), method, udid)
