#!/usr/bin/env python3
"""Android counterpart of the six-step iOS receiver workflow."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path

if __package__:
    from .receiver import ERRORS, PACKAGE, Tablet, build, utility
else:
    from receiver import ERRORS, PACKAGE, Tablet, build, utility

DEFAULT_CONFIG = build.ROOT / "test" / "setup-parameters.json"
MAP_WAIT_SECONDS = 10


def log(message):
    print(datetime.now().astimezone().isoformat(timespec="seconds"), message, flush=True)


def resolve_parameters(parameters, device_override, receiver_override):
    if not isinstance(parameters, dict):
        raise ValueError("Expected a JSON object.")
    device = device_override or parameters.get("android_id")
    receiver = receiver_override or parameters.get("android_receiver_id", parameters.get("receiver_id"))
    if not isinstance(device, str) or not device.strip():
        raise ValueError("Set android_id or pass --device.")
    if not isinstance(receiver, str) or not receiver.strip():
        raise ValueError("Set android_receiver_id, receiver_id or pass --receiver.")
    return device.strip(), receiver.strip()


def install(tablet):
    # The standalone installer also launches. Reuse its paths and environment
    # here so installation and launch remain separate, as on iOS.
    source = (build.ANDROID_DIR / "app/build.gradle").read_text(encoding="utf-8")
    version = re.search(r"""(?m)^\s*versionName\s+['"]([^'"]+)['"]""", source)
    code = re.search(r"(?m)^\s*versionCode\s+(\d+)\s*$", source)
    current = tablet.command("shell", "dumpsys", "package", PACKAGE)
    if (version and code and re.search(r"(?m)^\s*versionName=" + re.escape(version[1]) + r"\s*$", current)
            and re.search(r"(?m)^\s*versionCode=" + code[1] + r"\b", current)):
        log(f"Installed {version[1]} ({code[1]}) matches. Skipping build and install.")
        return
    subprocess.run([str(build.ANDROID_DIR / "gradlew"), ":app:assembleDebug"],
                   cwd=build.ANDROID_DIR, env=build.gradle_environment(tablet.adb),
                   timeout=900, check=True)
    subprocess.run([tablet.adb, "-s", tablet.serial, "install", "-r", str(build.APK)],
                   check=True, timeout=180)


def close(tablet):
    utility("close.py", tablet.serial)
    if tablet.running():
        raise RuntimeError("App still running after close.")


def workflow(tablet, receiver, timeout):
    started = False
    try:
        log("[1/6] Build and install the app.")
        install(tablet)
        log("[2/6] Launch the app.")
        utility("launch.py", tablet.serial)
        started = True
        log("[3/6] Check the current receiver connection.")
        tablet.open()
        view = tablet.tracking()
        if view.hiking:
            started = False
            raise RuntimeError("Active hike. Leaving app open.")
        peer = view.state()
        if peer == "pending":
            peer = tablet.settled(timeout)
        if peer:
            log("[3.1/6] A receiver is connected. Disconnect it.")
            tablet.disconnect(timeout)
        else:
            log("[3.2/6] Connect to the configured receiver.")
            tablet.connect(receiver, timeout)
        log("[4/6] Open the Map tab and wait 10 seconds.")
        tablet.open("map")
        for remaining in range(MAP_WAIT_SECONDS, 0, -1):
            log(f"Map dwell: {remaining} second(s) remaining.")
            time.sleep(1)
        tablet.foreground()
        log("[5/6] Disconnect from the receiver.")
        tablet.open()
        tablet.disconnect(timeout)
        log("[6/6] Close the app.")
        close(tablet)
        started = False
        log("PASS: Receiver workflow completed.")
    finally:
        if started:
            log("Attempting cleanup.")
            try:
                tablet.open()
                if tablet.tracking().hiking:
                    log("Active hike. Leaving app open.")
                else:
                    tablet.disconnect(timeout)
                    close(tablet)
            except ERRORS as error:
                log(f"Cleanup not confirmed. Check Tracking manually. {error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--device", help="Override android_id with an ADB serial.")
    parser.add_argument("--receiver", help="BLE name or final three address bytes.")
    parser.add_argument("--connection-timeout", type=int, default=60)
    args = parser.parse_args()
    try:
        if args.connection_timeout <= 0:
            raise ValueError("Use a positive timeout.")
        parameters = {}
        if args.config.exists() or args.config != DEFAULT_CONFIG:
            parameters = json.loads(args.config.read_text(encoding="utf-8"))
        serial, receiver = resolve_parameters(parameters, args.device, args.receiver)
        workflow(Tablet(serial), receiver, args.connection_timeout)
        return 0
    except ERRORS as error:
        log(f"FAIL: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
