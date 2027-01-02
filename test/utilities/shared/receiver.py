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
    """Flush each event so an IDE shows progress during long device operations."""
    print(datetime.now().astimezone().isoformat(timespec="seconds"), message, flush=True)


def load_parameters(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("The setup parameters file must contain a JSON object.")
    return data


def resolve(platform, parameters, device_override, receiver_override):
    if not isinstance(parameters, dict):
        raise ValueError("Expected a JSON object.")
    # The phone identifier selects a USB device. The receiver selector chooses
    # a Bluetooth peripheral and can use a different native ID on each OS.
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
        report("Cleanup confirmed receiver disconnection.")
    except UnsafeSession:
        report("Unsafe to interrupt session. Leaving app open.")
        return
    except ERRORS:
        report("Cleanup disconnect failed.")
    try:
        device.close()
        report("Cleanup confirmed app closure.")
    except ERRORS:
        report("Cleanup close failed or unsafe. Check the app manually.")


def phase_build_install(device: MobileDevice, report=log):
    report("Check installed version and build. Install the project build if needed.")
    device.build_install(no_launch=True, skip_if_current=True)


def phase_launch(device: MobileDevice, report=log, sleep=time.sleep):
    report("Launch the app.")
    device.launch()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if device.running():
            report("App process is running.")
            return
        sleep(1)
    raise TimeoutError("Mobile app did not start.")


def phase_select_receiver(device: MobileDevice, receiver: str, timeout: int, report=log) -> str:
    # The app can reconnect on launch. Wait for that attempt before scanning.
    # Return the native ID so later checks detect a switch to a namesake.
    report(f"Checking the current receiver connection (timeout {timeout}s).")
    connected = device.connected(timeout)
    if connected is True:
        current = device.status()
        if current["connected"] and receiver_matches(current, receiver):
            report("The configured receiver is already connected.")
            receiver_id = current.get("receiverID")
            if isinstance(receiver_id, str) and receiver_id:
                return receiver_id
            raise RuntimeError("Connected receiver status omitted its native ID.")
        report("A different receiver is connected. Disconnect it.")
        device.disconnect(timeout)
    elif connected is not False:
        raise RuntimeError("Invalid connection state.")

    report("Connect to the configured receiver.")
    device.connect(receiver, timeout)
    current = device.status()
    receiver_id = current.get("receiverID")
    if not current["connected"] or not isinstance(receiver_id, str) or not receiver_id:
        raise RuntimeError("Configured receiver connection was not verified.")
    report("Verified connection to the configured receiver.")
    return receiver_id


def phase_map(device: MobileDevice, receiver_id: str, *, report=log, sleep=time.sleep):
    report(f"Open Map and check the receiver again after {MAP_WAIT_SECONDS}s.")
    device.navigate("map")
    for _ in range(MAP_WAIT_SECONDS):
        sleep(1)
    current = device.status()
    current_receiver_id = current.get("receiverID")
    if (not current["connected"] or not isinstance(current_receiver_id, str)
            or current_receiver_id.casefold() != receiver_id.casefold()):
        raise RuntimeError("Configured receiver disconnected while Map was open.")
    report("Map check complete. The same receiver is connected.")


def phase_disconnect(device: MobileDevice, timeout: int, report=log):
    report("Disconnect from the receiver.")
    device.disconnect(timeout)
    if device.status()["connected"]:
        raise RuntimeError("Receiver remained connected after disconnect.")
    report("App status confirms the receiver is disconnected.")


def phase_close(device: MobileDevice, report=log):
    report("Close the app.")
    device.close()
    if device.running():
        raise RuntimeError("Mobile app remained running after close.")
    report("Verified that the app process stopped.")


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
    # Check every target before changing either device. Run them sequentially
    # because the two phones can be configured to use the same handheld.
    devices = []
    for name, identifier, selector in targets:
        log(f"Checking access to the configured {name} device.")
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
