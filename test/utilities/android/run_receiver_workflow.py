#!/usr/bin/env python3
"""Android counterpart of the six-step iOS receiver workflow."""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

if __package__:
    from .receiver import ERRORS, HikingActive, Tablet, build, receiver_matches, utility
else:
    from receiver import ERRORS, HikingActive, Tablet, build, receiver_matches, utility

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


def load_parameters(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("The setup parameters file must contain a JSON object.")
    return data


def close(tablet):
    if tablet.running():
        tablet.safe()
        utility("close.py", tablet.serial)
        if tablet.running():
            raise RuntimeError("App still running after close.")


def cleanup(tablet):
    log("Attempting cleanup: disconnect receiver and close app.")
    try:
        if tablet.running():
            tablet.disconnect(15)
    except HikingActive:
        log("Active hike. Leaving app open.")
        return
    except ERRORS:
        log("Cleanup disconnect failed.")
    try:
        close(tablet)
    except ERRORS:
        log("Cleanup close failed or unsafe. Check Tracking manually.")


def workflow(tablet, receiver, timeout):
    started = False
    log("Starting receiver workflow on configured Android device.")
    try:
        log("[1/6] Build and install the app.")
        utility("build_install.py", tablet.serial, "--no-launch", "--skip-if-current")
        if tablet.running():
            tablet.safe()
        log("[2/6] Launch the app.")
        utility("launch.py", tablet.serial)
        started = True
        log("[3/6] Check the current receiver connection.")
        tablet.open()
        if tablet.wait(timeout)["connected"]:
            log("[3.1/6] A receiver is connected. Disconnect it.")
            tablet.disconnect(timeout)
        else:
            log("[3.2/6] No receiver is connected. Connect to the configured receiver.")
            tablet.connect(receiver, timeout)
        log("[4/6] Open the Map tab and wait 10 seconds.")
        tablet.open("map")
        for remaining in range(MAP_WAIT_SECONDS, 0, -1):
            log(f"Map dwell: {remaining} second(s) remaining.")
            time.sleep(1)
        tablet.foreground()
        log("[5/6] Disconnect from the receiver.")
        tablet.disconnect(timeout)
        log("[6/6] Close the app.")
        close(tablet)
        started = False
        log("PASS: Receiver workflow completed.")
    except HikingActive:
        started = False
        raise
    finally:
        if started:
            cleanup(tablet)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--device", help="Override android_id with an ADB serial.")
    parser.add_argument("--receiver", help="BLE name or full Bluetooth address.")
    parser.add_argument("--connection-timeout", type=int, default=60)
    args = parser.parse_args()
    if args.connection_timeout < 1:
        parser.error("--connection-timeout must be greater than zero.")
    try:
        parameters = load_parameters(args.config) if args.config.is_file() else {}
        serial, receiver = resolve_parameters(parameters, args.device, args.receiver)
    except (OSError, ValueError) as error:
        log(f"ERROR: Could not load test parameters ({type(error).__name__}).")
        return 2
    try:
        workflow(Tablet(serial), receiver, args.connection_timeout)
        return 0
    except ERRORS as error:
        detail = error if isinstance(error, (RuntimeError, ValueError, TimeoutError)) else type(error).__name__
        log(f"FAIL: {detail}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
