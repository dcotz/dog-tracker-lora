"""Summarise the current CI checkout's Gradle XML and verify the assembled debug APK."""

import json
import os
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "apps/android/app/build"
OUTPUT = ROOT / "test-reports/android"


def inspect_apk():
    """Read the actual packaged manifest and require a verifiable debug build."""
    tools = Path(os.environ["ANDROID_HOME"]) / "build-tools/35.0.0"
    apk = BUILD / "outputs/apk/debug/app-debug.apk"
    signer = tools / ("apksigner.bat" if os.name == "nt" else "apksigner")
    aapt = tools / ("aapt.exe" if os.name == "nt" else "aapt")
    subprocess.run([signer, "verify", apk], check=True)
    data = subprocess.check_output([aapt, "dump", "badging", apk], text=True)
    required = ("package: name='com.dcotz.dogtracking'", "sdkVersion:'27'", "application-debuggable")
    for marker in required:
        if marker not in data:
            raise ValueError(f"Missing packaged manifest entry: {marker}")
    return dict(re.findall(r"(versionCode|versionName)='([^']+)'", data.splitlines()[0]))


def main():
    errors = []
    cases = []
    if os.environ.get("GRADLE_OUTCOME") != "success":
        errors.append("Gradle did not succeed. See the build log.")
    results = BUILD / "test-results/testDebugUnitTest"
    for path in sorted(results.glob("TEST-*.xml")):
        try:
            suite = ET.parse(path)
        except ET.ParseError:
            errors.append(f"Invalid XML in {path.name}")
            continue
        if (suite.getroot().tag != "testsuite" or suite.getroot().get("tests") != str(len(suite.findall("testcase")))
                or any(suite.getroot().get(key) != "0" for key in ("skipped", "failures", "errors"))):
            errors.append(f"Failed, incomplete or invalid suite in {path.name}")
        for test in suite.iter("testcase"):
            status = next((tag for tag in ("error", "failure", "skipped")
                           if test.find(tag) is not None), "passed")
            failure = test.find("failure")
            frame = f"at {test.get('classname')}.{test.get('name')}("
            assertion = (failure is not None and failure.get("type") in (
                "java.lang.AssertionError", "org.junit.ComparisonFailure")
                and frame in (failure.text or ""))
            cases.append(dict(name=test.get("classname", "") + "." + test.get("name", ""),
                              status=status, assertion=assertion))
    inventory = (ROOT / "tests/android/faults/inventory.txt").read_text(encoding="utf-8").splitlines()
    expected = ["com.dcotz.dogtracking." + name for name in inventory]
    if not expected or sorted(set(expected)) != expected or sorted(c["name"] for c in cases) != expected:
        errors.append("Unexpected JVM inventory. Compare the XML with tests/android/faults/inventory.txt.")
    apk = {}
    try:
        apk = inspect_apk()
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        errors.append(f"APK verification failed: {exc}")

    passed = sum(case["status"] == "passed" for case in cases)
    success = not errors and passed == len(cases)
    result = "PASS" if success else "FAIL"
    sha = os.environ["GITHUB_SHA"]
    lines = [f"# Android debug checks — {result}", "", f"Commit `{sha}`", "",
             f"JVM checks passed: {passed}/{len(cases)}"]
    if apk:
        lines.append(f"\nVerified debug APK {apk['versionName']} ({apk['versionCode']}), "
                     "com.dcotz.dogtracking, minimum API 27.")
    lines.extend(["", *errors, "", "| JVM check | Outcome |", "|---|---|"])
    lines.extend(f"| {case['name']} | {case['status']} |" for case in cases)
    lines.extend(["", "No installation, emulator, Bluetooth or field checks."])
    summary = "\n".join(lines) + "\n"
    report = dict(commit=sha, result=result, apk=apk, errors=errors, passed=passed, tests=cases)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (OUTPUT / "report.md").write_text(summary, encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(summary)
    print(summary)
    return int(not success)


if __name__ == "__main__":
    raise SystemExit(main())
