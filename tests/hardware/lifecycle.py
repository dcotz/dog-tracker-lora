"""H06/H07 manual observations or explicitly armed mobile operations."""
import active
import argparse
from hil_progress import emit
from dataclasses import dataclass
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import select
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

import bench_server as bench
import mobile
import observe
import preflight as h

STAGES = ("baseline", "interruption", "recovery", "retention", "fresh traffic", "restoration")


class Contradiction(Exception):
    """Only fixed diagnostics, never raw UI or service data."""


def verify(condition, reason):
    if not condition:
        raise Contradiction(reason)


def checked(fn):
    try:
        return h.probe(fn)
    except Contradiction as exc:
        return h.FAIL, str(exc)
    except subprocess.SubprocessError:
        return h.BLOCKED, "process evidence unavailable"


def prompt(message):
    h.require(sys.stdin.isatty() and sys.stdout.isatty(), "interactive terminal required")
    print(message, "Type READY within 90 seconds.", flush=True)
    h.require(select.select([sys.stdin], [], [], 90)[0] and sys.stdin.readline().strip() == "READY",
              "operator confirmation missing")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def tracking(raw, expected):
    xml, end, tail = raw.partition("</hierarchy>")
    h.require(end and "<" not in tail and "<!" not in xml, "incomplete tablet hierarchy")
    nodes = list(ET.fromstring(xml + end).iter("node"))
    h.require(nodes and all(n.get("package") == h.ANDROID for n in nodes), "wrong foreground")
    buttons = [n.get("text") for n in nodes if n.get("class") == "android.widget.Button"]
    verify("Stop Hiking Mode" not in buttons, "hike active")
    h.require("Start Hiking Mode" in buttons and "Cancel" not in buttons, "show idle Tracking")
    texts = [n.get("text") for n in nodes if n.get("text")]
    index = h.unique(i for i, t in enumerate(texts) if t == "Handheld receiver")
    if texts[index+1] == "Disconnected" and "Scan for receivers" in buttons and "Disconnect" not in buttons:
        return False
    status, reason = h.tablet_screen(raw, expected)
    verify(status == h.PASS, reason)
    return True


def ios_rows(config, method, prefix):
    log = mobile.physical_test(config, method)
    log = mobile.xcproof.payload(log, method)
    return [line[len(prefix):] for line in log.splitlines() if line.startswith(prefix)]


@dataclass(frozen=True)
class Profile:
    identity: str
    receipt: str | dict
    saved: bool


def tablet_profile(raw, config, window, before, after, retained):
    pos = observe.android_rows(raw, config)["position"]
    labels = [n.get("text", "") for n in ET.fromstring(raw.partition("</hierarchy>")[0] + "</hierarchy>").iter("node")]
    title = h.unique(t for t in labels if t.endswith(" · " + config["tiff_node"]))
    date = pos.splitlines()[0].removeprefix("Last position • ").removesuffix(" · Saved")
    h.require(date and date != "Never received" and pos.startswith("Last position • "), "missing last position")
    if not retained:
        h.require(observe.matches(pos, "position", window.accepted["tiff", "position"],
                                  window.start, before, after), "no corroborating tablet GPS clocks")
    return Profile(digest(title), digest(date), " · Saved" in pos)


def iphone_profile(rows, config, window, before, after, retained):
    valid = []
    for row in rows:
        stamp, local, sender, gps, _, name, date, flag, end = row.split("|")
        if sender != digest(stamp + config["berry_node"]):
            continue
        verify(local == digest(stamp + config["tiff_node"]), "wrong iPhone peer")
        begin, finish = int(stamp)/1000, int(end)/1000
        h.require(before-1 <= begin <= finish <= after+1 and finish-begin <= 5 and
                  all(re.fullmatch("[0-9a-f]{64}", v) for v in (name, date))
                  and flag in ("current", "saved"), "invalid iPhone snapshot")
        if not retained:
            h.require(flag == "current" and re.fullmatch(r"\d{1,2}s,\d{1,2}s,\d{1,2}s", gps),
                      "iPhone requires current second-resolution GPS clocks")
            phone, source, radio = (int(part[:-1]) for part in gps.split(","))
            report = window.accepted["berry", "position"]
            h.require(observe.fresh((phone, radio, source), report, window.start, begin, finish)
                      and finish - report["source"] <= window.max_age, "iPhone GPS clocks differ")
        valid.append(Profile(name, date, flag == "saved"))
    return h.unique(valid)


def persisted(old, new, mobile_app):
    verify(old.identity == new.identity, "registered profile changed")
    if old.receipt != new.receipt:
        if not mobile_app:
            for key, previous in old.receipt.items():
                current = new.receipt.get(key)
                verify(current is not None, "saved report lost")
                verify(current.get("id") != previous.get("id") and
                       current.get("imported", 0) > previous["imported"], "saved report was rewritten")
        raise h.Missing("receipt changed before retention could be proven")
    verify(not mobile_app or new.saved, "old mobile receipt shown as live after restart")


def transitions(case, old, new):
    pid, generation = old
    current, session = new
    verify((pid == current) == (case == "H06"), "unexpected process continuity")
    if generation:
        verify(session and session != generation, "old subscription reused")


def app_pid(config, target):
    if target == "tablet":
        rows = h.run("adb", "-s", config["tablet_serial"], "shell", "ps", "-A").splitlines()
        h.require(rows[0].split()[1] == "PID" and rows[0].split()[-1] == "NAME"
                  and any(line.split()[-1] == "init" for line in rows[1:]), "unsupported tablet process list")
        ids = [int(r.split()[1]) for r in rows[1:] if r.split()[-1] == h.ANDROID]
    else:
        result = h.core_device("device", "info", "processes", "--device", config["iphone_identifier"])
        processes = result["runningProcesses"]
        h.require(result["deviceIdentifier"] == config["iphone_identifier"]
                  and any(p["executable"].endswith("/SpringBoard") for p in processes),
                  "unsupported iPhone process list")
        ids = [p["processIdentifier"] for p in processes if p["executable"].endswith("/DogTracking.app/DogTracking")]
    if not ids:
        return None
    pid = h.unique(ids)
    h.require(type(pid) is int and pid > 0, "invalid app process")
    return pid


def owners(*args):
    result = subprocess.run(["lsof", "-nP", "-t", *args], capture_output=True, timeout=8)
    if result.returncode == 1 and not result.stdout and not result.stderr:
        return set()
    h.require(not result.returncode and not result.stderr and result.stdout, "owner lookup unavailable")
    return {int(line) for line in result.stdout.splitlines()}


def ownership(config, pid, offline=False):
    host = ipaddress.IPv4Address(config["sarn_host"])
    h.require(host.is_private, "use numeric LAN receiver endpoint")
    expected = {pid} if pid else set()
    for file in ("dashboard.sqlite3", "dashboard.lock"):
        verify(owners(str(bench.DATA / file)) == expected, "unexpected database or lock ownership")
    clients = owners(f'-iTCP@{host}:{config["sarn_port"]}', "-sTCP:ESTABLISHED")
    if offline or not pid:
        verify(not clients, "SARN connection still open")
        return
    # RadioManager isolates its sole TCP session in a spawned child.
    verify(len(clients) == 1, "missing or overlapping SARN sessions")
    worker = str(next(iter(clients)))
    verify(int(bench.command("ps", "-p", worker, "-o", "ppid=")) == pid and
           "multiprocessing.spawn" in bench.command("ps", "-p", worker, "-o", "command="),
           "SARN owner is not the dashboard radio worker")


class Bench:
    def __init__(self, config, target, seconds):
        self.config, self.target, self.seconds = config, target, seconds
        self.mobile = target != "dashboard"
        self.role = "berry" if target == "iphone" else "tiff"
        self.window = observe.Window(config, 60)
        self.port = config["port"]

    def state(self):
        state = h.read_state(self.config)
        h.require(observe.number(state["now"], time.time()-6, time.time()+1), "stale dashboard")
        radio = state["receiver"]
        if radio["connected"] is True:
            verify(radio["node"] == self.config["sarn_node"], "wrong dashboard peer")
            target = radio["target"]
            verify(target["transport"] == "wifi" and target["address"] == self.config["sarn_host"]
                   and target["port"] == self.config["sarn_port"], "unexpected endpoint")
        status, reason = h.dashboard(self.config, True, state=state)
        verify(status == h.PASS, reason)
        return state

    def tablet(self):
        serial = self.config["tablet_serial"]
        h.foreground(serial)
        return h.screen(serial)

    def connected(self):
        if self.target == "tablet":
            return tracking(self.tablet(), self.config["berry_node"])
        state = h.unique(ios_rows(self.config, "testLifecycleTracking", "H06_STATE_"))
        if state == "offline":
            return False
        verify(state == digest(self.config["tiff_node"]), "wrong iPhone peer")
        return True

    def session(self):
        revision = bench.verify(self.port)
        if hasattr(self, "revision"):
            verify(revision == self.revision, "running source changed")
        self.revision = revision
        state = self.state()
        pid = bench.listener(self.port)
        ownership(self.config, pid)
        stat = (bench.DATA / "dashboard.sqlite3").stat()
        database = stat.st_dev, stat.st_ino
        if hasattr(self, "database"):
            verify(database == self.database, "dashboard database replaced")
        self.database = database
        service = (pid, state["receiver"]["generation"], revision)
        if not self.mobile:
            return service[:2]
        if hasattr(self, "service"):
            verify(self.service == service, "reference dashboard session changed")
        self.service = service
        pid = app_pid(self.config, self.target)
        h.require(pid and self.connected(), "show connected Tracking with hiking inactive")
        return pid, None

    def profile(self, state, retained=False):
        if not self.mobile:
            profiles = state["profiles"]
            h.require(isinstance(profiles, dict), "missing profile inventory")
            verify(self.config["tiff_node"] in profiles, "required profile missing")
            identity = {}
            receipts = {}
            for node, p in profiles.items():
                verify(node == p["node"], "profile identity mismatch")
                identity[node] = [p[k] for k in ("name", "color", "kind")]
                for kind in ("position", "battery"):
                    if node == self.config["tiff_node"] and p.get(kind):
                        receipts[node, kind] = p[kind]
            verify((self.config["tiff_node"], "position") in receipts, "tracked position missing")
            return Profile(digest(json.dumps(identity, sort_keys=True)), receipts, True)
        if self.target == "tablet" and active.enabled.get():
            import navigation
            navigation.select(self.config, "Status")
        before = time.time()
        if self.target == "tablet":
            return tablet_profile(self.tablet(), self.config, self.window, before, time.time(), retained)
        rows = ios_rows(self.config, "testLifecycleProfile", "H07_ROW_")
        return iphone_profile(rows, self.config, self.window, before, time.time(), retained)

    def fresh(self, session):
        self.window.reset()  # Preserve sender-scoped seen IDs across the interruption.
        limit = time.monotonic() + self.seconds
        while time.monotonic() < limit:
            state = self.state()
            generation = self.service[1] if self.mobile else session[1]
            verify(state["receiver"]["generation"] == generation, "unexpected session change")
            self.window.sample(state, time.time())
            if (self.role, "position") in self.window.accepted:
                profile = self.profile(state)
                h.require(time.monotonic() <= limit, "fresh observation outside deadline")
                return profile
            time.sleep(min(3, max(0, limit-time.monotonic())))
        raise h.Missing("no new independently timed GPS packet within observation window")

    def absent(self):
        if self.mobile:
            return app_pid(self.config, self.target) is None
        result = subprocess.run(["lsof", "-nP", "-iTCP:" + str(self.port), "-sTCP:LISTEN"],
                                capture_output=True, timeout=8)
        return result.returncode == 1 and not result.stderr and not result.stdout

    def loss(self, case, previous_pid):
        if case == "H07":
            verify(self.absent(), "process exit not observed")
            if not self.mobile:
                exited = subprocess.run(["ps", "-p", str(previous_pid), "-o", "pid="],
                                        capture_output=True, timeout=8)
                verify(exited.returncode == 1 and not exited.stdout.strip() and not exited.stderr,
                       "previous dashboard process exit not proven")
                ownership(self.config, None)
        elif self.mobile:
            verify(not self.connected(), "disconnected state not observed")
        else:
            state = h.read_state(self.config)
            h.require(observe.number(state["now"], time.time()-6, time.time()+1), "stale offline state")
            radio = state["receiver"]
            ownership(self.config, bench.listener(self.port), offline=True)
            verify(radio["connected"] is False and radio["switching"] is False
                   and radio["target"] is None and radio["generation"] is None
                   and radio["status"] == "No receiver configured", "offline state not observed")


def guided(bench_test, case, supervised, stages):
    """Observe one endpoint. READY advances the checklist but cannot satisfy an assertion."""
    b = bench_test
    emit(f"{b.target} · checking profile, receiver and fresh GPS baseline")
    auto = active.enabled.get()
    if auto:
        h.require(b.target in ("tablet", "iphone") and supervised, "mobile target required")
        active.tracking(b)
    old = b.session()
    if b.mobile and not auto:
        h.require(supervised, "operator required for Status and Tracking transitions")
        prompt("Show Status with the opposite tracker expanded. Do not change any settings.")
    previous = b.fresh(old)
    if auto:
        active.tracking(b)
    elif b.mobile:
        prompt("Return to idle Tracking with the same connected receiver.")
    verify(b.session() == old, "baseline session changed")
    stages["baseline"] = h.PASS, "verified process, peer, profile and fresh GPS clocks"
    if not supervised:
        return

    stage = "interruption"
    if case == "H06":
        action = "Use only Disconnect on this endpoint. Wait for the settled offline state."
    elif b.mobile:
        action = "Close only Dog Tracking normally. Leave it closed for the process check."
    else:
        action = "Stop only the managed bench dashboard via its owner. Wait for listener exit."
    restore = ("Restore only the original app and handheld. Show idle connected Tracking."
               if b.mobile else "Restore the original dashboard and SARN via its owner. Never start a second client.")
    if not auto:
        prompt("Confirm you can restore the original session. No action yet.")
    verify(b.session() == old, "session changed before interruption")
    h.require(0 <= time.time() - b.window.accepted[b.role, "position"]["fix"] <= 60,
              "fresh baseline expired before action")
    recovery_attempted = False
    try:
        if auto:
            emit(f"{b.target} · requesting disconnect" if case == "H06" else f"{b.target} · stopping app")
            active.interrupt(b, case, old[0])
        else:
            prompt(action)
        b.loss(case, old[0])
        stages[stage] = h.PASS, "observed process exit" if case == "H07" else "observed settled offline state"
        stage = "recovery"
        limit = time.monotonic() + 180
        if auto:
            recovery_attempted = True
            emit(f"{b.target} · restoring the original session and checking for new traffic")
            active.recover(b)
        else:
            prompt(restore)
        new = b.session()
        transitions(case, old, new)
        h.require(time.monotonic() <= limit, "recovery exceeded 180 seconds")
        stages[stage] = h.PASS, "same assigned peer with expected process and session transition"
        stage = "retention"
        if b.mobile and not auto:
            prompt("Show the same expanded Status profile again.")
        retained = b.profile(b.state(), retained=True)
        if case == "H07":
            persisted(previous, retained, b.mobile)
        else:
            verify(previous.identity == retained.identity, "profile changed after disconnect")
        stages[stage] = h.PASS, "profile and saved receipt retained" if case == "H07" else "profile retained"
        stage = "fresh traffic"
        live = b.fresh(new)
        verify(live.identity == previous.identity, "profile changed during recovery")
        stages[stage] = h.PASS, "new GPS fix, packet and receipts after restored baseline"
    except KeyboardInterrupt:
        stages[stage] = h.BLOCKED, "operator interrupted"
    except (Contradiction, h.Missing, OSError, subprocess.SubprocessError, ValueError, KeyError,
            IndexError, TypeError, AttributeError, ET.ParseError) as error:
        if isinstance(error, (Contradiction, h.Missing)):
            stages[stage] = (h.FAIL if isinstance(error, Contradiction) else h.BLOCKED), str(error)
        else:
            stages[stage] = h.BLOCKED, "observation unavailable"
    finally:
        def restored():
            if auto:
                if not recovery_attempted:
                    active.recover(b)
                active.tracking(b)
            elif b.mobile or stages["recovery"][0] != h.PASS:
                prompt(restore)
            final = b.session()
            if stages["recovery"][0] == h.PASS:
                verify(final == new, "unexpected further restart or reconnect")
            return h.PASS, "original assigned receiver ready"

        try:
            stages["restoration"] = checked(restored)
        except KeyboardInterrupt:
            stages["restoration"] = h.BLOCKED, "restoration check interrupted"
        if stages["restoration"][0] != h.PASS:
            print("RESTORATION UNCONFIRMED.", restore, file=sys.stderr)


def run_case(b, case, supervised):
    stages = {key: (h.SKIP, "prerequisite not met") for key in STAGES}

    def attempt():
        guided(b, case, supervised, stages)
        return h.PASS, "observed"

    result = checked(attempt)
    if result[0] != h.PASS:
        key = "interruption" if stages["baseline"][0] == h.PASS else "baseline"
        stages[key] = result
    return stages


def verdict(stages):
    if any(result[0] == h.FAIL for result in stages.values()):
        return h.FAIL, 1
    if set(stages) == set(STAGES) and all(result[0] == h.PASS for result in stages.values()):
        return h.PASS, 0
    return h.BLOCKED, 2


def main(argv=None, write=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="override local HIL mapping")
    parser.add_argument("--case", choices=("H06", "H07"), required=True)
    parser.add_argument("--target", choices=("dashboard", "tablet", "iphone"), required=True)
    parser.add_argument("--seconds", type=int, default=180, help="per fresh GPS observation window")
    parser.add_argument("--supervised", action="store_true")
    parser.add_argument("--signed-ios", action="store_true")
    args = parser.parse_args(argv)
    import private_paths
    private_paths.configure(parser, args)
    if not 5 <= args.seconds <= 900 or (args.signed_ios and args.target != "iphone"):
        parser.error("use 5–900 seconds and signed XCTest only for the iPhone target")
    if write is None:
        write = h.new_writer(case=args.case)
    initial = checked(lambda: (h.PASS, args.config.read_bytes()) if args.config.stat().st_size <= 16384
                      else (h.BLOCKED, None))
    rows = h.evaluate(args.config, sync=True, signed=args.signed_ios)
    names = {"checkout", "host", "mapping", "dashboard receiver", "backend build"}
    names.update({"iphone": {"iOS wired", "iOS BLE TIFF"}, "tablet": {"Android USB", "Android BLE Berry"},
                  "dashboard": set()}[args.target])
    rows = [r for r in rows if r["check"] in names]
    stages = {key: (h.SKIP, "preflight incomplete") for key in STAGES}
    if len(rows) == len(names) and all(r["status"] == h.PASS for r in rows):
        def load():
            h.require(initial[0] == h.PASS and initial[1] == args.config.read_bytes(),
                      "mapping changed during preflight")
            config = json.loads(initial[1])
            h.require(h.mapping(config)[0] == h.PASS, "check private mapping")
            return h.PASS, Bench(config, args.target, args.seconds)
        status, value = checked(load)
        if status == h.PASS:
            stages = run_case(value, args.case, args.supervised)
        else:
            stages["baseline"] = status, value
    rows.extend(observe.row(args.target + " " + name, outcome) for name, outcome in stages.items())
    status, code = verdict(stages)
    if any(r["status"] == h.FAIL for r in rows):
        status, code = h.FAIL, 1
    return write(args.case, rows, status, code)


if __name__ == "__main__":
    raise SystemExit(main())
