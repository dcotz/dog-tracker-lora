"""Build the iPhone app and run its shared XCTest scheme on a disposable simulator."""

import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "apps/ios/DogTracking.xcodeproj"
SCHEME = ["xcodebuild", "-project", str(PROJECT), "-scheme", "DogTracking"]


def output(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def destination():
    # Use destinations Xcode considers eligible for this scheme. Never select
    # a developer's physical iPhone or an existing simulator containing user data.
    devices = json.loads(output("xcrun", "simctl", "list", "devices", "available", "-j"))["devices"]
    eligible = output(*SCHEME, "-showdestinations").split("Ineligible destinations")[0]
    choices = []
    for runtime, entries in devices.items():
        if ".iOS-" not in runtime:
            continue
        version = tuple(map(int, runtime.split(".iOS-")[1].split("-")))
        for entry in entries:
            if entry["name"].startswith("iPhone") and entry["udid"] in eligible:
                choices.append((version, entry["name"], entry["deviceTypeIdentifier"], runtime))
    if not choices:
        raise RuntimeError("No compatible iPhone Simulator. Install an iOS runtime in Xcode.")
    return max(choices)


def run(folder, info):
    info["xcode"] = output("xcodebuild", "-version")
    print(info["xcode"], flush=True)
    _, model, device_type, runtime = destination()
    info.update(model=model, runtime=runtime)
    sim = output("xcrun", "simctl", "create", "DogTracking CI", device_type, runtime)
    if not re.fullmatch(r"[a-fA-F0-9-]{36}", sim):
        raise RuntimeError("Unexpected simulator identifier")
    bundle = folder / "Tests.xcresult"
    try:
        with tempfile.TemporaryDirectory() as derived:
            command = [*SCHEME, "-configuration", "Debug", "-destination",
                       f"platform=iOS Simulator,id={sim}", "-derivedDataPath", derived,
                       "-parallel-testing-enabled", "NO", "-resultBundlePath", str(bundle),
                       "-quiet", "build", "test"]
            result = subprocess.run(command, cwd=ROOT)
            info["exit"] = result.returncode
            app = Path(derived) / "Build/Products/Debug-iphonesimulator/DogTracking.app"
            if (app / "Info.plist").is_file():
                with (app / "Info.plist").open("rb") as stream:
                    plist = plistlib.load(stream)
                info.update(identifier=plist["CFBundleIdentifier"], minimum=plist["MinimumOSVersion"],
                            version=plist["CFBundleShortVersionString"], build=plist["CFBundleVersion"])
            if bundle.exists():
                raw = output("xcrun", "xcresulttool", "get", "test-results", "summary",
                             "--path", str(bundle))
                (folder / "summary.json").write_text(raw + "\n", encoding="utf-8")
                summary = json.loads(raw)
                info.update(passed=summary["passedTests"], total=summary["totalTestCount"],
                            failed=summary["failedTests"], skipped=summary["skippedTests"])
                if summary["result"] != "Passed" or not info["total"] or info["passed"] != info["total"]:
                    raise RuntimeError("XCTest did not pass every check. Inspect Tests.xcresult.")
            else:
                raise RuntimeError("Xcode did not produce Tests.xcresult")
            result.check_returncode()
            if info.get("identifier") != "com.dcotz.DogTracking" or info.get("minimum") != "16.0":
                raise RuntimeError("Unexpected app identity or minimum iOS version")
    finally:
        # Only the new UDID created above belongs to this run.
        subprocess.run(["xcrun", "simctl", "shutdown", sim], check=False, capture_output=True)
        subprocess.run(["xcrun", "simctl", "delete", sim], check=True)


def main():
    reports = ROOT / "test-reports/ios"
    reports.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="run-", dir=reports))
    info = {"result": "FAIL", "commit": output("git", "rev-parse", "HEAD")}
    try:
        run(folder, info)
        info["result"] = "PASS"
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError) as error:
        info["error"] = str(error)

    lines = ["# iOS simulator checks", ""]
    lines.extend(f"- **{key}** {str(value).replace(chr(10), ' ')}" for key, value in info.items())
    lines.extend(["", "Simulator only. No physical radio, device installation or release signing."])
    report = "\n".join(lines) + "\n"
    (folder / "report.md").write_text(report, encoding="utf-8")
    (folder / "report.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(report)
    print(report, folder)
    return int(info["result"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
