"""Local inventory and guarded startup for the HIL dashboard. No radio writes."""
from contextlib import closing
import ipaddress
import json
import re
import sqlite3
import sys

import bench_server as bench
import handoff
import lifecycle
import preflight as h
import toolkit


def iphones():
    devices = h.core_device("list", "devices")["devices"]
    result = {}
    for item in devices:
        link = item.get("connectionProperties", {})
        model = item.get("hardwareProperties", {}).get("marketingName", "")
        uid = item.get("identifier", "")
        if (link.get("transportType") == "wired" and link.get("pairingState") == "paired"
                and model.startswith("iPhone SE") and re.fullmatch(r"[a-fA-F0-9-]{36}", uid)):
            result[f"{model} · {uid}"] = uid
    return result


def tablets():
    result = {}
    for line in h.run("adb", "devices", "-l").splitlines():
        parts = line.split()
        if (len(parts) < 3 or parts[1] != "device" or not any(p.startswith("usb:") for p in parts)
                or not re.fullmatch(r"[A-Za-z0-9_-]+", parts[0])):
            continue
        model = next((p[6:] for p in parts if p.startswith("model:")), "Android")
        result[f"{model} · {parts[0]}"] = parts[0]
    return result


def addresses():
    return {ip: ip for ip in re.findall(r"\binet ([0-9.]+)", h.run("ifconfig"))
            if ipaddress.IPv4Address(ip).is_private}


def radios():
    # Same passive LAN advertisements as Mesh Toolkit. Never open a TCP session.
    from radio import wifi
    return {f"{label} · {ip}:{port}": (ip, port) for ip, port, label in wifi.discover()}


def same_endpoint(path, config):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        item = db.execute("SELECT settings FROM receiver WHERE id=1").fetchone()
        target = json.loads(item[0]) if item else {}
        return (target.get("transport") == "wifi" and target.get("address") == config["sarn_host"]
                and target.get("port", 4403) == config["sarn_port"])


def start(config, notify):
    """Reuse the H08 launch and ownership checks. Never replace an existing process."""
    b = lifecycle.Bench(config, "dashboard", 180)
    b.revision = h.checkout()[1]
    if not b.absent():
        notify("Port occupied. Checking the existing service without restarting it.")
    else:
        path = bench.DATA / "dashboard.sqlite3"
        if not path.is_file() or not same_endpoint(path, config):
            return False, "Check the existing dashboard database and saved Wi-Fi receiver in Settings."
        if json.loads((bench.DATA / "h01.json").read_text()) != config:
            return False, "Bench launcher mapping differs. Check ~/.dog-tracking/h01.json."
        stat = path.stat()
        b.database = (stat.st_dev, stat.st_ino)
        notify("Checking exclusive ownership, then launching the verified backend. Allow 100 seconds for sync.")
        handoff.resume(b)
    if bench.verify(b.port) != b.revision:
        return False, "Backend revision differs. Stop the old service before starting this checkout."
    pid = bench.listener(b.port)
    if not bench.command("ps", "-ww", "-p", str(pid), "-o", "command=").startswith(sys.executable + " -IB "):
        return False, "Existing backend uses a different interpreter. Check HIL_PYTHON."
    h.require(h.dashboard(config, True)[0] == h.PASS, "receiver not ready")
    lifecycle.ownership(config, pid)
    toolkit.socket_check(config, pid)
    h.require(bench.listener(b.port) == pid, "listener changed")
    return True, "Backend verified · assigned Wi-Fi radio connected · " + b.revision[:8]
