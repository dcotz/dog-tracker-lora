"""Private, request-correlated ADB transport for the debug application's BLE session."""
from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__:
    from . import build_install as build
    from ..shared.receiver import UnsafeSession, receiver_matches
else:
    import build_install as build
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from test.utilities.shared.receiver import UnsafeSession, receiver_matches

PACKAGE = build.PACKAGE
HERE = Path(__file__).resolve().parent
ADDRESS = re.compile(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}")
ERRORS = (ValueError, RuntimeError, OSError, subprocess.SubprocessError, EOFError)


class HikingActive(UnsafeSession):
    """Leave the session and app untouched."""


def replay_output(output, stream):
    if isinstance(output, bytes):
        output = output.decode(errors="replace")
    if isinstance(output, str) and output:
        stream.write(output)
        if not output.endswith("\n"):
            stream.write("\n")
        stream.flush()


def utility(script, serial, *args):
    capture_output = script != "build_install.py"
    try:
        result = subprocess.run(
            [sys.executable, str(HERE / script), "--device", serial, *args],
            timeout=1100 if script == "build_install.py" else 40,
            capture_output=capture_output,
            text=capture_output,
        )
    except subprocess.TimeoutExpired as error:
        if capture_output:
            replay_output(error.stdout, sys.stdout)
            replay_output(error.stderr, sys.stderr)
        raise
    if result.returncode:
        if capture_output:
            replay_output(result.stdout, sys.stdout)
            replay_output(result.stderr, sys.stderr)
        raise RuntimeError(f"{script} failed with exit {result.returncode}.")


def decode(output, request, scan=None):
    # Only accept the single ordered broadcast response to this specific request.
    records = re.findall(r'(?m)^Broadcast completed: result=1, data="([A-Za-z0-9+/=]+)"\s*$', output)
    if len(records) != 1 or output.count("Broadcast completed:") != 1:
        raise RuntimeError("No unique debug response. Check installed build and ADB access.")
    try:
        data = json.loads(base64.b64decode(records[0], validate=True))
    except ValueError:
        raise RuntimeError("Malformed debug response.") from None
    if not isinstance(data, dict) or data.get("requestID") != request:
        raise RuntimeError("Stale or mismatched request.")
    if data.get("error") == "Hiking Mode active":
        raise HikingActive("Hiking Mode active. Leaving app open.")
    if "error" in data:
        raise RuntimeError("App rejected request. Check Tracking, scan and permissions.")
    if scan is not None and data.get("scanID") != scan:
        raise RuntimeError("Replaced scan.")
    return data


def validate_status(data):
    if any(type(data.get(key)) is not bool for key in ("connected", "pending", "hiking")):
        raise RuntimeError("Malformed connection status.")
    if data["connected"]:
        if (data["pending"] or not isinstance(data.get("receiverID"), str)
                or not ADDRESS.fullmatch(data["receiverID"]) or not isinstance(data.get("receiverName"), str)):
            raise RuntimeError("Incomplete live receiver identity.")
    elif "receiverID" in data or "receiverName" in data:
        raise RuntimeError("Disconnected response includes stale identity.")
    return data


def validate_devices(devices):
    if not isinstance(devices, list) or not devices:
        raise RuntimeError("No receivers found.")
    seen = set()
    for item in devices:
        if (not isinstance(item, dict) or not isinstance(item.get("name"), str)
                or not isinstance(item.get("id"), str) or not ADDRESS.fullmatch(item["id"])
                or item["id"].lower() in seen):
            raise RuntimeError("Invalid or duplicate scan identity.")
        seen.add(item["id"].lower())
    return devices


def local_label(name, address, fallback):
    """Keep identities out of redirected output and unattended sessions."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return fallback
    clean = "".join(c for c in name if c.isprintable()).strip() or "Receiver"
    return f"{clean} ({address})"


def choose_receiver(devices):
    for i, device in enumerate(devices, 1):
        label = local_label(device["name"], device["id"], f"Receiver {i}")
        print(f"{i}. {label}")
    while True:
        answer = input("Choose a receiver number, or q to cancel: ").strip()
        if answer.lower() == "q":
            return None
        if answer.isdecimal() and 1 <= int(answer) <= len(devices):
            return devices[int(answer)-1]


def select_receiver(devices, selector):
    key = selector.strip().casefold()
    matches = [d for d in devices if key and key in (
        d["id"].casefold(), d["name"].casefold())]
    if len(matches) != 1:
        raise RuntimeError("Expected one receiver. Use an exact name or full Bluetooth address.")
    return matches[0]


class Tablet:
    def __init__(self, serial):
        self.adb = build.find_adb()
        if not self.adb:
            raise RuntimeError("Install Android SDK Platform Tools.")
        device = build.select_device(build.list_devices(self.adb), serial,
                                     lambda d: d.serial, lambda d: d.description)
        if not device:
            raise RuntimeError("No authorised Android device selected.")
        self.serial = device.serial

    def command(self, *args):
        result = subprocess.run([self.adb, "-s", self.serial, *args], capture_output=True,
                                text=True, timeout=12)
        if result.returncode:
            raise RuntimeError("ADB operation failed. Check device access.")
        return result.stdout.strip()

    def running(self):
        result = subprocess.run([self.adb, "-s", self.serial, "shell", "pidof", PACKAGE],
                                capture_output=True, timeout=10)
        if result.returncode == 1 and not result.stdout and not result.stderr:
            return False
        if result.returncode or not result.stdout.strip():
            raise RuntimeError("Cannot determine app process state.")
        return True

    def request(self, op, scan=None, index=None):
        request = uuid.uuid4().hex
        args = ["shell", "am", "broadcast", "-n", PACKAGE + "/.ReceiverBench",
                "-a", PACKAGE + ".RECEIVER_BENCH", "--es", "op", op, "--es", "request", request]
        if scan is not None:
            args.extend(["--es", "scan", scan])
        if index is not None:
            args.extend(["--es", "index", str(index)])
        return decode(self.command(*args), request, scan)

    def status(self):
        return validate_status(self.request("status"))

    def safe(self):
        data = self.status()
        if data["hiking"]:
            raise HikingActive("Hiking Mode active. Leaving app open.")
        return data

    def foreground(self):
        focus = self.command("shell", "dumpsys", "window", "windows")
        if not re.search(r"mCurrentFocus=.*? " + re.escape(PACKAGE) + r"/", focus):
            raise RuntimeError("Dog Tracking is not foreground. Check screen lock and permissions.")

    def open(self, tab="tracking"):
        utility("navigate.py", self.serial, "--tab", tab)
        time.sleep(0.6)
        self.foreground()
        if tab == "map":
            raw = self.command("exec-out", "uiautomator", "dump", "/dev/tty")
            try:
                tree = ET.fromstring(raw.split("</hierarchy>")[0] + "</hierarchy>")
            except ET.ParseError:
                raise RuntimeError("Missing Map snapshot.") from None
            if not any(n.get("package") == PACKAGE and n.get("content-desc") == "Fit map"
                       for n in tree.iter("node")):
                raise RuntimeError("Map controls not visible.")

    def wait(self, seconds, connected=None, expected=None):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            data = self.safe()
            if not data["pending"] and (connected is None or data["connected"] == connected):
                if expected and data["receiverID"].casefold() != expected.casefold():
                    raise RuntimeError("Connected to a different receiver.")
                if time.monotonic() <= deadline:
                    return data
            time.sleep(1)
        raise TimeoutError("Receiver transition not confirmed before timeout.")

    def disconnect(self, seconds):
        self.request("disconnect")
        self.wait(seconds, False)
        print("Verified disconnected.", flush=True)

    def scan(self, seconds):
        deadline = time.monotonic() + seconds
        scan = self.request("scan")["requestID"]
        while time.monotonic() < deadline:
            time.sleep(1)
            result = self.request("results", scan)
            if result.get("pending") is False and time.monotonic() <= deadline:
                return scan, validate_devices(result.get("devices"))
            if result.get("pending") is not True:
                raise RuntimeError("Missing or late scan result.")
        raise TimeoutError("Receiver scan timed out.")

    def connect(self, selector, seconds):
        print("Scanning for receivers…", flush=True)
        scan, devices = self.scan(seconds)
        selected = select_receiver(devices, selector) if selector is not None else choose_receiver(devices)
        if selected is None:
            print("Cancelled.")
            return
        self.request("connect", scan, devices.index(selected))
        self.wait(seconds, True, selected["id"])
        print("Verified connection to selected receiver.", flush=True)


def cli(action):
    parser = argparse.ArgumentParser(description=f"{action.title()} Android handheld receiver")
    parser.add_argument("--device", help="ADB serial")
    if action == "connect":
        parser.add_argument("--receiver", help="BLE name or full Bluetooth address")
    parser.add_argument("--connection-timeout", type=int, default=60)
    args = parser.parse_args()
    try:
        if args.connection_timeout <= 0:
            raise ValueError("Use a positive timeout.")
        tablet = Tablet(args.device)
        if action == "check":
            if not tablet.running():
                print("Dog Tracking is not running. No receiver connected.")
            else:
                data = tablet.status()
                if data["connected"]:
                    label = local_label(data["receiverName"], data["receiverID"], "")
                    print(f"Connected to {label}." if label else "Connected.")
                else:
                    print("Connecting." if data["pending"] else "Disconnected.")
            return 0
        tablet.open()
        if action == "connect":
            tablet.connect(args.receiver, args.connection_timeout)
        else:
            tablet.disconnect(args.connection_timeout)
        return 0
    except ERRORS as error:
        print("ERROR:", error if isinstance(error, (ValueError, RuntimeError, TimeoutError)) else type(error).__name__)
        return 1
