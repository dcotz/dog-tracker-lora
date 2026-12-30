"""One regression entry point for local launches and GitHub Actions (Python 3.10+)."""

import argparse
from datetime import datetime, timezone
import html
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
COMPONENTS = ("fixtures", "radio", "desktop", "backend", "web")
REPORTS = ROOT / "test-reports"


def git(*args):
    """Allow a downloaded source archive to run without Git metadata."""
    try:
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, stderr=subprocess.DEVNULL, text=True, timeout=5
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


class Results(unittest.TextTestResult):
    """Count explicit successes so collection errors cannot inflate the pass count."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.append(test.id())


def check(component, dashboard):
    start = time.monotonic()
    suite = unittest.TestLoader().discover(str(ROOT / "tests"), pattern=f"test_{component}*.py")
    if dashboard and component in ("backend", "web"):
        directory = ROOT / "tests" / "dashboard"
        suite.addTests(unittest.TestLoader().discover(str(directory), pattern=f"test_{component}*.py"))
    inventory = json.loads((ROOT / "tests/python-inventory.json").read_text(encoding="utf-8"))
    names = inventory["light"] + (inventory["dashboard"] if dashboard else [])
    expected = sorted(name for name in names if name.startswith(f"test_{component}"))
    result = unittest.TextTestRunner(verbosity=2, resultclass=Results).run(suite)
    failures = [(test.id(), detail) for test, detail in result.failures + result.errors]
    failures.extend((test.id(), "Unexpected success") for test in result.unexpectedSuccesses)
    skipped = [(test.id(), reason) for test, reason in result.skipped + result.expectedFailures]
    # Negative controls deliberately fail assertions. Their scorer separately
    # reconstructs the inventory using parent IDs for failed subtests.
    if not failures and sorted(result.passed) != expected:
        failures.append((component, "Missing, extra or duplicated tests against python-inventory.json"))
    if not result.passed and not failures:
        failures.append((component, "No passing checks. Suite missing, empty or entirely skipped."))
    return dict(passed=result.passed, failures=failures, skipped=skipped,
                assertions=[test.id() for test, _ in result.failures],
                seconds=round(time.monotonic() - start, 4))


def summary(report):
    branch = html.escape(report["branch"]).replace("`", "&#96;")
    lines = [
        f"# Dog Tracker regression checks - {report['result']}",
        "",
        f"Branch `{branch}` | Commit `{report['commit']}` | {report['tree']} | {report['trigger']} | {report['started']}",
        "",
        f"Python {report['python']} | {report['os']} | {report['seconds']} s",
        "",
        "| Component | Passed | Failures/errors | Skipped |",
        "|---|---:|---:|---:|",
    ]
    totals = [0, 0, 0]
    details = []
    for name, row in report["components"].items():
        counts = [len(row[k]) for k in ("passed", "failures", "skipped")]
        totals = [a + b for a, b in zip(totals, counts)]
        lines.append(f"| {name} | " + " | ".join(map(str, counts)) + " |")
        for test, reason in row["failures"] + row["skipped"]:
            details.extend(["", f"### {test}", "", *("    " + line for line in reason.splitlines())])
    lines.append("| **Total** | " + " | ".join(map(str, totals)) + " |")
    scope = "Loopback dashboard integration enabled." if report["dashboard"] else "Lightweight checks only."
    lines.extend(["", scope + " No native builds, physical radios or field checks."])
    return "\n".join(lines + details) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--component", choices=("all", *COMPONENTS), default="all")
    for choice in ("all", *COMPONENTS):
        group.add_argument("--" + choice, dest="component", action="store_const", const=choice)
    parser.add_argument("--dashboard", action="store_true", help="Include loopback API and browser tests")
    args = parser.parse_args()
    choice = args.component
    # Dashboard tests import backend and desktop modules from the checkout.
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "libraries"))
    sys.path.insert(0, str(ROOT / "apps" / "desktop"))
    start = time.monotonic()
    trigger = os.getenv("GITHUB_EVENT_NAME", "local")
    report = dict(dashboard=args.dashboard and choice in ("all", "backend", "web"),
                  commit=git("rev-parse", "HEAD") or "unknown",
                  branch=os.getenv("GITHUB_HEAD_REF") or os.getenv("GITHUB_REF_NAME")
                  or git("branch", "--show-current") or "unknown",
                  trigger=trigger, started=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  python=platform.python_version(), os=platform.system(), components={})
    for name in COMPONENTS if choice == "all" else (choice,):
        report["components"][name] = check(name, report["dashboard"])
    failed = any(row["failures"] or row["skipped"] for row in report["components"].values())
    report["tree"] = git("status", "--porcelain") if report["commit"] != "unknown" else None
    report["tree"] = "unknown" if report["tree"] is None else "dirty" if report["tree"] else "clean"
    report.update(result="FAIL" if failed else "PASS", seconds=round(time.monotonic() - start, 3))
    REPORTS.mkdir(exist_ok=True)
    markdown = summary(report)
    (REPORTS / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (REPORTS / "report.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"Reports saved in {REPORTS}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
