"""Compute the exact job inventory from Git trees, independent of GitHub path filters."""

import json
import os
from pathlib import Path
import subprocess


NORMAL = ["python", "android", "ios"]
AUDITS = ["effectiveness", "android_audit", "ios_audit"]
ALL = NORMAL + AUDITS


ROOT = Path(__file__).resolve().parents[2]


def impact(path):
    if path.startswith("scripts/verification/"):
        return "all"
    # This standalone runner is never imported by an application or ordinary suite.
    if path.startswith("tests/hardware/"):
        return "hardware"
    # Unknown paths, CI, root
    # tooling and common replay data deliberately select every platform.
    if path in ("README.md", "tests/SCENARIOS.md") or (
            path.startswith("docs/") and path.endswith(".md")):
        return "docs"
    for prefix in ("apps/ios/", "apps/android/", "apps/desktop/", "apps/web/",
                   "backend/tracking_service/", "libraries/radio/", "tests/", "tests/ios/",
                   "tests/android/", "tests/dashboard/", "tests/mutations/", "tests/fixtures/"):
        if path in (prefix + "README.md", prefix + "USER_GUIDE.md", prefix + "ACCEPTANCE.md"):
            return "docs"
    if path.startswith(("apps/ios/", "tests/ios/")):
        return "ios"
    if path.startswith(("apps/android/", "tests/android/")):
        return "android"
    if path.startswith(("apps/desktop/", "apps/web/", "backend/tracking_service/", "libraries/radio/",
                        "tests/dashboard/", "tests/mutations/")):
        return "python"
    if path in ("tests/test_radio.py", "tests/test_radio_sessions.py", "tests/test_desktop.py",
                "tests/test_desktop_capture.py", "tests/test_backend.py", "tests/test_backend_history.py",
                "tests/test_web.py", "tests/python-inventory.json", "Start Dashboard.bat", "Start Dashboard.command"):
        return "python"
    return "all"


def select(mode, paths):
    """Return ordered suites and a reason. Policy controls always run, including docs-only."""
    groups = {impact(path) for path in paths or ()} - {"docs"}
    if mode in ("push", "main", "candidate") and groups == {"hardware"}:
        return [], "HIL only — local hardware checks, no application suites"
    if mode in ("push", "main"):
        return [], "Lightweight checks only — no candidate or audit evidence"
    if mode == "manual_with_audits":
        return ALL, "Manual full verification with audits"
    if mode == "manual":
        return NORMAL, "Manual regression checks"
    if mode != "candidate" or not paths:
        return NORMAL, "Missing or empty comparison"
    groups.discard("hardware")
    if not groups:
        return [], "Documentation only"
    # Independent consumers compose by union. A pair of known platforms
    # does not imply that the third platform consumes either change.
    broad = "all" in groups
    normal = NORMAL if broad else [name for name in NORMAL if name in groups]
    reason = "Shared or unknown" if broad else " + ".join(normal)
    return normal, reason + " — regular checks only"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, timeout=60).decode("utf-8")


def plan():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    trigger = os.environ["GITHUB_EVENT_NAME"]
    sha = os.environ["GITHUB_SHA"]
    tree = git("rev-parse", "HEAD^{tree}").strip()
    head, base, paths = sha, None, None
    if trigger == "pull_request":
        mode = "candidate"
        head = event["pull_request"]["head"]["sha"]
        base = event["pull_request"]["base"]["sha"]
        if git("show", "-s", "--format=%P", "HEAD").split() != [base, head]:
            raise ValueError("Unexpected candidate parents")
    elif trigger == "push":
        mode = "main" if os.environ["GITHUB_REF"] == "refs/heads/main" else "push"
        base = event.get("before")
    elif trigger == "workflow_dispatch":
        requested = event.get("inputs", {}).get("include_audits")
        mode = "manual_with_audits" if requested in (True, "true") else "manual"
    else:
        raise ValueError("Unexpected trigger")
    if trigger != "workflow_dispatch":
        try:
            if mode == "push" and base == "0" * 40:
                base = git("merge-base", "origin/main", sha).strip()
            if base:
                # NUL separation preserves unusual filenames. No rename detection:
                # deleting the old path and adding the new one must both count.
                raw = git("diff", "--no-renames", "--name-only", "-z", base, sha, "--")
                paths = sorted(set(raw.split("\0")) - {""})
        except (UnicodeError, subprocess.SubprocessError):
            paths = None
    suites, reason = select(mode, paths)
    return dict(mode=mode, base=base, head=head, commit=sha, tree=tree, paths=paths,
                suites=suites, reason=reason,
                light=mode in ("push", "main") and "python" in select("candidate", paths)[0])


if __name__ == "__main__":
    selection = plan()
    print(json.dumps(selection, indent=2))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        stream.write("suites=" + json.dumps(selection["suites"]) + "\n")
        stream.write("light=" + json.dumps(selection["light"]) + "\n")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
        stream.write("### Check selection\n\n" + selection["reason"] + "\n\n")
        if selection["mode"] in ("main", "push"):
            stream.write("Lightweight Python inventory: " + ("requested" if selection["light"] else "NOT REQUIRED") + "\n")
        for name in ALL:
            excluded = "NOT REQUESTED" if name in AUDITS else "NOT REQUIRED"
            stream.write(f"- {name} — {'requested' if name in selection['suites'] else excluded}\n")
