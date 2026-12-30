"""One evidence summary for local suites and GitHub reusable workflow results."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import re
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.verification import ci_scope

OUTPUT = ROOT / "test-reports"
NORMAL = ("python", "android", "ios")
AUDITS = ("effectiveness", "android_audit", "ios_audit")
COMMANDS = {
    "python": ["scripts/verification/run_tests.py", "--all", "--dashboard"],
    "ios": ["tests/ios/run.py"],
    "effectiveness": ["tests/mutations/audit.py"],
    "android_audit": ["tests/android/audit.py"],
    "ios_audit": ["tests/ios/audit.py"],
}
REPORTS = {
    "python": "report.json", "android": "android/report.json", "ios": "ios/*/report.json",
    "effectiveness": "audit.json", "android_audit": "android-audit/*/report.json",
    "ios_audit": "ios-audit/*/report.json",
}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, timeout=30).strip()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def inventory(suite):
    if suite == "python":
        data = read(ROOT / "tests/python-inventory.json")
        names = data["light"] + data["dashboard"]
    elif suite in NORMAL:
        names = (ROOT / "tests" / suite / "faults/inventory.txt").read_text(encoding="utf-8").splitlines()
    else:
        folder = "mutations" if suite == "effectiveness" else suite.split("_")[0] + "/faults"
        names = [case["id"] for case in read(ROOT / "tests" / folder / "cases.json")]
    if not names or len(set(names)) != len(names):
        raise ValueError(f"Invalid {suite} inventory")
    return sorted(names)


def validate(suite, report, sha):
    """Require positive evidence for each case, independent of the process exit code."""
    if report["commit"] != sha:
        raise ValueError("Report belongs to a different commit")
    if suite in NORMAL and report["result"] != "PASS":
        raise ValueError("Suite did not pass")
    if suite == "python":
        groups = report["components"].values()
        if not report["dashboard"] or any(g["failures"] or g["skipped"] for g in groups):
            raise ValueError("Incomplete Python run")
        names = [name for group in groups for name in group["passed"]]
    elif suite == "android":
        names = [t["name"].removeprefix("com.dcotz.dogtracking.") for t in report["tests"]]
        if report["errors"] or any(t["status"] != "passed" for t in report["tests"]):
            raise ValueError("Android packaging or test failure")
    elif suite == "ios":
        names = report["inventory"]
        if report["failed"] or report["skipped"] or report["passed"] != len(names):
            raise ValueError("Incomplete XCTest run")
    elif suite == "effectiveness":
        names = [row["id"] for row in report["cases"]]
        if report["baseline"] != len(inventory("python")) or any(
                row["status"] != "detected" for row in report["cases"]):
            raise ValueError("Python audit incomplete")
    else:
        baseline, *faults = report["runs"]
        if (baseline["id"] != "baseline" or baseline["status"] != "PASS"
                or report["inventory"] != inventory(suite.split("_")[0])
                or any(row["status"] != "DETECTED" for row in faults)):
            raise ValueError("Mobile baseline or fault audit incomplete")
        names = [row["id"] for row in faults]
    if sorted(names) != inventory(suite):
        raise ValueError(f"Inventory mismatch for {suite}")
    return len(names)


def available(suite):
    return {p: p.stat().st_mtime_ns for p in OUTPUT.glob(REPORTS[suite])}


def proof(suite, sha, previous):
    fresh = [p for p, stamp in available(suite).items() if previous.get(p) != stamp]
    if len(fresh) != 1:
        raise ValueError("Expected one new result file")
    count = validate(suite, read(fresh[0]), sha)
    return dict(suite=suite, count=count, commit=sha, path=fresh[0].relative_to(ROOT).as_posix())


def local(suite, sha):
    previous = available(suite)
    if suite == "android":
        app = ROOT / "apps/android"
        wrapper = app / ("gradlew.bat" if os.name == "nt" else "gradlew")
        result = subprocess.run([str(wrapper), "--continue", "--console=plain", ":app:assembleDebug",
                                 ":app:testDebugUnitTest", "--rerun"], cwd=app, timeout=1200)
        env = dict(os.environ, GITHUB_SHA=sha, GRADLE_OUTCOME="failure" if result.returncode else "success")
        subprocess.run([sys.executable, "tests/android/report.py"], cwd=ROOT, env=env, check=True, timeout=120)
    else:
        subprocess.run([sys.executable, *COMMANDS[suite]], cwd=ROOT, check=True, timeout=2700)
    return proof(suite, sha, previous)


def baseline_assertion(suite, report, folder):
    """Inspect only clean-run evidence. Never scan mutated logs for failure strings."""
    if suite == "effectiveness":
        return report.get("baseline") == 0 and not report.get("cases") and bool(report.get("baseline_assertions"))
    runs = report.get("runs", [])
    if len(runs) != 1 or runs[0].get("id") != "baseline" or runs[0].get("status") != "INVALID":
        return False
    try:
        if suite == "ios_audit":
            summary = read(folder / "baseline/summary.json")
            return any(f.get("testIdentifierString") and re.search(
                r"\b(?:XCTAssert\w*|XCTFail) failed\b", f.get("failureText", ""))
                for f in summary.get("testFailures", []))
        with zipfile.ZipFile(folder / "baseline.zip") as archive:
            for path in archive.namelist():
                for case in ET.fromstring(archive.read(path)).iter("testcase"):
                    failure = case.find("failure")
                    if failure is None or failure.get("type") not in (
                            "java.lang.AssertionError", "org.junit.ComparisonFailure"):
                        continue
                    # A Robolectric SDK download error can also be an AssertionError.
                    frame = f"at {case.get('classname')}.{case.get('name')}("
                    if frame in (failure.text or ""):
                        return True
    except (OSError, ValueError, ET.ParseError, zipfile.BadZipFile):
        return False
    return False


def diagnose(suite, sha, output=OUTPUT):
    """Explain a failed CI job. This is never proof of success or a retry decision."""
    if suite in ("ios", "ios_audit") and list((output / suite.replace("_", "-")).glob("*/simctl-2.log")):
        return "SETUP_FAILURE"
    paths = list(output.glob(REPORTS[suite]))
    if len(paths) != 1:
        return "INCOMPLETE"
    report = read(paths[0])
    if report.get("commit") != sha:
        return "INCOMPLETE"
    if suite in AUDITS:
        if baseline_assertion(suite, report, paths[0].parent):
            return "ASSERTION_FAILURE"
        rows = report.get("runs", report.get("cases", []))
        return "SURVIVING_FAULT" if any(r["status"].upper() == "SURVIVED" for r in rows) else "INCOMPLETE"
    if suite == "python":
        assertions = any(group.get("assertions") for group in report["components"].values())
    elif suite == "android":
        assertions = any(t.get("assertion") and t["status"] == "failure" for t in report["tests"])
    else:
        assertions = report.get("failed") and report.get("assertions")
    return "ASSERTION_FAILURE" if assertions else "INCOMPLETE"


def collect(suites, sha, jobs=None):
    rows = []
    for suite in suites:
        row = dict(suite=suite, status="FAIL")
        try:
            row["expected"] = len(inventory(suite))
            if jobs is None:
                evidence = local(suite, sha)
            else:
                job = jobs[suite]
                if job["result"] != "success":
                    category = job.get("outputs", {}).get("diagnosis")
                    if job["result"] != "failure" or category not in (
                            "ASSERTION_FAILURE", "SETUP_FAILURE", "SURVIVING_FAULT"):
                        category = "INCOMPLETE"
                    row["category"] = category
                    raise ValueError(f"{category} — workflow result {job['result']}")
                evidence = json.loads(job["outputs"]["proof"])
            if (evidence["suite"] != suite or evidence["commit"] != sha
                    or evidence["count"] != row["expected"]):
                raise ValueError("Wrong suite, commit or count")
            row.update(status="PASS", count=evidence["count"], path=evidence["path"])
        except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
            row.setdefault("category", "INCOMPLETE")
            row["error"] = str(error)[:350]
        rows.append(row)
    return rows


def scoped_rows(selection, sha, jobs):
    """Require scheduler agreement and explicit GitHub skips only for excluded jobs."""
    planned = jobs["scope"]
    suites = selection["suites"]
    if (planned["result"] != "success" or json.loads(planned["outputs"]["suites"]) != suites
            or selection["commit"] != sha):
        raise ValueError("Missing or inconsistent scope evidence")
    rows = collect(suites, sha, jobs)
    for name in ci_scope.ALL:
        if name not in suites:
            if jobs[name]["result"] != "skipped":
                raise ValueError("Unexpected workflow result outside scope: " + name)
            if name in AUDITS:
                rows.append(dict(suite=name, status="NOT REQUESTED", path="Manual opt-in only"))
            else:
                rows.append(dict(suite=name, status="NOT REQUIRED", path=selection["reason"]))
    return rows


def publish(rows, sha, tree, scope, selection=None):
    ok = bool(rows) and all(row["status"] in ("PASS", "NOT REQUIRED", "NOT REQUESTED") for row in rows)
    result = "PASS" if ok else "FAIL"
    report = dict(commit=sha, tree=tree, scope=scope, result=result, suites=rows, selection=selection)
    title = selection["mode"] if selection else scope
    lines = [f"# Verification ({title}) — {result}", "", f"Commit {sha} · {tree} · {scope}", "",
             "| Suite | Result | Verified / expected | Evidence or error |", "|---|---|---|---|"]
    for row in rows:
        detail = row.get("path") or row.get("error", "")
        lines.append(f"| {row['suite']} | {row['status']} | {row.get('count', '—')} / "
                     f"{row.get('expected', '—')} | {detail.replace('|', '/')} |")
    lines.extend(["", "Audit counts are controlled faults. No physical acceptance is implied."])
    if scope == "windows":
        lines.append("iOS requires macOS and is outside this run.")
    if scope == "ci":
        lines.append("Only requested suites count. Before merging, verify the separate candidate receipt.")
    summary = "\n".join(lines) + "\n"
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "verification.md").write_text(summary, encoding="utf-8")
    (OUTPUT / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(summary)
    print(summary)
    return int(not ok)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", nargs="?", default="normal",
                        choices=["normal", "full", "windows", "ci", *NORMAL, *AUDITS])
    parser.add_argument("--proof", choices=NORMAL + AUDITS, help="Validate a fresh CI job result")
    parser.add_argument("--diagnose", choices=NORMAL + AUDITS, help="Classify failed hosted checks only")
    args = parser.parse_args()
    if args.diagnose:
        category = diagnose(args.diagnose, os.environ["GITHUB_SHA"])
        print(f"Verification diagnosis — {category}")
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            stream.write(f"diagnosis={category}\n")
        return 0
    selection = None
    sha, tree = "unknown", "unknown"
    try:
        sha = git("rev-parse", "HEAD")
        tree = "dirty" if git("status", "--porcelain") else "clean"
        if args.proof or args.scope == "ci":
            if sha != os.environ["GITHUB_SHA"]:
                raise ValueError("Checkout SHA does not match workflow")
        if args.proof:
            if git("diff", "--name-only", "HEAD"):
                raise ValueError("Tracked checkout changed during verification")
            data = proof(args.proof, sha, {})
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
                stream.write("proof=" + json.dumps(data) + "\n")
            return 0
        if args.scope == "ci":
            jobs = json.loads(os.environ["VERIFY_JOBS"])
            selection = ci_scope.plan()
            suites = selection["suites"]
        else:
            jobs = None
            suites = {"normal": NORMAL, "full": NORMAL + AUDITS,
                      "windows": ("python", "android", "effectiveness", "android_audit")
                      }.get(args.scope, (args.scope,))
        if tree != "clean" and any(name in AUDITS for name in suites):
            raise ValueError("Fault audits require a clean commit for combined reporting")
        rows = scoped_rows(selection, sha, jobs) if selection else collect(suites, sha)
        if git("rev-parse", "HEAD") != sha or (tree == "clean" and git("status", "--porcelain")):
            rows.append(dict(suite="checkout", status="FAIL", error="Checkout changed during verification"))
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as error:
        if args.proof:
            raise
        rows = [dict(suite="setup", status="FAIL", error=str(error))]
    return publish(rows, sha, tree, args.scope, selection)


if __name__ == "__main__":
    raise SystemExit(main())
