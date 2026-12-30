"""Bind a scoped CI result to a PR merge commit, or recheck it read-only before merge."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.verification import ci_scope, verify


REPO = "dcotz/dog-tracker-lora"
WORKFLOW = ".github/workflows/verification.yml"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def api(path):
    return json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{REPO}/{path}"], text=True, timeout=30))


def live(number, get=api):
    """Read the proposed merge and verify its ordered parents against both live tips."""
    pr = get(f"pulls/{number}")
    require(pr["state"] == "open" and not pr["draft"] and pr["base"]["ref"] == "main",
            "Expected an open, ready PR targeting main")
    sha = pr["merge_commit_sha"]
    require(sha and pr["mergeable"] is True, "Merge candidate unavailable or still computing")
    merge = get(f"git/commits/{sha}")
    head = pr["head"]["sha"]
    base = get("commits/main")["sha"]
    require(pr["base"]["sha"] == base and [p["sha"] for p in merge["parents"]] == [base, head],
            "Merge parents do not match main and PR head")
    return dict(pr=number, base=base, head=head, merge=sha, tree=merge["tree"]["sha"])


def check_report(report, sha):
    require(report["commit"] == sha and report["tree"] == "clean" and
            report["scope"] == "ci" and report["result"] == "PASS", "Missing clean scoped result for merge SHA")
    plan = report["selection"]
    suites, reason = ci_scope.select("candidate", plan["paths"])
    require(plan["mode"] == "candidate" and plan["commit"] == sha and plan["suites"] == suites
            and plan["reason"] == reason, "Wrong scope for candidate")
    expected = {name: len(verify.inventory(name)) for name in suites}
    rows = report["suites"]
    require(sorted(row["suite"] for row in rows) == sorted(ci_scope.ALL), "Wrong suite inventory")
    for row in rows:
        if row["suite"] not in expected:
            excluded = "NOT REQUESTED" if row["suite"] in ci_scope.AUDITS else "NOT REQUIRED"
            require(row["status"] == excluded, "Unexpected result for excluded suite")
            continue
        require(row["status"] == "PASS" and row["count"] == row["expected"] == expected[row["suite"]]
                and row["path"], f"Missing full proof for {row['suite']}")


def bind():
    event = verify.read(Path(os.environ["GITHUB_EVENT_PATH"]))
    require(os.environ["GITHUB_EVENT_NAME"] == "pull_request" and event["action"] == "ready_for_review",
            "Only Ready for review creates a receipt")
    sha = os.environ["GITHUB_SHA"]
    report = verify.read(verify.OUTPUT / "verification.json")
    check_report(report, sha)
    require(report["selection"] == ci_scope.plan(), "Diff changed since summary")
    receipt = live(event["number"])
    pr = event["pull_request"]
    require(receipt["merge"] == sha and receipt["tree"] == verify.git("rev-parse", "HEAD^{tree}")
            and receipt["head"] == pr["head"]["sha"] and receipt["base"] == pr["base"]["sha"],
            "Candidate changed during verification. Request a fresh full run.")
    receipt.update(run=int(os.environ["GITHUB_RUN_ID"]), attempt=int(os.environ["GITHUB_RUN_ATTEMPT"]))
    (verify.OUTPUT / "verification.candidate.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
        stream.write(f"\nRecheck before merging with `python tests/candidate.py {receipt['pr']} {receipt['run']}`\n")


def check_run(run):
    require(run["path"] == WORKFLOW and run["event"] == "pull_request"
            and run["status"] == "completed" and run["conclusion"] == "success",
            "Expected a successful completed candidate workflow")


def compare(run, receipt, current):
    check_run(run)
    require(run["head_sha"] == current["head"] and
            receipt == dict(current, run=run["id"], attempt=run["run_attempt"]),
            "Stale or unrelated evidence. Request a new full run.")


def check(number, run_id):
    run = api(f"actions/runs/{run_id}")
    check_run(run)
    with tempfile.TemporaryDirectory() as directory:
        # Only read JSON. Never import or execute code from a workflow artifact.
        subprocess.run(["gh", "run", "download", str(run_id), "-R", REPO,
                        "--pattern", f"verification-*-{run['run_attempt']}", "--dir", directory],
                       timeout=90, check=True)
        receipts = list(Path(directory).rglob("verification.candidate.json"))
        require(len(receipts) == 1, "Missing or ambiguous receipt")
        candidate = verify.read(receipts[0])
        report = verify.read(receipts[0].with_name("verification.json"))
        check_report(report, candidate["merge"])
        for key in ("base", "head", "tree"):
            require(report["selection"][key] == candidate[key], "Selection differs from receipt")
        current = live(number)
        compare(api(f"actions/runs/{run_id}"), candidate, current)
        print(f"Verified PR #{number} at merge {current['merge']} with tree {current['tree']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", action="store_true", help="CI only")
    parser.add_argument("pr", type=int, nargs="?")
    parser.add_argument("run", type=int, nargs="?")
    args = parser.parse_args()
    try:
        if args.bind:
            bind()
        elif args.pr and args.run:
            check(args.pr, args.run)
        else:
            parser.error("Supply PR number and full run ID")
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"Candidate unverified: {error}")
