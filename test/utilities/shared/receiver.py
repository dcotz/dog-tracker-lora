"""One receiver scenario. Adapters verify each operation or raise an exception."""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path

from .mobile_device import MobileDevice, UnsafeSession, receiver_matches

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "setup-parameters.json"
MAP_WAIT_SECONDS = 10
ERRORS = (ValueError, RuntimeError, OSError, subprocess.SubprocessError, EOFError)


def log(message):
    print(datetime.now().astimezone().isoformat(timespec="seconds"), message, flush=True)


def load_parameters(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("The setup parameters file must contain a JSON object.")
    return data


def resolve(platform, parameters, device_override, receiver_override):
    if not isinstance(parameters, dict):
        raise ValueError("Expected a JSON object.")
    key = {"ios": "iphone_id", "android": "android_id"}[platform]
    device = device_override or parameters.get(key)
    receiver_key = platform + "_receiver_id"
    receiver = receiver_override or parameters.get(receiver_key)
    if not isinstance(device, str) or not device.strip():
        raise ValueError(f"Set {key} or pass --device.")
    if not isinstance(receiver, str) or not receiver.strip():
        raise ValueError(f"Set {receiver_key} or pass --receiver.")
    return device.strip(), receiver.strip()


def cleanup(device: MobileDevice, report=log):
    report("Attempting cleanup: disconnect receiver and close app.")
    try:
        device.disconnect(15)
    except UnsafeSession:
        report("Unsafe to interrupt session. Leaving app open.")
        return
    except ERRORS:
        report("Cleanup disconnect failed.")
    try:
        device.close()
    except ERRORS:
        report("Cleanup close failed or unsafe. Check the app manually.")


def workflow(device: MobileDevice, receiver: str, timeout: int, *, report=log, sleep=time.sleep):
    if timeout < 1 or not receiver.strip():
        raise ValueError("A receiver and positive timeout are required.")
    report("[1/6] Build and install the app.")
    device.build_install(no_launch=True, skip_if_current=True)
    report("[2/6] Launch the app.")
    device.launch()
    try:
        report("[3/6] Check the current receiver connection.")
        connected = device.connected(timeout)
        if connected is True:
            current = device.status()
            if current["connected"] and receiver_matches(current, receiver):
                report("[3.1/6] The configured receiver is already connected.")
            else:
                report("[3.1/6] A different receiver is connected. Disconnect it.")
                device.disconnect(timeout)
                connected = False
        if connected is False:
            report("[3.2/6] Connect to the configured receiver.")
            device.connect(receiver, timeout)
        elif connected is not True:
            raise RuntimeError("Invalid connection state.")
        report("[4/6] Open the Map tab and wait 10 seconds.")
        device.navigate("map")
        for remaining in range(MAP_WAIT_SECONDS, 0, -1):
            report(f"Map dwell: {remaining} second(s) remaining.")
            sleep(1)
        report("[5/6] Disconnect from the receiver.")
        device.disconnect(timeout)
        report("[6/6] Close the app.")
        device.close()
    except UnsafeSession:
        raise
    except (Exception, KeyboardInterrupt):
        cleanup(device, report)
        raise
    report("PASS: Receiver workflow completed.")


def main():
    parser = argparse.ArgumentParser(description="Physical mobile receiver workflow")
    parser.add_argument("--platform", choices=("ios", "android", "both"), required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--device", help="Override the configured device for one platform.")
    parser.add_argument("--receiver", help="Exact name or platform-native Bluetooth identifier.")
    parser.add_argument("--connection-timeout", type=int, default=60)
    args = parser.parse_args()
    platform = args.platform
    if args.connection_timeout < 1:
        parser.error("--connection-timeout must be greater than zero.")
    if platform == "both" and (args.device or args.receiver):
        parser.error("Use per-platform configuration for --platform both.")
    platforms = ("ios", "android") if platform == "both" else (platform,)
    try:
        params = load_parameters(args.config) if args.config.is_file() else {}
        targets = [(p, *resolve(p, params, args.device, args.receiver)) for p in platforms]
    except (OSError, ValueError):
        log("ERROR: Check setup JSON and platform device and receiver fields.")
        return 2
    devices = []
    for name, identifier, selector in targets:
        try:
            if name == "ios":
                from ..ios.device import IOSDevice
                device = IOSDevice(identifier)
            else:
                from ..android.device import AndroidDevice
                device = AndroidDevice(identifier)
        except ERRORS as error:
            detail = str(error) if isinstance(error, (RuntimeError, TimeoutError)) else type(error).__name__
            log(f"FAIL: {name} device preflight: {detail}")
            return 1

        devices.append((name, device, selector))

    for name, device, selector in devices:
        log(f"Starting {name} receiver workflow.")
        try:
            workflow(device, selector, args.connection_timeout)
        except ERRORS as error:
            detail = str(error) if isinstance(error, (RuntimeError, TimeoutError)) else type(error).__name__
            log(f"FAIL: {name}: {detail}")
            return 1
    return 0
