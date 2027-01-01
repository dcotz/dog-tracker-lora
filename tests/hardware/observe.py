"""H03/H04 passive, bounded dashboard observations and optional Android corroboration."""
import argparse
from hil_progress import emit
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import subprocess
import time
import xml.etree.ElementTree as ET

import bench_server
import preflight as h
import mobile

ROLES = ("tiff", "berry")
KINDS = {"H03": "position", "H04": "battery"}


def number(value, low, high):
    return type(value) in (int, float) and low <= value <= high and math.isfinite(value)


def valid_value(kind, row):
    if kind == "battery":
        level = row.get("level")
        return (row.get("powered") is False and type(level) is int and 0 <= level <= 100 or
                row.get("powered") is True and "level" in row and level is None)
    lat, lon = row.get("lat"), row.get("lon")
    return (number(lat, -90, 90) and number(lon, -180, 180) and (lat, lon) != (0, 0)
            and row.get("fixType", 3) not in (0, 1) and row.get("fixQuality", 1) != 0)


class Window:
    """An observation interval cannot span a lost or replaced subscription."""
    def __init__(self, config, max_age):
        self.config = config
        self.max_age = max_age
        self.seen = set()
        self.signed = False
        self.phone_error = "no matching signed Status evidence"
        self.reset()

    def reset(self):
        self.generation = self.start = self.last = None
        self.water = {}
        self.accepted = {}
        self.notes = {}
        self.proof = {}
        self.tablet = {}
        self.berry = {kind: [] for kind in KINDS.values()}
        self.phone = {}

    def sample(self, state, now):
        generation = state["receiver"]["generation"]
        stamp = state["now"]
        h.require(number(stamp, now - 6, now + 1) and isinstance(state["profiles"], dict),
                  "invalid dashboard snapshot")
        if self.generation != generation or stamp <= self.last:
            self.reset()
            self.generation, self.start = generation, stamp
        self.last = stamp
        for role in ROLES:
            node = self.config[role + "_node"]
            profile = state["profiles"].get(node)
            for kind in KINDS.values():
                key = role, kind
                if not isinstance(profile, dict) or profile.get("node") != node:
                    self.accepted.pop(key, None)
                    self.notes[key] = "registered sender unavailable"
                    if role == "tiff":
                        self.tablet.pop(kind, None)
                    else:
                        self.berry[kind].clear()
                        self.phone.pop(kind, None)
                    continue
                row = profile.get(kind)
                if not isinstance(row, dict):
                    self.notes[key] = "no accepted report"
                    continue
                self.record(key, row, stamp)

    def record(self, key, row, now):
        role, kind = key
        packet = row.get("id")
        source = row.get("fix" if kind == "position" else "source")
        clocks = source, row.get("rx"), row.get("imported")
        previous = self.water.get(key, (self.start,) * 3)
        self.water[key] = tuple(max(old, t) if number(t, 1577836800, now) else old
                                for old, t in zip(previous, clocks))
        if type(packet) is not int or not 0 < packet <= 0xffffffff:
            self.notes[key] = "no live packet ID"
            return
        if (role, packet) in self.seen:
            self.notes.setdefault(key, "no distinct packet after baseline")
            return
        self.seen.add((role, packet))
        if not valid_value(kind, row):
            self.notes[key] = "invalid or unavailable measurement"
        elif not all(number(t, 1577836800, now) for t in clocks) or not number(row.get("source"), 1577836800, now) or row["source"] != source:
            self.notes[key] = "fix, sample or receipt clock unconfirmed"
        elif not all(t > old and now - t <= self.max_age for t, old in zip(clocks, previous)):
            self.notes[key] = "baseline, stale or reordered report"
        else:
            emit(f"Fresh {kind} · {role} · source age {now-source:.1f}s · RX age {now-clocks[1]:.1f}s", "check")
            self.accepted[key] = row
            if role == "berry":
                self.berry[kind].append(row)
            self.proof[key] = f"fresh report at +{now-self.start:.1f}s, source age {now-source:.1f}s, RX age {now-clocks[1]:.1f}s"


def android_rows(raw, config):
    """Use only the ready Status header and the expanded opposite tracker row."""
    xml, end, tail = raw.partition("</hierarchy>")
    h.require(end and "<" not in tail and "<!" not in xml and len(raw) <= 2_000_000,
              "unsupported Status screen")
    root = ET.fromstring(xml + end)
    nodes = list(root.iter("node"))
    h.require(root.tag == "hierarchy" and nodes and all(n.get("package") == h.ANDROID for n in nodes),
              "wrong foreground")
    visible = [n for n in nodes if n.get("text")]
    labels = [n.get("text", "") for n in visible]
    header = h.unique(i for i, t in enumerate(labels) if re.match(r"Connected(?: • \d+ records)? • Reference:", t))
    h.require(header > 0 and labels[header-1].endswith(" · " + config["berry_node"]),
              "tablet receiver not confirmed")
    start = h.unique(i for i, t in enumerate(labels) if i > header and t.endswith(" · " + config["tiff_node"]))
    fields = labels[start+1:start+4]
    h.require(len(fields) == 3, "expand the assigned profile")
    toggle = visible[start+1]
    # Samsung API 27 appends the checked state to the accessibility label.
    h.require(fields[0] in ("Show on Map", "Show on Map ON")
              and toggle.get("class") == "android.widget.Switch"
              and toggle.get("checked") == "true", "expand the assigned profile")
    return dict(battery=fields[1], position="" if labels[start+4:start+5] == ["No fix"] else fields[2])


def matches(text, kind, report, start, before, after):
    # Reject rounded minutes, cached rows and receipts predating the observation.
    if "Saved" in text or after - before > 5:
        return False
    if kind == "battery":
        value = "Powered" if report["powered"] else str(report["level"]) + "%"
        prefix = "Battery • " + value
        clock = "Sample"
    else:
        prefix, clock = "Last position • ", "GPS fix"
    parts = text.splitlines()
    if len(parts) != 3 or not parts[0].startswith(prefix) or (kind == "battery" and parts[0] != prefix):
        return False
    m = re.fullmatch(r"Phone RX (\d+)s ago · Radio RX (\d+)s ago", parts[1])
    n = re.fullmatch(clock + r" (\d+)s ago", parts[2])
    if not m or not n:
        return False
    ages = list(map(int, (*m.groups(), n[1])))
    return fresh(ages, report, start, before, after)


def fresh(ages, report, start, before, after):
    # A displayed zero is a valid second bucket, but cannot prove a baseline transition alone.
    return (0 <= after - before <= 5 and start < report["source"] <= after
            and all(0 <= age < 60 and before - age - 2 > start for age in ages)
            and before - 2 <= report["source"] + ages[2] <= after + 2)


def status_evidence(log, window, begin, end):
    """Correlate independently timed Berry observations inside the current subscription."""
    log = mobile.xcproof.payload(log, "testStatus")
    samples = {}
    for line in log.splitlines():
        if not line.startswith("H03_ROW_"):
            continue
        stamp, local, sender, gps, battery, finish = line[8:].split("|")
        def token(value):
            return hashlib.sha256((stamp + value).encode()).hexdigest()

        before, after = int(stamp)/1000, int(finish)/1000
        if not (begin <= before <= after <= end and window.start and before > window.start):
            continue
        if sender != token(window.config["berry_node"]):
            continue
        h.require(local == token(window.config["tiff_node"]), "wrong Status handheld")
        h.require(stamp not in samples, "ambiguous Status row")
        samples[stamp] = (before, after, gps, battery)
    h.require(samples, "no matching expanded Status row in window")
    matches_by_kind = {}
    for stamp, (before, after, gps, battery) in samples.items():
        for kind, field in (("position", gps), ("battery", battery)):
            parts = field.split(",")
            if len(parts) != (4 if kind == "battery" else 3) or not all(
                    re.fullmatch(r"[0-9]{1,2}s", p) for p in parts[:3]):
                continue
            phone, source, radio = (int(p[:-1]) for p in parts[:3])
            for report in window.berry[kind]:
                if not fresh((phone, radio, source), report, window.start, before, after):
                    continue
                if after - report["source"] > window.max_age:
                    continue
                if kind == "battery":
                    level = "Powered" if report["powered"] else str(report["level"]) + "%"
                    if parts[3] != hashlib.sha256((stamp + level).encode()).hexdigest():
                        continue
                matches_by_kind[kind] = "connected Status row with matching sample and receipt timing"
    return matches_by_kind


def signed_watch(window, seconds, interval, tablet):
    expected = h.source_build("apps/ios/DogTracking.xcodeproj/project.pbxproj",
                              r"MARKETING_VERSION = ([\d.]+);", r"CURRENT_PROJECT_VERSION = (\d+);")
    status, detail = h.probe(lambda: h.installed(h.ios(window.config["iphone_identifier"]), expected))
    if status != h.PASS:
        window.phone_error = detail
        return watch(window, seconds, interval, tablet)
    begin = time.time()
    with ThreadPoolExecutor(max_workers=1) as pool:
        from contextvars import copy_context
        capture = pool.submit(copy_context().run, h.probe, lambda: (h.PASS, mobile.physical_test(window.config, "testStatus")))
        result = watch(window, seconds, interval, tablet)
        end = min(begin + seconds, time.time())
        status, output = capture.result()
    if status == h.PASS:
        status, output = h.probe(lambda: (h.PASS, status_evidence(output, window, begin, end)))
    if status == h.PASS:
        window.phone = output
    else:
        window.phone_error = output
    return result


def corroborate(window, deadline):
    serial = window.config["tablet_serial"]
    h.foreground(serial)
    before = time.time()
    fields = android_rows(h.screen(serial), window.config)
    after = time.time()
    for kind, text in fields.items():
        report = window.accepted.get(("tiff", kind))
        if (report and time.monotonic() <= deadline and after-report["source"] <= window.max_age
                and matches(text, kind, report, window.start, before, after)):
            window.tablet[kind] = "connected Status row, matching source age and new receipts"


def watch(window, seconds, interval, tablet, read=h.read_state):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        def step():
            state = read(window.config)
            result = h.dashboard(window.config, True, state=state)
            if result[0] == h.PASS and time.monotonic() <= deadline:
                window.sample(state, time.time())
            return result

        result = h.probe(step)
        if result[0] != h.PASS:
            window.reset()
            if result[0] == h.FAIL:
                return result
        elif tablet and time.monotonic() < deadline and any(("tiff", k) in window.accepted and k not in window.tablet for k in KINDS.values()):
            h.probe(lambda: corroborate(window, deadline))
        if not window.signed and len(window.accepted) == 4 and (not tablet or len(window.tablet) == 2):
            break
        time.sleep(max(0, min(interval, deadline-time.monotonic())))
    if not window.start:
        return h.BLOCKED, "no settled baseline"
    elapsed = seconds - max(0, deadline - time.monotonic())
    return h.PASS, f"observed {elapsed:.1f}s, limit {seconds}s, poll {interval}s, max age {window.max_age}s"


def row(name, result):
    return dict(check=name, status=result[0], detail=result[1], required=True)


def results(window, kind, prerequisites, tablet):
    rows = prerequisites.copy()
    for role in ROLES:
        key = role, kind
        status = h.PASS if key in window.accepted else h.BLOCKED if window.start else h.SKIP
        detail = window.proof[key] if status == h.PASS else window.notes.get(key, "baseline unavailable")
        rows.append(row("dashboard " + role, (status, detail)))
    rows.append(row("tablet cross-check", (h.PASS, window.tablet[kind]) if kind in window.tablet else
                    (h.BLOCKED, "no matching expanded Status evidence") if tablet else (h.SKIP, "tablet unavailable or not requested")))
    phone = (h.BLOCKED, window.phone_error) if window.signed else (h.SKIP, "signed Status not requested")
    if kind in window.phone:
        phone = h.PASS, window.phone[kind]
    rows.append(row("iPhone cross-check", phone))
    return rows


def verdict(rows):
    required = {"checkout", "mapping", "backend build", "subscription", "final listener",
                "dashboard tiff", "dashboard berry", "tablet cross-check", "iPhone cross-check"}
    if any(r["status"] == h.FAIL for r in rows):
        return h.FAIL, 1
    if (len(rows) == len(required) and {r["check"] for r in rows} == required
            and all(r["status"] == h.PASS for r in rows)):
        return h.PASS, 0
    return h.BLOCKED, 2


def main(argv=None, write=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="override local HIL mapping")
    parser.add_argument("--seconds", type=int, default=180)
    parser.add_argument("--poll", type=int, default=5)
    parser.add_argument("--max-age", type=int, default=60)
    parser.add_argument("--tablet", action="store_true")
    parser.add_argument("--signed-ios", action="store_true")
    args = parser.parse_args(argv)
    import private_paths
    private_paths.configure(parser, args)
    if not (2 <= args.poll < args.seconds <= 3600 and 1 <= args.max_age <= 90):
        parser.error("require 2 <= poll < seconds <= 3600 and max-age 1..90")
    if write is None:
        write = h.new_writer(paired=True, case="H03")
    config = {}

    def load():
        h.require(platform.system() == "Darwin" and args.config.stat().st_size <= 16384, "check host and config")
        data = json.loads(args.config.read_text())
        result = h.mapping(data)
        if result[0] == h.PASS:
            h.require(type(data["port"]) is int and 0 < data["port"] <= 65535, "invalid dashboard port")
            config.update(data)
        return result

    def build():
        try:
            return h.PASS, "verified service " + bench_server.verify(config["port"])
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError):
            return h.BLOCKED, "unverified dashboard listener"

    def device():
        expected = h.source_build("apps/android/app/build.gradle", r"versionName '([^']+)'", r"versionCode (\d+)")
        return h.installed(h.android(config["tablet_serial"]), expected)

    window = Window(config, args.max_age)
    checks = [row("checkout", h.probe(h.checkout)), row("mapping", h.probe(load))]
    tablet = False
    if all(r["status"] == h.PASS for r in checks):
        checks.append(row("backend build", build()))
        if checks[-1]["status"] == h.PASS:
            tablet = args.tablet and h.probe(device)[0] == h.PASS
            import navigation
            if tablet and navigation.automatic.get():
                # Keep the independent dashboard and iPhone checks if navigation is blocked.
                def navigate():
                    navigation.select(config, "Status")
                    return h.PASS, "tab selected"
                tablet = h.probe(navigate)[0] == h.PASS
            window.signed = args.signed_ios
            observe = signed_watch if args.signed_ios else watch
            emit(f"Watching for new GPS and battery reports for {args.seconds}s. Keep opposite profiles expanded on Status.")
            checks.append(row("subscription", observe(window, args.seconds, args.poll, tablet)))
            if build() == (h.PASS, checks[2]["detail"]):
                checks.append(row("final listener", (h.PASS, "matching service source")))
            else:
                window.reset()
                checks.append(row("final listener", (h.BLOCKED, "service evidence changed")))
    codes = []
    for case, kind in KINDS.items():
        rows = results(window, kind, checks, tablet)
        status, code = verdict(rows)
        codes.append(write(case, rows, status, code))
    return 3 if 3 in codes else 1 if 1 in codes else max(codes)


if __name__ == "__main__":
    raise SystemExit(main())
