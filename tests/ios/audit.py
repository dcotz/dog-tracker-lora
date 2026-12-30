"""Run an exact XCTest baseline and isolated, targeted Swift faults on a disposable iPhone."""

from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import zipfile

from results import require, score
from run import ROOT, cleanup, destination, output, xcode


PANEL = "tests/ios/faults"


def exercise(archive, folder, simulator, case, expected, timeout):
    # Reuse the disposable device to avoid repeated boots. No build products,
    # source edits, result bundles or test storage are shared between cases.
    folder.mkdir()
    with tempfile.TemporaryDirectory(prefix="dog-ios-") as tmp:
        root = Path(tmp)
        archive.extractall(root)
        app = root / "apps/ios"
        if case:
            path = app / "DogTracking" / (case["file"] + ".swift")
            source = path.read_text(encoding="utf-8")
            before, after = case["before"], case["after"]
            require(before != after and source.count(before) == 1, "Expected one mutation site")
            path.write_text(source.replace(before, after), encoding="utf-8")
        bundle = folder / "Tests.xcresult"
        command = ["xcodebuild", "-project", str(app / "DogTracking.xcodeproj"),
                   "-scheme", "DogTracking", "-configuration", "Debug",
                   "-destination", f"platform=iOS Simulator,id={simulator}",
                   "-derivedDataPath", str(root / "DerivedData"), "-parallel-testing-enabled", "NO",
                   "-resultBundlePath", str(bundle), "-quiet"]
        if case:
            # Intentionally failing assertions otherwise collect broad system diagnostics
            # on each launch. Keep actual XCTest failures and full local result bundles.
            command.extend(["-collect-test-diagnostics", "never", "-only-testing:DogTrackingTests/" + case["test"]])
        with (folder / "xcode.log").open("wb") as log:
            result = xcode([*command, "test"], cwd=root, stdout=log,
                                    stderr=subprocess.STDOUT, timeout=timeout)
        require(bundle.exists(), "No result bundle")
        reports = {}
        for kind in ("summary", "tests"):
            raw = subprocess.check_output(["xcrun", "xcresulttool", "get", "test-results",
                                           kind, "--path", str(bundle)], text=True, timeout=30)
            (folder / (kind + ".json")).write_text(raw, encoding="utf-8")
            reports[kind] = json.loads(raw)
        status = score(reports["summary"], reports["tests"], result.returncode, expected, case)
        if case and status == "DETECTED":
            print("Confirmed", reports["summary"]["testFailures"][0]["failureText"][:240], flush=True)
        return status


def publish(folder, report):
    rows = report["runs"]
    totals = Counter(row["status"] for row in rows)
    lines = ["# iOS controlled faults", "", report["commit"], "",
             f"Clean inventory: {len(report['inventory'])} methods. One targeted method per fault.",
             f"Detected: {totals['DETECTED']} | Survived: {totals['SURVIVED']} | Invalid: {totals['INVALID']}",
             "", "| Run | Result | Detail |", "| --- | --- | --- |"]
    for row in rows:
        lines.append(f"| {row['id']} | {row['status']} | {row['detail']} |")
    if len(rows) != len(report["panel"]) + 1:
        lines.append("\nIncomplete panel. No passing score.")
    summary = "\n".join(lines) + "\n"
    (folder / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (folder / "report.md").write_text(summary, encoding="utf-8")
    return summary


def audit(archive, folder, sha, sim):
    cases = json.loads(archive.read(PANEL + "/cases.json"))
    inventory = archive.read(PANEL + "/inventory.txt").decode().splitlines()
    require(inventory and sorted(set(inventory)) == inventory, "Invalid test inventory")
    require(cases and len({c["id"] for c in cases}) == len(cases)
            and len({(c["file"], c["before"]) for c in cases}) == len(cases)
            and all(c["test"] in inventory for c in cases), "Invalid fault panel")
    rows = []
    report = dict(commit=sha, inventory=inventory, panel=cases, runs=rows)
    deadline = time.monotonic() + 36 * 60
    for case in [None, *cases]:
        label = case["id"] if case else "baseline"
        expected = [case["test"]] if case else inventory
        print("Running", label, flush=True)
        try:
            remaining = int(deadline - time.monotonic())
            require(remaining > 0, "Audit deadline reached")
            status = exercise(archive, folder / label, sim, case, expected, min(remaining, 480 if case else 900))
            detail = expected[0] if case else f"{len(expected)} passed"
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            status, detail = "INVALID", str(error)
        rows.append(dict(id=label, status=status, detail=detail))
        print(label, status, detail, flush=True)
        summary = publish(folder, report)
        if not case and status != "PASS":
            break
        if remaining <= 0:
            break
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(summary)
    return int(len(rows) != len(cases) + 1 or any(
        row["status"] not in ("PASS", "DETECTED") for row in rows))


def main():
    sha = output("git", "rev-parse", "HEAD")
    folder = ROOT / "test-reports/ios-audit" / str(time.time_ns())
    folder.mkdir(parents=True)
    print(sha, output("xcodebuild", "-version"), flush=True)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", str(path), sha,
                        "apps/ios", "tests/fixtures", PANEL], cwd=ROOT, check=True)
        with zipfile.ZipFile(path) as archive:
            _, model, device, runtime = destination(folder)
            print(model, runtime, flush=True)
            sim = output("xcrun", "simctl", "create", "DogTracking fault audit", device, runtime)
            require(re.fullmatch(r"[a-fA-F0-9-]{36}", sim), "Invalid simulator ID")
            try:
                return audit(archive, folder, sha, sim)
            finally:
                cleanup(sim)


if __name__ == "__main__":
    raise SystemExit(main())
