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


def phase_build_install(device: MobileDevice, report=log):
    report("[1/6] Check installed version and build. Install the project build if needed.")
    device.build_install(no_launch=True, skip_if_current=True)


def phase_launch(device: MobileDevice, report=log, sleep=time.sleep):
    report("[2/6] Launch the app.")
    device.launch()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if device.running():
            return
        sleep(1)
    raise TimeoutError("Mobile app did not start.")


def phase_select_receiver(device: MobileDevice, receiver: str, timeout: int, report=log) -> str:
    report("[3/6] Check the current receiver connection.")
    connected = device.connected(timeout)
    if connected is True:
        current = device.status()
        if current["connected"] and receiver_matches(current, receiver):
            report("[3.1/6] The configured receiver is already connected.")
            receiver_id = current.get("receiverID")
            if isinstance(receiver_id, str) and receiver_id:
                return receiver_id
            raise RuntimeError("Connected receiver status omitted its native ID.")
        report("[3.1/6] A different receiver is connected. Disconnect it.")
        device.disconnect(timeout)
    elif connected is not False:
        raise RuntimeError("Invalid connection state.")

    report("[3.2/6] Connect to the configured receiver.")
    device.connect(receiver, timeout)
    current = device.status()
    receiver_id = current.get("receiverID")
    if not current["connected"] or not isinstance(receiver_id, str) or not receiver_id:
        raise RuntimeError("Configured receiver connection was not verified.")
    report("Verified connection to the configured receiver.")
    return receiver_id


def phase_map(device: MobileDevice, receiver_id: str, *, report=log, sleep=time.sleep):
    report("[4/6] Open the Map tab and wait 10 seconds.")
    device.navigate("map")
    for remaining in range(MAP_WAIT_SECONDS, 0, -1):
        report(f"Map dwell: {remaining} second(s) remaining.")
        sleep(1)
    current = device.status()
    current_receiver_id = current.get("receiverID")
    if (not current["connected"] or not isinstance(current_receiver_id, str)
            or current_receiver_id.casefold() != receiver_id.casefold()):
        raise RuntimeError("Configured receiver disconnected while Map was open.")


def phase_disconnect(device: MobileDevice, timeout: int, report=log):
    report("[5/6] Disconnect from the receiver.")
    device.disconnect(timeout)
    if device.status()["connected"]:
        raise RuntimeError("Receiver remained connected after disconnect.")


def phase_close(device: MobileDevice, report=log):
    report("[6/6] Close the app.")
    device.close()
    if device.running():
        raise RuntimeError("Mobile app remained running after close.")


def workflow(device: MobileDevice, receiver: str, timeout: int, *, report=log, sleep=time.sleep):
    if timeout < 1 or not receiver.strip():
        raise ValueError("A receiver and positive timeout are required.")
    phase_build_install(device, report)
    try:
        phase_launch(device, report, sleep)
        receiver_id = phase_select_receiver(device, receiver, timeout, report)
        phase_map(device, receiver_id, report=report, sleep=sleep)
        phase_disconnect(device, timeout, report)
        phase_close(device, report)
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
