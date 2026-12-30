"""Score controlled Kotlin faults against the committed Android JVM suite."""

from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "test-reports/android-audit" / (os.getenv("GITHUB_RUN_ID") or str(time.time_ns()))
PANEL = "tests/android/faults"
PACKAGE = "com.dcotz.dogtracking"
SOURCE = Path("app/src/main/java/com/dcotz/dogtracking")
TEST = Path("app/src/test/java/com/dcotz/dogtracking")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def mutate(app, case):
    target = app / SOURCE / (case["file"] + ".kt")
    text = target.read_text(encoding="utf-8")
    old, new = case["before"], case["after"]
    require(old != new and text.count(old) == 1, "Expected exactly one mutation site")
    target.write_text(text.replace(old, new), encoding="utf-8")


def inspect_results(app, expected, case):
    """Only an assertion at the declared Kotlin statement can score a detection."""
    seen = []
    failures = []
    for path in sorted((app / "app/build/test-results/testDebugUnitTest").glob("TEST-*.xml")):
        suite = ET.parse(path).getroot()
        tests = suite.findall("testcase")
        require(suite.tag == "testsuite" and len(tests) == int(suite.attrib["tests"]),
                "Malformed test report")
        for field in ("skipped", "errors"):
            require(int(suite.attrib[field]) == 0, f"Unexpected {field} in {path.name}")
        require(len(suite.findall("testcase/failure")) == int(suite.attrib["failures"]),
                "Inconsistent failure count")
        for test in tests:
            cls = test.attrib["classname"]
            require(cls.startswith(PACKAGE + "."), f"Unexpected class {cls}")
            short = cls[len(PACKAGE) + 1:]
            name = short + "." + test.attrib["name"]
            seen.append(name)
            for item in test:
                require(item.tag in ("failure", "system-out", "system-err"), f"{name}: {item.tag}")
                if item.tag != "failure":
                    continue
                if not case or name not in case["tests"]:
                    # Preserve the exception and its causal chain. The first Robolectric
                    # method can also fail during SDK acquisition, before its assertions.
                    trace = (item.text or "").splitlines()
                    causes = [line.strip() for line in trace if "Caused by:" in line]
                    detail = " / ".join(trace[:1] + causes[-3:])[:600]
                    raise ValueError(f"Unexpected {item.get('type')} in {name}: {detail}")
                require(item.get("type") in ("java.lang.AssertionError", "org.junit.ComparisonFailure"),
                        f"{name}: {item.get('type')}")
                stack = item.text or ""
                require(f"at {PACKAGE}.{name}(" in stack, f"Missing failing test frame: {name}")
                # Some consent tests share a helper. Match the first frame in the
                # test class, including a helper, rather than any assertion in it.
                frame = re.search(r"at " + re.escape(cls) + r"\.[^\n(]+\(\w+\.kt:(\d+)\)", stack)
                require(frame, f"No assertion location for {name}")
                source = (app / TEST / (short + ".kt")).read_text(encoding="utf-8").splitlines()
                line = int(frame[1])
                require(0 < line <= len(source) and source[line - 1].strip() == case["tests"][name],
                        f"Unexpected assertion in {name} at line {line}")
                failures.append(name)
    require(sorted(seen) == expected, "Test inventory changed, missing or duplicated")
    if not case:
        return "PASS"
    if not failures:
        return "SURVIVED"
    require(sorted(failures) == sorted(case["tests"]), f"Incomplete failure set: {failures}")
    return "DETECTED"


def exercise(archive, expected, case, timeout, *, probe=None):
    OUTPUT.mkdir(exist_ok=True, parents=True)
    label = f"consent-{probe}" if probe else (case["id"] if case else "baseline")
    with tempfile.TemporaryDirectory(prefix="dog-audit-") as directory:
        archive.extractall(directory)
        app = Path(directory) / "apps/android"
        if case:
            mutate(app, case)
        # Only this temporary Gradle invocation allows assertion failures. This
        # keeps compiler, setup and other Gradle failures distinct from XML results.
        init = Path(directory) / "audit.gradle"
        init.write_text("allprojects { tasks.withType(org.gradle.api.tasks.testing.Test)"
                        ".configureEach { ignoreFailures = true } }\n", encoding="utf-8")
        wrapper = app / ("gradlew.bat" if os.name == "nt" else "gradlew")
        wrapper.chmod(0o755)
        command = [str(wrapper), "--console=plain", "--no-build-cache", "--max-workers=2",
                   "--init-script", str(init), ":app:testDebugUnitTest"]
        if probe:
            command.extend(["--tests", PACKAGE + "." + expected[0]])
        with (OUTPUT / (label + ".log")).open("wb") as log:
            result = subprocess.run(command, cwd=app, stdout=log, stderr=subprocess.STDOUT,
                                    timeout=timeout)
        # Retain test evidence even if the scorer rejects the run.
        results = app / "app/build/test-results/testDebugUnitTest"
        with zipfile.ZipFile(OUTPUT / (label + ".zip"), "w", zipfile.ZIP_DEFLATED) as evidence:
            for xml in results.glob("TEST-*.xml"):
                evidence.write(xml, xml.name)
        if result.returncode:
            lines = (OUTPUT / (label + ".log")).read_text(encoding="utf-8", errors="replace").splitlines()
            print("\n".join(lines[-30:]), flush=True)
            raise ValueError(f"Gradle exit {result.returncode}, see {label}.log")
        return inspect_results(app, expected, case)


def publish(report):
    rows = report["runs"]
    totals = Counter(row["status"] for row in rows)
    lines = ["# Android controlled faults", "", report["commit"], "",
             f"Expected JVM inventory: {len(report['inventory'])} tests per run.",
             f"Detected: {totals['DETECTED']} | Survived: {totals['SURVIVED']} | Invalid: {totals['INVALID']}",
             "", "| Case | Result | Detail |", "| --- | --- | --- |"]
    for row in rows:
        lines.append(f"| {row['id']} | {row['status']} | {row['detail']} |")
    if len(rows) != len(report["panel"]) + 1:
        lines.append("\nIncomplete panel. No passing score.")
    summary = "\n".join(lines) + "\n"
    (OUTPUT / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (OUTPUT / "report.md").write_text(summary, encoding="utf-8")
    return summary


def main():
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + 24 * 60
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", str(path), sha,
                        "apps/android", "tests/fixtures", PANEL], cwd=ROOT, check=True)
        with zipfile.ZipFile(path) as archive:
            cases = json.loads(archive.read(PANEL + "/cases.json"))
            expected = archive.read(PANEL + "/inventory.txt").decode().splitlines()
            require(expected and sorted(set(expected)) == expected, "Invalid test inventory")
            require(cases and len({c["id"] for c in cases}) == len(cases)
                    and len({(c["file"], c["before"]) for c in cases}) == len(cases)
                    and all(set(c["tests"]) <= set(expected) and c["tests"] for c in cases),
                    "Invalid fault panel")
            rows = []
            report = dict(commit=sha, inventory=expected, panel=cases, runs=rows)
            for case in [None, *cases]:
                label = case["id"] if case else "baseline"
                print(f"Running {label}", flush=True)
                remaining = int(deadline - time.monotonic())
                try:
                    require(remaining > 0, "Audit time budget exhausted")
                    status = exercise(archive, expected, case, min(360, remaining))
                    detail = ", ".join(case["tests"]) if case else "Clean HEAD"
                except (ValueError, KeyError, ET.ParseError, OSError, subprocess.TimeoutExpired) as error:
                    status, detail = "INVALID", str(error)
                rows.append(dict(id=label, status=status, detail=detail))
                summary = publish(report)
                print(label, status, detail, flush=True)
                if not case and status != "PASS":
                    break
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(summary)
    return int(len(rows) != len(cases) + 1 or any(
        row["status"] not in ("PASS", "DETECTED") for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
