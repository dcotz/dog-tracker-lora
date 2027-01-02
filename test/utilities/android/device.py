#!/usr/bin/env python3
"""Android build, ADB and receiver operations for the shared device contract."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple

from ..shared.mobile_device import TABS, UnsafeSession, device_cli, select_device
from ..shared.receiver import log

ROOT = Path(__file__).resolve().parents[3]
ANDROID_DIR = ROOT / "apps" / "android"
APK = ANDROID_DIR / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"


class AndroidTarget(NamedTuple):
    serial: str
    description: str


def parse_devices(output: str) -> list[AndroidTarget]:
    devices: list[AndroidTarget] = []
    for line in output.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 2:
            continue
        serial, state = fields[:2]
        if state != "device":
            print(f"Skipping Android device: adb state is {state}.")
            continue
        details = dict(field.split(":", 1) for field in fields[2:] if ":" in field)
        description = details.get("model", details.get("product", "Android")).replace("_", " ")
        devices.append(AndroidTarget(serial, description))
    return devices


def list_devices(adb: str) -> list[AndroidTarget]:
    result = subprocess.run(
        [adb, "devices", "-l"],
        check=True,
        capture_output=True,
        text=True,
    )
    return parse_devices(result.stdout)


def find_adb() -> str | None:
    adb_on_path = shutil.which("adb")
    if adb_on_path:
        return adb_on_path

    sdk_roots = [
        os.environ.get("ANDROID_HOME"),
        os.environ.get("ANDROID_SDK_ROOT"),
        str(Path.home() / "Library" / "Android" / "sdk"),
        str(Path.home() / "Android" / "Sdk"),
    ]
    for sdk_root in sdk_roots:
        if sdk_root:
            for name in ("adb", "adb.exe"):
                adb = Path(sdk_root) / "platform-tools" / name
                if adb.is_file() and os.access(adb, os.X_OK):
                    return str(adb)
    return None


def gradle_environment(adb: str | None) -> dict[str, str]:
    environment = os.environ.copy()
    android_home = environment.get("ANDROID_HOME")
    if android_home and Path(android_home).is_dir():
        return environment

    candidates = [
        environment.get("ANDROID_SDK_ROOT"),
        str(Path(adb).resolve().parent.parent) if adb else None,
        str(Path.home() / "Library" / "Android" / "sdk"),
        str(Path.home() / "Android" / "Sdk"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_dir():
            environment["ANDROID_HOME"] = candidate
            break
    return environment


PACKAGE = "com.dcotz.dogtracking"


def app_version_from_build_settings(source: str) -> tuple[str, str]:
    version = re.search(r"""(?m)^\s*versionName\s+['"]([^'"]+)['"]""", source)
    code = re.search(r"(?m)^\s*versionCode\s+(\d+)\s*$", source)
    if not version or not code:
        raise ValueError("Cannot read Android versionName and versionCode.")
    return version[1], code[1]


def installed_app_version(dump: str) -> tuple[str, str] | None:
    # An older debug APK can have the same version but no bench interface.
    if PACKAGE + ".RECEIVER_BENCH" not in dump:
        return None
    version = re.search(r"(?m)^\s*versionName=(\S+)", dump)
    code = re.search(r"(?m)^\s*versionCode=(\d+)\b", dump)
    return (version[1], code[1]) if version and code else None


def is_current_app(installed, project) -> bool:
    return installed is not None and installed == project


ADDRESS = re.compile(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}")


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


def run_adb(label, command):
    """Quiet on success. Preserve stdout and stderr separately on failures and timeouts."""
    try:
        result = subprocess.run(command, timeout=40, capture_output=True, text=True)
    except subprocess.TimeoutExpired as error:
        replay_output(error.stdout, sys.stdout)
        replay_output(error.stderr, sys.stderr)
        raise
    if result.returncode:
        replay_output(result.stdout, sys.stdout)
        replay_output(result.stderr, sys.stderr)
        raise RuntimeError(f"{label} failed with exit {result.returncode}.")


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


class AndroidDevice:
    """One selected Android device. The debug app retains exclusive BLE ownership."""

    def __init__(self, serial=None, *, build_only=False):
        self.adb = find_adb()
        if not self.adb and not build_only:
            raise RuntimeError("Install Android SDK Platform Tools.")
        targets = list_devices(self.adb) if self.adb else []
        target = select_device(targets, serial, lambda d: d.serial, lambda d: d.description)
        if not target and not build_only:
            raise RuntimeError("No authorised Android device selected.")
        self.serial = target.serial if target else None
        self.on_map = False

    def build_install(self, *, no_launch=False, skip_if_current=False):
        skip = False
        if self.serial:
            dump = self.command("shell", "dumpsys", "package", PACKAGE)
            project = app_version_from_build_settings((ANDROID_DIR / "app/build.gradle").read_text())
            # The installed package must expose the debug receiver. A release
            # build with identical version numbers cannot run these operations.
            log(f"Android project version {project[0]} (build {project[1]}).")
            skip = skip_if_current and is_current_app(installed_app_version(dump), project)
            if "versionCode=" in dump and self.running():
                if not skip:
                    raise UnsafeSession("Close Dog Tracking before replacing it. Check Hiking Mode first.")
                self.safe()
        if skip:
            print(f"Dog Tracking {project[0]} (build {project[1]}) is current. Skipping build and installation.")
        else:
            log("Building the Android debug APK with Gradle.")
            gradle = ANDROID_DIR / ("gradlew.bat" if os.name == "nt" else "gradlew")
            command = [str(gradle), ":app:assembleDebug"]
            if os.name == "nt":
                command = ["cmd", "/c", *command]
            subprocess.run(command, cwd=ANDROID_DIR, env=gradle_environment(self.adb),
                           timeout=900, check=True)
            if not self.serial:
                print("No Android device selected. Built APK only.")
                return
            log("Installing the APK with ADB and retaining existing app data.")
            subprocess.run([self.adb, "-s", self.serial, "install", "-r", str(APK)],
                           timeout=180, check=True)
            if skip_if_current:
                installed = installed_app_version(self.command("shell", "dumpsys", "package", PACKAGE))
                if not is_current_app(installed, project):
                    raise RuntimeError(f"Android installation did not match expected version and build {project}.")
                log("Verified the installed Android version and debug receiver.")
        if not no_launch:
            self.launch()

    def activity(self, label, *extra):
        if not self.command("shell", "pm", "path", PACKAGE).startswith("package:"):
            raise RuntimeError("Install the Android app first.")
        run_adb(label, [self.adb, "-s", self.serial, "shell", "am", "start",
                        "-n", PACKAGE + "/.MainActivity", *extra])

    def launch(self):
        self.activity("launch")

    def close(self):
        if self.running():
            self.safe()
            run_adb("close", [self.adb, "-s", self.serial, "shell", "am", "force-stop", PACKAGE])
            if self.running():
                raise RuntimeError("App still running after close.")

    def connected(self, timeout):
        self.navigate("tracking")
        return self.wait(timeout)["connected"]

    def print_status(self):
        data = self.status()
        if data["connected"]:
            label = local_label(data["receiverName"], data["receiverID"], "")
            print(f"Connected to {label}." if label else "Connected.")
        else:
            print("Connecting." if data["pending"] else "Disconnected.")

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

    def request(self, op, scan=None, index=None, *, node=None):
        # The request ID pairs a single ordered broadcast with its response.
        # A scan ID links several requests to the same list of nearby radios.
        request = uuid.uuid4().hex
        args = ["shell", "am", "broadcast", "-n", PACKAGE + "/.ReceiverBench",
                "-a", PACKAGE + ".RECEIVER_BENCH", "--es", "op", op, "--es", "request", request]
        if scan is not None:
            args.extend(["--es", "scan", scan])
        if index is not None:
            args.extend(["--es", "index", str(index)])
        if node is not None:
            args.extend(["--es", "node", str(node)])
        return decode(self.command(*args), request, scan)

    def chat_request(self, action):
        return self.request(f"chat/{action}")

    def profile_request(self, action, profile=None):
        command = f"profiles/{action}"
        if profile:
            command += "/" + profile
        return self.request(command)

    def map_nodes(self):
        return self.request("nodes")

    def set_node_visible(self, node, shown):
        response = self.request("show" if shown else "hide", node=node)
        if response.get("shown") is not shown:
            raise RuntimeError(f"Status did not confirm visibility for {node}.")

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

    def navigate(self, tab):
        if tab not in TABS:
            raise ValueError("Invalid tab")
        log(f"Navigating to {tab.capitalize()}.")
        self.activity("navigate", "-a", PACKAGE + ".OPEN_TAB", "--es", "tab", tab)
        self.on_map = tab == "map"
        time.sleep(0.6)
        self.foreground()
        if tab == "map":
            # Foreground focus alone cannot prove which tab is visible.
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

    def disconnect(self, timeout):
        if self.on_map:
            self.on_map = False
            self.foreground()
        self.request("disconnect")
        self.wait(timeout, False)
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

    def connect(self, selector, timeout):
        print("Scanning for receivers…", flush=True)
        scan, devices = self.scan(timeout)
        selected = select_receiver(devices, selector) if selector is not None else choose_receiver(devices)
        if selected is None:
            print("Cancelled.")
            return
        log(f"Selected one receiver from {len(devices)} scan results. Waiting for Bluetooth.")
        self.request("connect", scan, devices.index(selected))
        self.wait(timeout, True, selected["id"])
        print("Verified connection to selected receiver.", flush=True)


def cli():
    return device_cli(AndroidDevice)


if __name__ == "__main__":
    raise SystemExit(cli())
