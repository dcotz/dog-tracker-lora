"""Local H01–H08 launcher. No action flags means observation only."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import report_paths

import lifecycle
import messages
import observe
import preflight as h
import toolkit

CASES = tuple(f"H{i:02}" for i in range(1, 9))
BASE = {"checkout", "mapping", "host", "dashboard receiver", "backend build"}
DEVICE = {"tablet": {"Android USB", "Android BLE Berry"},
          "iphone": {"iOS wired", "iOS BLE TIFF"}, "dashboard": set()}
SYNC = BASE | DEVICE["tablet"] | DEVICE["iphone"]
WINDOW = {"checkout", "mapping", "backend build", "subscription", "final listener",
          "dashboard tiff", "dashboard berry", "tablet cross-check", "iPhone cross-check"}
CODES = {h.PASS: 0, h.FAIL: 1, h.BLOCKED: 2}


def inventory(case, args):
    if case in ("H01", "H02"):
        return SYNC
    if case in observe.KINDS:
        return WINDOW
    if case == "H05":
        return SYNC | {"challenge"} | {
            f"{args.source} {'submit' if role == args.source else 'receive'} {role}"
            for role in messages.ROLES}
    if case in ("H06", "H07"):
        return BASE | DEVICE[args.target] | {f"{args.target} {s}" for s in lifecycle.STAGES}
    return {"checkout", *toolkit.STAGES}


def classify(rows, expected, sha):
    """Recompute rather than trusting an exit code. Never copy raw detail into summaries."""
    checks = {}
    for row in rows:
        key, status = row["check"], row["status"]
        if key == "Mesh Toolkit" and expected == SYNC and status == h.NA and row["required"] is False:
            continue
        if (key not in expected or key in checks or row["required"] is not True
                or status not in (*CODES, h.SKIP) or not isinstance(row["detail"], str)
                or not row["detail"].strip()):
            raise ValueError
        if key == "checkout" and status == h.PASS and row["detail"] != sha:
            raise ValueError
        checks[key] = status
    if h.FAIL in checks.values():
        return h.FAIL, checks
    if checks.keys() == expected and set(checks.values()) == {h.PASS}:
        return h.PASS, checks
    return h.BLOCKED, checks


def overall(selected, results):
    statuses = [results.get(c, {}).get("status") for c in selected]
    if h.FAIL in statuses:
        return h.FAIL
    return h.PASS if statuses and all(s == h.PASS for s in statuses) else h.BLOCKED


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="*", metavar="H01..H08", help="default all eight")
    parser.add_argument("--config", type=Path, default=Path.home()/".dog-tracking/h01.json")
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--signed-ios", action="store_true")
    parser.add_argument("--source", choices=messages.ROLES, help="H05 attended source, requires --plan")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--target", choices=DEVICE, help="supervise selected H06/H07 on this endpoint")
    parser.add_argument("--handoff", action="store_true", help="supervise H08")
    args = parser.parse_args(argv)
    if not set(args.cases) <= set(CASES) or not 6 <= args.seconds <= 900:
        parser.error("choose H01 through H08 and 6–900 seconds")
    args.cases = [c for c in CASES if not args.cases or c in args.cases]
    if bool(args.source) != bool(args.plan) or (args.source and
            ("H05" not in args.cases or not args.signed_ios)):
        parser.error("H05 requires --source, --plan and --signed-ios together")
    if args.target and (not {"H06", "H07"}.intersection(args.cases)
                        or args.target == "iphone" and not args.signed_ios):
        parser.error("select H06 or H07 and use --signed-ios for iphone")
    if args.handoff and "H08" not in args.cases:
        parser.error("select H08 for handoff")
    return args


def invoke(group, args, write):
    common = ["--config", str(args.config)]
    timed = common + ["--seconds", str(args.seconds)]
    signed = ["--signed-ios"] if args.signed_ios else []
    case = group[0]
    if case in ("H01", "H02"):
        # A live preflight is a superset of inventory. H01 alone stays passive.
        sync = "H02" in group
        rows = h.evaluate(args.config, sync=sync, signed=sync and args.signed_ios)
        status, code = h.outcome(rows)
        for name in group:
            write(name, rows, status, code)
        return code
    if case in observe.KINDS:
        return observe.main(timed + ["--tablet"] + signed, write)
    if case == "H05":
        return messages.main(common + signed + ["--source", args.source, "--plan", str(args.plan), "--arm"], write)
    if case in ("H06", "H07"):
        return lifecycle.main(timed + ["--case", case, "--target", args.target, "--supervised"]
                              + (signed if args.target == "iphone" else []), write)
    return toolkit.main(timed + (["--supervised"] if args.handoff else []), write)


def run(args, sha, launch=invoke):
    results = {c: dict(status=h.SKIP, reason="not selected") for c in CASES}
    safe = True
    for batch in (CASES[:2], CASES[2:4], *[(c,) for c in CASES[4:]]):
        group = [c for c in batch if c in args.cases]
        if not group:
            continue
        case = group[0]
        if not safe:
            for c in group:
                results[c] = dict(status=h.SKIP, reason="earlier interruption or unverified restoration")
            continue
        active = case in ("H05", "H06", "H07") or (case == "H08" and args.handoff)
        if (case == "H05" and not args.source or case in ("H06", "H07") and not args.target
                or active and not (sys.stdin.isatty() and sys.stdout.isatty())):
            results[case] = dict(status=h.BLOCKED, reason="attended opt-in required")
            continue
        pending = {}
        expected = set(observe.KINDS) if case in observe.KINDS else set(group)

        def collect(name, rows, status, code):
            if name not in expected or name in pending:
                raise ValueError
            actual, checks = classify(rows, inventory(name, args), sha)
            if actual != status or type(code) is not int or CODES[actual] != code:
                raise ValueError
            pending[name] = dict(status=actual, checks=checks)
            return code

        print("Checking", *group, flush=True)
        try:
            code = launch(group, args, collect)
            if pending.keys() != expected or type(code) is not int or code != CODES[overall(expected, pending)]:
                raise ValueError
            for c in group:
                results[c] = pending[c]
            if active and results[case]["status"] != h.PASS:
                safe = False
        except (KeyboardInterrupt, Exception) as error:  # No raw device or SDK exception in reports.
            safe = False
            for c in group:
                results[c] = dict(status=h.BLOCKED, reason="interrupted" if isinstance(error, KeyboardInterrupt)
                                  else "missing, inconsistent or unavailable runner evidence")
            if active:
                print("Check original bench restoration before continuing.")
    return results


def main(argv=None):
    args = options(argv)
    try:
        invocation = report_paths.reserve(h.ROOT)
        out = invocation.folder
        status, sha = h.probe(h.checkout)
        if status != h.PASS or not re.fullmatch("[0-9a-f]{40}", sha):
            sha = None
            results = {c: dict(status=h.BLOCKED if c in args.cases else h.SKIP,
                               reason="clean checkout required") for c in CASES}
        else:
            def checked_config():
                h.require(args.config.stat().st_size <= 16384, "oversized mapping")
                raw = args.config.read_bytes()
                h.require(h.mapping(json.loads(raw))[0] == h.PASS, "invalid mapping")
                return h.PASS, raw

            valid, original = h.probe(checked_config)
            def guarded(group, options, collect):
                if valid != h.PASS or h.probe(checked_config) != (valid, original):
                    raise ValueError
                return invoke(group, options, collect)

            results = run(args, sha, guarded)
        status = overall(args.cases, results)
        report = dict(schema=1, **invocation.metadata, utc=datetime.now(timezone.utc).isoformat(), checkout_sha=sha, selected=args.cases, status=status,
                      exit_code=CODES[status], cases=results, target=args.target, source=args.source)
        heading = f"{out.name} • {invocation.started.isoformat()}"
        checkout = f"Checkout: {sha}"
        lines = [heading, f"Selected cases: {status}", checkout]
        for c, result in results.items():
            section = [f"{c} {result['status']} " + result.get("reason", "")]
            section.extend(f"  {key}: {value}" for key, value in result.get("checks", {}).items())
            lines.extend(section)
            if c in args.cases:
                item = dict(invocation.metadata, schema=1, case=c, checkout_sha=sha,
                            utc=report["utc"], **result)
                text = "\n".join([heading, checkout, *section]) + "\n"
                report_paths.save(invocation.case_folder(c), item, text)
        summary = "\n".join(lines) + "\n"
        report_paths.save(out, report, summary)
        print(summary, out.relative_to(h.ROOT))
        return report["exit_code"]
    except OSError:
        print("Suite report unavailable", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
