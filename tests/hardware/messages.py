"""H05 manual challenge or an explicitly armed one-shot dashboard submission."""
import argparse
from hil_progress import emit
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import select
import sys
import time
import xml.etree.ElementTree as ET

import mobile
import preflight as h

ROLES = ("iphone", "tablet", "dashboard")
KEY = dict(iphone="tiff_node", tablet="berry_node", dashboard="sarn_node")
PASS, FAIL, BLOCKED, SKIP = h.PASS, h.FAIL, h.BLOCKED, h.SKIP


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def plan(path):
    import private_paths
    h.require(path and not path.is_symlink() and path.is_file() and path.stat().st_size <= 2048
              and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o077
              and private_paths.input_path(path) == path.resolve(), "private plan missing or unsafe")
    return validate_plan(json.loads(path.read_text()))


def validate_plan(data):
    h.require(set(data) == {"case", "channel", "slots", "private_verified", "expires"}
              and data["private_verified"] is True and re.fullmatch("[a-f0-9]{32}", data["case"])
              and type(data["expires"]) is int and time.time() < data["expires"] <= time.time()+3600,
              "need a current private-channel authorisation")
    name = data["channel"]
    slots = data["slots"]
    h.require(isinstance(name, str) and name.isprintable() and 0 < len(name) <= 32 and name == name.strip()
              and name.casefold() not in {"primary", "secondary", "longfast", "public", "default"}
              and isinstance(slots, dict) and set(slots) == set(ROLES)
              and all(type(i) is int and 0 <= i <= 7 for i in slots.values()), "unsupported channel plan")
    return data


def reserve(directory, case, source):
    # Never release a second challenge, even after a timeout, crash or unknown submission.
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with (directory / (case + "-" + source)).open("x"):
            pass
    except FileExistsError:
        raise h.Missing("case already consumed for this source") from None


def dashboard(state, config, spec, token):
    h.require(h.dashboard(config, True, state=state)[0] == PASS, "unexpected dashboard receiver")
    radio = state["receiver"]
    slot = spec["slots"]["dashboard"]
    channels = radio["channels"]
    h.require(isinstance(channels, dict) and channels.get(str(slot)) == spec["channel"]
              and list(channels.values()).count(spec["channel"]) == 1, "dashboard channel unavailable or ambiguous")
    h.require(isinstance(state["messages"], list), "missing dashboard history")
    items = []
    for event in state["messages"]:
        if event["text"] != token:
            continue
        h.require(type(event["sent"]) is bool and type(event["slot"]) is int, "invalid message record")
        identity = "sent" if event["sent"] else digest(event["node"])
        items.append((identity, event["at"], event["slot"] == slot))
    return radio["generation"], items


def tablet(raw, spec, token):
    xml, end, tail = raw.partition("</hierarchy>")
    h.require(end and "<" not in tail and "<!" not in xml and len(raw) <= 2_000_000,
              "unsupported tablet chat")
    root = ET.fromstring(xml + end)
    nodes = list(root.iter("node"))
    h.require(root.tag == "hierarchy" and nodes and all(n.get("package") == h.ANDROID for n in nodes),
              "wrong tablet foreground")
    header = f"‹  {spec['slots']['tablet']} · {spec['channel']}"
    titles = [n.get("text") for n in nodes if n.get("class") == "android.widget.Button"
              and n.get("text", "").startswith("‹")]
    h.require(titles == [header] and sum(n.get("text") == "0 / 200 UTF-8 bytes • Group broadcast"
              for n in nodes) == 1, "open the active tablet chat with an empty draft")
    items = []
    for node in nodes:
        text = node.get("text", "")
        if token not in text.splitlines():
            continue
        lines = text.splitlines()
        h.require(len(lines) == 3 and lines[1] == token and node.get("class") == "android.widget.TextView",
                  "ambiguous bubble")
        date, _, state = lines[2].partition(" • ")
        who = lines[0].split(" · ")[-1]
        identity = "unknown"
        if lines[0] == "You" and state == "Sent to handheld":
            identity = "sent"
        elif re.fullmatch("![0-9a-f]{8}", who) and state == "Radio RX":
            identity = digest(who)
        # Android DateFormat.DEFAULT is locale-specific. Never guess a numeric day/month order.
        stamp = None
        for fmt in ("%b %d, %Y, %I:%M:%S %p", "%b %d, %Y %I:%M:%S %p", "%d %b %Y, %H:%M:%S"):
            try:
                stamp = datetime.strptime(date, fmt).timestamp()
                break
            except ValueError:
                continue
        items.append((identity, stamp, True))
    return items


def iphone(log, spec, token):
    log = mobile.xcproof.payload(log, "testChannel")
    title = f"#{spec['slots']['iphone']} · {spec['channel']}"
    headers = [line[9:] for line in log.splitlines() if line.startswith("H05_CHAT_")]
    h.require(headers == [digest(title)], "unexpected or ambiguous iPhone channel")
    items = []
    for line in log.splitlines():
        if line.startswith("H05_ITEM_" + digest(token) + "|"):
            parts = line.split("|")
            h.require(len(parts) == 3 and parts[2].isdigit(), "incomplete iPhone bubble")
            items.append((parts[1], int(parts[2]), True))
    return items


def classify(items, expected, first, last):
    if not items:
        return BLOCKED, "no matching evidence"
    if len(items) != 1:
        return FAIL, "duplicate token"
    identity, stamp, channel = items[0]
    if channel is not True:
        return FAIL, "wrong channel"
    if identity == "unknown" or type(stamp) not in (float, int) or not 0 < stamp < 2**40:
        return BLOCKED, "unconfirmed write or receipt time"
    if identity != expected:
        return FAIL, "wrong sender or direction"
    if not first <= stamp <= last:
        return FAIL, "stale or out-of-window evidence"
    return PASS, "submission confirmed" if expected == "sent" else "independent receipt confirmed"


def score(source, config, captures, first, last):
    def check(role, expected, earliest):
        status, items = captures.get(role, (BLOCKED, "observation unavailable"))
        if status != PASS:
            return status, "observation unavailable"
        return classify(items, expected, earliest, min(last, first+30) if role == source else last)

    results = {source: check(source, "sent", first)}
    for role in ROLES:
        if role == source:
            continue
        if results[source][0] != PASS:
            results[role] = SKIP, "no confirmed submission"
        else:
            # Mobile displays have one-second resolution. Never accept an earlier second.
            sent = captures[source][1][0][1]
            results[role] = check(role, digest(config[KEY[source]]), max(first, int(sent)))
    return results


def prompt(text):
    h.require(sys.stdin.isatty() and sys.stdout.isatty(), "local interactive terminal required")
    print(text, flush=True)
    h.require(select.select([sys.stdin], [], [], 90)[0] and sys.stdin.readline().strip() == "READY",
              "operator not ready")


def exercise(config, spec, source):
    import active
    if active.enabled.get():
        h.require(source == "dashboard" and active.grant.get() is not None, "missing dashboard unlock")
        active.chat(config, spec)
    else:
        prompt("Open the verified private chats on both mobiles and the unlocked dashboard. Type READY within 90s.")
    token = "TEST H05 " + secrets.token_hex(12).upper()
    serial = config["tablet_serial"]

    def android():
        h.foreground(serial)
        return tablet(h.screen(serial), spec, token)

    def ios():
        with active.command("chat", f"#{spec['slots']['iphone']} · {spec['channel']}"):
            return iphone(mobile.physical_test(config, "testChannel"), spec, token)

    def web():
        state = h.read_state(config)
        h.require(type(state["now"]) in (float, int) and 0 < state["now"] < 2**40 and abs(state["now"] - time.time()) < 6, "stale dashboard")
        return dashboard(state, config, spec, token)

    generation, old = web()
    h.require(not old and not ios() and not android(), "token already visible")
    h.require(web() == (generation, []), "session changed before challenge")
    h.require(time.time() + 61 < spec["expires"], "plan expired or near expiry")
    reserve(Path.home()/".dog-tracking"/"h05-used", spec["case"], source)
    first = math.ceil(time.time())
    time.sleep(max(0, first-time.time()))
    if active.enabled.get():
        h.require(web() == (generation, []), "generation changed before submit")
        try:
            emit("Submitting one private TEST message. Do not retry.")
            active.broadcast(spec, generation, token)
        except Exception:
            raise h.Missing("submission unavailable or unconfirmed; never resend") from None
    else:
        print(f"Send this once from {source} only via the approved private chat within 30s. Never retry.\n{token}", flush=True)
    emit("Waiting 60s for independent receipts on both devices")
    time.sleep(60)
    last = first + 60
    captures = {"tablet": h.probe(lambda: (PASS, android()))}
    captures["iphone"] = h.probe(lambda: (PASS, ios()))
    current, items = web()
    h.require(current == generation, "dashboard session changed")
    captures["dashboard"] = PASS, items
    pending = score(source, config, captures, first, last)
    if any(status == FAIL for status, _ in pending.values()):
        return PASS, {role: value if value[0] != PASS else (BLOCKED, "final identity check withheld after contradiction")
                      for role, value in pending.items()}
    if active.enabled.get():
        import navigation
        navigation.select(config, "Tracking")
    else:
        prompt("Return both mobiles to Handheld receiver in Tracking. Type READY within 90s.")
    for outcome, reason in (mobile.iphone(config), h.tablet_sync(config)):
        if outcome != PASS:
            return outcome, reason
    return PASS, pending


def main(argv=None, write=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="override local HIL mapping")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--source", choices=ROLES, required=True)
    parser.add_argument("--signed-ios", action="store_true")
    parser.add_argument("--arm", action="store_true")
    args = parser.parse_args(argv)
    import private_paths
    private_paths.configure(parser, args)

    if write is None:
        write = h.new_writer(case="H05")
    def read_config():
        h.require(args.config.stat().st_size <= 16384, "oversized configuration")
        return PASS, json.loads(args.config.read_text())

    initial, original = h.probe(read_config)
    rows = h.evaluate(args.config, sync=True, signed=args.signed_ios)
    status, _ = h.outcome(rows)
    results = {}
    detail = "receiver and build preconditions incomplete"

    def start():
        h.require(args.arm and args.signed_ios, "challenge disabled")
        _, config = read_config()
        h.require(initial == PASS and config == original, "mapping changed during preflight")
        h.require(h.mapping(config)[0] == PASS, "invalid mapping")
        return exercise(config, plan(args.plan), args.source)

    if status == PASS:
        status, detail = h.probe(start)
        if status == PASS:
            results = detail
            detail = "observations collected"
    rows.append(dict(check="challenge", status=status, detail=detail, required=True))
    for role in ROLES:
        key = "submit" if role == args.source else "receive"
        outcome, reason = results.get(role, (SKIP, "prerequisites incomplete"))
        rows.append(dict(check=f"{args.source} {key} {role}", status=outcome, detail=reason, required=True))
    if any(r["status"] == FAIL for r in rows):
        status, code = FAIL, 1
    elif all(r["status"] == PASS for r in rows if r["required"]):
        status, code = PASS, 0
    else:
        status, code = BLOCKED, 2
    return write("H05", rows, status, code)


if __name__ == "__main__":
    raise SystemExit(main())
