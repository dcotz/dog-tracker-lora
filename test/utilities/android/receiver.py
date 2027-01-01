"""Operate only the installed Dog Tracking UI. Never open a second BLE client."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__:
    from . import build_install as build
else:
    import build_install as build

PACKAGE = "com.dcotz.dogtracking"
HERE = Path(__file__).resolve().parent
SCAN = re.compile(r"(.+) · ((?:[0-9a-f]{2}:){2}[0-9a-f]{2})", re.I)
READY = re.compile(r"(.+) · (![0-9a-f]{8})(?:\n.*)?", re.I)
ERRORS = (ValueError, RuntimeError, OSError, subprocess.SubprocessError, EOFError)


def utility(script, serial, *args):
    subprocess.run([sys.executable, str(HERE / script), "--device", serial, *args],
                   check=True, timeout=40, stdout=subprocess.DEVNULL)


def nodes(raw):
    end = raw.find("</hierarchy>")
    if end == -1:
        raise RuntimeError("No UI snapshot. Unlock the tablet and check permissions.")
    try:
        tree = ET.fromstring(raw[:end + len("</hierarchy>")])
    except ET.ParseError as exc:
        raise RuntimeError("Incomplete Android UI snapshot.") from exc
    return [n for n in tree.iter("node") if n.get("package") == PACKAGE]


class Tracking:
    """Only consider controls in the handheld section, never saved profiles."""
    def __init__(self, elements):
        texts = [n.get("text", "") for n in elements]
        self.hiking = "Stop Hiking Mode" in texts
        if texts.count("Handheld receiver") != 1:
            raise RuntimeError("Open Tracking with Handheld receiver visible.")
        start = texts.index("Handheld receiver") + 1
        end = next((i for i in range(start, len(texts))
                    if texts[i] in ("Reset receivers…", "My dogs")), len(texts))
        self.buttons = {}
        self.peers = []
        for n in elements[start:end]:
            text = n.get("text", "")
            if n.get("class") == "android.widget.Button":
                if text in self.buttons:
                    raise RuntimeError("Ambiguous receiver control.")
                self.buttons[text] = n
            elif match := READY.fullmatch(text):
                self.peers.append(match.groups())
        self.choices = [t for t in self.buttons if SCAN.fullmatch(t)]

    def state(self):
        ready = "Disconnect" in self.buttons
        idle = bool(self.buttons.keys() & {"Scan for receivers", "Stop scan"})
        if ready and len(self.peers) == 1 and not idle:
            return self.peers[0]
        if idle and not ready and not self.peers:
            return None
        if "Cancel" in self.buttons:
            return "pending"
        raise RuntimeError("Cannot verify receiver state. Check Tracking and Bluetooth permissions.")


def choose(choices, selector):
    if not choices:
        raise RuntimeError("No receivers visible. Check Bluetooth and location permissions.")
    if selector is not None:
        key = selector.strip().casefold()
        if not key:
            raise ValueError("Empty receiver name.")
        matches = []
        for label in choices:
            name, address = SCAN.fullmatch(label).groups()
            base = re.sub(r"_[0-9a-f]{4}$", "", name, flags=re.I)
            if key in (label.casefold(), name.casefold(), base.casefold(), address.casefold()):
                matches.append(label)
        if len(matches) != 1:
            raise RuntimeError("Expected one matching receiver. Check its name or use its address suffix.")
        return matches[0]
    for i, label in enumerate(choices, 1):
        print(f"{i}. {label}")
    while True:
        answer = input("Choose a receiver number, or q to cancel: ").strip()
        if answer.lower() == "q":
            return None
        if answer.isdecimal() and 1 <= int(answer) <= len(choices):
            return choices[int(answer)-1]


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

    def command(self, *args, timeout=12):
        return subprocess.run([self.adb, "-s", self.serial, *args], capture_output=True,
                              text=True, timeout=timeout, check=True).stdout.strip()

    def running(self):
        try:
            return bool(self.command("shell", "pidof", PACKAGE))
        except subprocess.CalledProcessError as exc:
            if exc.returncode == 1 and not exc.stderr:
                return False
            raise

    def foreground(self):
        focus = self.command("shell", "dumpsys", "window", "windows")
        if not re.search(r"mCurrentFocus=.*? " + re.escape(PACKAGE) + r"/", focus):
            raise RuntimeError("Dog Tracking is not foreground. Check lock screen and permission prompts.")

    def snapshot(self):
        self.foreground()
        return nodes(self.command("exec-out", "uiautomator", "dump", "/dev/tty"))

    def open(self, tab="tracking"):
        utility("navigate.py", self.serial, "--tab", tab)
        time.sleep(0.6)
        if tab == "map" and not any(n.get("content-desc") == "Fit map" for n in self.snapshot()):
            raise RuntimeError("Map controls not visible.")

    def tracking(self):
        return Tracking(self.snapshot())

    def tap(self, view, text):
        if view.hiking:
            raise RuntimeError("Stop Hiking Mode manually before receiver tests.")
        button = view.buttons.get(text)
        if button is None or button.get("enabled") != "true" or button.get("clickable") != "true":
            raise RuntimeError("Required receiver button unavailable.")
        x, y, right, bottom = map(int, re.findall(r"-?\d+", button.get("bounds", "")))
        if min(x, y) < 0 or right <= x or bottom <= y:
            raise RuntimeError("Invalid button bounds.")
        self.foreground()
        self.command("shell", "input", "tap", str((x+right)//2), str((y+bottom)//2))

    def settled(self, seconds):
        """A saved receiver may still be syncing, or its automatic retry may fail."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            view = self.tracking()
            if view.hiking:
                raise RuntimeError("Hiking Mode is active.")
            peer = view.state()
            if peer != "pending" and time.monotonic() <= deadline:
                return peer
            time.sleep(0.5)
        raise TimeoutError("Initial sync did not settle.")

    def wait(self, connected, *, deadline):
        while time.monotonic() < deadline:
            peer = self.tracking().state()
            if peer != "pending" and bool(peer) == connected and time.monotonic() <= deadline:
                return peer
            time.sleep(0.5)
        raise TimeoutError("Receiver transition not confirmed before timeout.")

    def disconnect(self, seconds):
        view = self.tracking()
        peer = view.state()
        if peer:
            self.tap(view, "Cancel" if peer == "pending" else "Disconnect")
            self.wait(False, deadline=time.monotonic() + seconds)
        print("Verified disconnected.")

    def connect(self, selector, seconds):
        view = self.tracking()
        if view.state():
            raise RuntimeError("Disconnect the existing receiver first.")
        if "Stop scan" in view.buttons:
            self.tap(view, "Stop scan")
            view = self.tracking()
        deadline = time.monotonic() + seconds
        self.tap(view, "Scan for receivers")
        print("Scanning for receivers…", flush=True)
        # Wait for the app's complete 15-second scan so the list cannot reorder under a tap.
        time.sleep(min(15.5, seconds))
        while True:
            if time.monotonic() >= deadline:
                raise TimeoutError("Scan timed out.")
            view = self.tracking()
            if "Stop scan" not in view.buttons:
                break
            time.sleep(0.5)
        selected = choose(view.choices, selector)
        if not selected:
            print("Cancelled.")
            return
        if not selector:
            deadline = time.monotonic() + seconds
        view = self.tracking()
        if view.state() or "Stop scan" in view.buttons or time.monotonic() >= deadline:
            raise RuntimeError("Scan changed or timed out before selection.")
        self.tap(view, selected)
        name, node = self.wait(True, deadline=deadline)
        # Meshtastic BLE addresses can differ from node IDs. Check the advertised
        # node suffix when present, otherwise require the synced receiver name.
        label = SCAN.fullmatch(selected)[1]
        suffix = re.search(r"_([0-9a-f]{4})$", label, re.I)
        matches = (node.lower().endswith(suffix[1].lower()) if suffix
                   else name.casefold() == label.casefold())
        if not matches:
            raise RuntimeError("Synced handheld does not match the scan selection.")
        print(f"Verified connected to {name} ({node}).")


def cli(action):
    parser = argparse.ArgumentParser(description=f"{action.title()} Android handheld receiver")
    parser.add_argument("--device", help="ADB serial")
    if action == "connect":
        parser.add_argument("--receiver", help="BLE name or final three address bytes")
    parser.add_argument("--connection-timeout", type=int, default=60)
    args = parser.parse_args()
    try:
        if args.connection_timeout <= 0:
            raise ValueError("Use a positive timeout.")
        tablet = Tablet(args.device)
        if action != "connect" and not tablet.running():
            print("Dog Tracking is not running. No receiver connected.")
            return 0
        tablet.open()
        if action == "connect":
            tablet.connect(args.receiver, args.connection_timeout)
        elif action == "disconnect":
            tablet.disconnect(args.connection_timeout)
        else:
            peer = tablet.tracking().state()
            if peer == "pending":
                peer = tablet.settled(args.connection_timeout)
            print(f"Connected to {peer[0]} ({peer[1]})." if peer else "No receiver connected.")
        return 0
    except ERRORS as error:
        print(f"ERROR: {error}")
        return 1
