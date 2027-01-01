"""Local H01–H08 launcher. No action flags means observation only."""
import argparse
from hil_progress import emit
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import report_paths
import active as automation

import lifecycle
import messages
import observe
import preflight as h
import toolkit

CASES = tuple(f"H{i:02}" for i in range(1, 9))
BASE = {"checkout", "mapping", "host", "dashboard receiver", "backend build"}
DEVICE = {"tablet": {"Android USB", "Android BLE Berry"},
          "iphone": {"iOS wired", "iOS BLE TIFF"}, "dashboard": set()}
SYNC = h.INVENTORY | h.LIVE
WINDOW = {"checkout", "mapping", "backend build", "subscription", "final listener",
          "dashboard tiff", "dashboard berry", "tablet cross-check", "iPhone cross-check"}
CODES = {h.PASS: 0, h.FAIL: 1, h.BLOCKED: 2}


def inventory(case, args):
    if case == "H01":
        return h.INVENTORY
    if case == "H02":
        return SYNC
    if case in observe.KINDS:
        return WINDOW
    if case == "H05":
        return SYNC | {"challenge"} | {
            f"{args.source} {'submit' if role == args.source else 'receive'} {role}"
            for role in messages.ROLES}
    if case in ("H06", "H07"):
        if args.target == "both":
            return {f"{t}: {key}" for t in ("tablet", "iphone")
                    for key in BASE | DEVICE[t] | {f"{t} {stage}" for stage in lifecycle.STAGES}}
        return BASE | DEVICE[args.target] | {f"{args.target} {s}" for s in lifecycle.STAGES}
    return {"checkout", *toolkit.STAGES}


# Only fixed text may leave the evidence parser. Never interpolate a device response.
GUIDANCE = {
    "XCTest automation timed out; unlock and check Settings > Developer > Enable UI Automation":
        "XCTest automation timed out. Unlock the iPhone and check Settings > Developer > Enable UI Automation.",
    "submission unavailable or unconfirmed; never resend": "Check the dashboard session and chat. Do not retry this case.",
    "receiver did not recover": "Check the saved receiver, power and Bluetooth link before another test.",
    "start the verified bench on this revision": "Use the same clean revision for both the verified launcher and suite.",
    "local HIL configuration requires the original installed Handheld plan":
        "Provide the trusted original Handheld.xctestrun for the installed runner.",
    "original physical Handheld plan required": "Use the original device plan, not a prepared copy.",
    "unlock the wired iPhone": "Unlock the wired iPhone and keep Tracking or Status visible.",
    "XCTest unavailable, check signing, trust and unlock": "Check the signed runner, device trust and unlock.",
    "live iPhone peer differs from assignment": "Check the connected handheld against the assigned node.",
    "no new independently timed GPS packet within observation window":
        "Check the source fix clock and allow a longer GPS observation window.",
    "show connected Tracking with hiking inactive": "Open connected Tracking with Hiking Mode stopped.",
    "physical XCTest timed out": "XCTest timed out. Check the wired connection, unlock and foreground screen.",
    "incomplete XCTest counts": "XCTest was skipped or incomplete. Check the foreground screen and signed runner.",
    "expected one passing physical test": "No single passing XCTest. Check the foreground screen and runner.",
    "live localID and Disconnect require signed UI evidence": "Use --signed-ios with connected Tracking open.",
    "signed Status not requested": "Use --signed-ios with the opposite profile expanded on Status.",
    "no matching expanded Status evidence": "Expand the opposite profile on Status and wait for a new report.",
    "tablet unavailable or not requested": "Check USB debugging, installed build and the tablet Status screen.",
    "registered sender unavailable": "Check the registered tracker and receiver subscription.",
    "no accepted report": "Wait for a new tracker report and allow a longer observation window.",
    "no distinct packet after baseline": "Wait for a different packet ID after the initial reading.",
    "no live packet ID": "Wait for a live packet with an ID rather than a cached reading.",
    "invalid or unavailable measurement": "Check the GPS fix or battery measurement on the sender.",
    "fix, sample or receipt clock unconfirmed": "Check device clocks and source timestamps.",
    "baseline, stale or reordered report": "Wait for a newer source report and check clock synchronisation.",
    "no settled baseline": "Check the dashboard subscription and allow a longer observation window.",
    "no verified bench launch for the listening process": "Check that the dashboard used the verified bench launcher.",
    "service evidence changed": "Check whether the dashboard restarted during observation.",
    "attended handoff required": "Read the exclusive handoff procedure before using --handoff.",
    "check prerequisites and device build": "Check the earlier preflight rows and installed build.",
    "tool missing": "Check Xcode command line tools and Android platform tools on PATH.",
    "dirty checkout": "Run from a clean checkout.",
}
CHECK_HINTS = {
    "checkout": "Check Git revision and working tree.",
    "mapping": "Check private configuration, file permissions and distinct receiver roles.",
    "host": "Run on the configured Mac.",
    "Android USB": "Check wired ADB authorisation and tablet build.",
    "iOS wired": "Check iPhone pairing, unlock and installed build.",
    "Android BLE Berry": "Open Tracking and verify the connected tablet handheld.",
    "iOS BLE TIFF": "Verify signed runner, foreground Tracking and connected iPhone handheld.",
    "dashboard receiver": "Check the active dashboard subscription and assigned Wi-Fi receiver.",
    "backend build": "Check the dashboard API, verified listener and source receipt.",
    "subscription": "Check dashboard connectivity and subscription.",
    "tablet cross-check": "Verify the expanded Status row and its report ages.",
    "iPhone cross-check": "Verify signed XCTest and expanded Status with current reports.",
    "challenge": "Check the private plan, receiver identities and supervised challenge prerequisites.",
    "dashboard": "Verify the dashboard listener, database, lock and sole Wi-Fi worker.",
    "release": "Confirm exclusive access before continuing the supervised handoff.",
    "recording": "Check the recorder session and wait for eligible tracker positions.",
    "finalisation": "Verify the CSV closed and the receiver socket was released.",
    "final listener": "Verify the original dashboard and source are still active.",
    "restoration": "Check original dashboard ownership and receiver before continuing.",
}


def guidance(row):
    if row["status"] == h.PASS:
        return "Required evidence verified."
    if row["detail"] in GUIDANCE:
        return GUIDANCE[row["detail"]]
    if row["status"] == h.SKIP:
        return "Resolve earlier missing prerequisites before retrying."
    name = row["check"]
    if name.endswith(" restoration"):
        return CHECK_HINTS["restoration"]
    if " submit " in name or " receive " in name:
        return "Verify the assigned chat, sender and fresh receipt. Do not resend automatically."
    if name.startswith("dashboard "):
        return CHECK_HINTS.get(name, "Verify the registered sender and allow time for fresh reports.")
    return CHECK_HINTS.get(name, "Check the case prerequisites and required evidence in the hardware guide.")


def classify(rows, expected, sha):
    """Recompute rather than trusting an exit code. Never copy raw detail into summaries."""
    checks = {}
    for row in rows:
        key, status = row["check"], row["status"]
        if key == "Mesh Toolkit" and expected in (h.INVENTORY, SYNC) and status == h.NA and row["required"] is False:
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
    parser.add_argument("--config", type=Path, help="override local HIL mapping")
    parser.add_argument("--auto-tabs", action="store_true", help="select Tracking and Status for H02–H04")
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--signed-ios", action="store_true")
    parser.add_argument("--source", choices=messages.ROLES, help="H05 attended source, requires --plan")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--connect-saved", action="store_true", help="allow one initial saved Retry on H02")
    parser.add_argument("--automatic", action="store_true", help="arm selected H05–H08 actions with explicit plan, target or handoff")
    parser.add_argument("--target", choices=[*DEVICE, "both"], help="supervise selected H06/H07 on this endpoint")
    parser.add_argument("--handoff", action="store_true", help="supervise H08")
    args = parser.parse_args(argv)
    import private_paths
    private_paths.configure(parser, args)
    if not set(args.cases) <= set(CASES) or not 6 <= args.seconds <= 900:
        parser.error("choose H01 through H08 and 6–900 seconds")
    args.cases = [c for c in CASES if not args.cases or c in args.cases]
    if args.connect_saved and (not args.automatic or "H02" not in args.cases or not args.signed_ios):
        parser.error("--connect-saved requires automatic signed H02")
    if args.automatic:
        args.auto_tabs = True
        if "H05" in args.cases and (args.source != "dashboard" or not args.plan or not args.signed_ios):
            parser.error("automatic H05 requires --source dashboard --plan FILE --signed-ios")
        if {"H06", "H07"}.intersection(args.cases) and (args.target not in ("tablet", "iphone", "both")
                or args.target != "tablet" and not args.signed_ios):
            parser.error("choose --target tablet, iphone or both and enable signed iOS where used")
        if "H08" in args.cases and not args.handoff:
            parser.error("automatic H08 requires --handoff")
    elif args.target == "both":
        parser.error("both requires --automatic")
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
        key = automation.saved.set(sync and args.connect_saved and automation.enabled.get())
        try:
            rows = h.evaluate(args.config, sync=sync, signed=sync and args.signed_ios)
        finally:
            automation.saved.reset(key)
        # Score shared evidence once per contract. Never infer scope from missing rows.
        statuses = {}
        for name in group:
            evidence = rows if name == "H02" else [r for r in rows if r["check"] not in h.LIVE]
            status, code = h.outcome(evidence, sync=name == "H02")
            write(name, evidence, status, code)
            statuses[name] = {"status": status}
        return CODES[overall(group, statuses)]
    if case in observe.KINDS:
        return observe.main(timed + ["--tablet"] + signed, write)
    if case == "H05":
        return messages.main(common + signed + ["--source", args.source, "--plan", str(args.plan), "--arm"], write)
    if case in ("H06", "H07"):
        if args.target == "both":
            return paired(case, timed, write)
        return lifecycle.main(timed + ["--case", case, "--target", args.target, "--supervised"]
                              + (signed if args.target == "iphone" else []), write)
    return toolkit.main(timed + (["--supervised"] if args.handoff else []), write)


def paired(case, timed, write):
    """Preserve both complete inventories. No second disruption after an incomplete first."""
    rows = []
    sha = h.checkout()[1]
    for target in ("tablet", "iphone"):
        captured = []
        def collect(name, evidence, status, code):
            expected = inventory(case, argparse.Namespace(target=target))
            actual, checks = classify(evidence, expected, sha)
            if (captured or name != case or actual != status or CODES[status] != code
                    or checks.keys() != expected):
                raise ValueError
            captured.append(code)
            rows.extend(dict(r, check=target + ": " + r["check"]) for r in evidence)
            return code
        command = timed + ["--case", case, "--target", target, "--supervised"]
        code = lifecycle.main(command + (["--signed-ios"] if target == "iphone" else []), collect)
        if captured != [code]:
            raise ValueError
        if code:
            break
    outcome, _ = classify(rows, inventory(case, argparse.Namespace(target="both")), sha)
    return write(case, rows, outcome, CODES[outcome])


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
                results[c] = dict(status=h.SKIP, reason="earlier prerequisite, interruption or unverified restoration")
            continue
        active = case in ("H05", "H06", "H07") or (case == "H08" and args.handoff)
        if (case == "H05" and not args.source or case in ("H06", "H07") and not args.target
                or active and not getattr(args, "automatic", False) and not (sys.stdin.isatty() and sys.stdout.isatty())):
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
            reasons = {row["check"]: guidance(row) for row in rows if row["required"]}
            if name in group:
                for key, value in checks.items():
                    emit(f"{name} · {key} · {value} · {reasons[key]}", "check" if value == h.PASS else "attention")
            pending[name] = dict(status=actual, checks=checks, reasons=reasons)
            return code

        emit(" ".join(group), "running")
        print("Checking", *group, flush=True)
        try:
            code = launch(group, args, collect)
            if pending.keys() != expected or type(code) is not int or code != CODES[overall(expected, pending)]:
                raise ValueError
            for c in group:
                results[c] = pending[c]
            if getattr(args, "automatic", False) and "H02" in group and results["H02"]["status"] != h.PASS:
                safe = False
            if active and results[case]["status"] != h.PASS:
                safe = False
        except (KeyboardInterrupt, Exception) as error:  # No raw device or SDK exception in reports.
            safe = False
            for c in group:
                results[c] = dict(status=h.BLOCKED, reason="interrupted" if isinstance(error, KeyboardInterrupt)
                                  else "missing, inconsistent or unavailable runner evidence")
            if active:
                print("Check original bench restoration before continuing.")
        for key in group:
            emit(key + " " + results[key]["status"], "case")
    return results


def main(argv=None):
    args = options(argv)
    try:
        invocation = report_paths.reserve(h.ROOT)
        out = invocation.folder
        emit(out.name, "folder")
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
                invocation.activate("H02" if "H02" in group else group[0])
                import navigation
                token = navigation.automatic.set(options.auto_tabs and (group[0] in CASES[:4] or automation.enabled.get()))
                try:
                    return invoke(group, options, collect)
                finally:
                    navigation.automatic.reset(token)

            try:
                config = json.loads(original) if valid == h.PASS and getattr(args, "automatic", False) else None
                if getattr(args, "automatic", False) and not config:
                    raise ValueError
                with automation.session(args, config):
                    results = run(args, sha, guarded)
            except (Exception, KeyboardInterrupt):
                results = {c: dict(status=h.BLOCKED if c in args.cases else h.SKIP,
                                   reason="check active run lock, mapping, plan, password pipe and admin grant")
                           for c in CASES}
        status = overall(args.cases, results)
        report = dict(schema=1, **invocation.metadata, utc=datetime.now(timezone.utc).isoformat(), checkout_sha=sha, selected=args.cases, status=status,
                      exit_code=CODES[status], cases=results, target=args.target, source=args.source)
        heading = f"{out.name} • {invocation.started.isoformat()}"
        checkout = f"Checkout: {sha}"
        lines = [heading, f"Selected cases: {status}", checkout]
        for c, result in results.items():
            section = [f"{c} {result['status']} " + result.get("reason", "")]
            section.extend(f"  {key}: {value} — {result['reasons'][key]}"
                           for key, value in result.get("checks", {}).items())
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
