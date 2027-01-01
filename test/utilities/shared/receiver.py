"""One receiver scenario. Adapters verify each operation or raise an exception."""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Protocol

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "setup-parameters.json"
MAP_WAIT_SECONDS = 10
ERRORS = (ValueError, RuntimeError, OSError, subprocess.SubprocessError, EOFError)


class UnsafeSession(RuntimeError):
    """Do not disconnect or close a session that may be in active use."""


class MobileDevice(Protocol):
    """Timeouts are seconds. Never silently accept a missing acknowledgement."""

    def build_install(self, *, no_launch: bool, skip_if_current: bool) -> None: ...
    def launch(self) -> None: ...
    def connected(self, timeout: int) -> bool:
        """Return a validated current state, never a saved identity."""
        ...
    def connect(self, selector: str, timeout: int) -> None:
        """Wait for a live receiver matching the selected name or native ID."""
        ...
    def disconnect(self, timeout: int) -> None:
        """Verify disconnected, including when already disconnected."""
        ...
    def navigate(self, tab: str) -> None: ...
    def close(self) -> None:
        """Verify process exit."""
        ...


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
    receiver = receiver_override or parameters.get(platform + "_receiver_id", parameters.get("receiver_id"))
    if not isinstance(device, str) or not device.strip():
        raise ValueError(f"Set {key} or pass --device.")
    if not isinstance(receiver, str) or not receiver.strip():
        raise ValueError("Set receiver_id or pass --receiver.")
    return device.strip(), receiver.strip()


def receiver_matches(response, selector):
    return bool(selector) and any(isinstance(response.get(key), str)
                                  and response[key].casefold() == selector.casefold()
                                  for key in ("receiverID", "receiverName"))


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
            report("[3.1/6] A receiver is connected. Disconnect it.")
            device.disconnect(timeout)
        elif connected is False:
            report("[3.2/6] No receiver is connected. Connect to the configured receiver.")
            device.connect(receiver, timeout)
        else:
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


def main(platform=None):
    parser = argparse.ArgumentParser(description="Physical mobile receiver workflow")
    if platform is None:
        parser.add_argument("--platform", choices=("ios", "android", "both"), required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--device", help="Override the configured device for one platform.")
    parser.add_argument("--receiver", help="Exact name or platform-native Bluetooth identifier.")
    parser.add_argument("--connection-timeout", type=int, default=60)
    args = parser.parse_args()
    platform = platform or args.platform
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
    for name, identifier, selector in targets:
        log(f"Starting {name} receiver workflow.")
        try:
            if name == "ios":
                from ..ios.run_receiver_workflow import IOSDevice
                device = IOSDevice(identifier)
            else:
                from ..android.run_receiver_workflow import AndroidDevice, Tablet
                device = AndroidDevice(Tablet(identifier))
            workflow(device, selector, args.connection_timeout)
        except ERRORS as error:
            detail = str(error) if isinstance(error, (RuntimeError, TimeoutError)) else type(error).__name__
            log(f"FAIL: {name}: {detail}")
            return 1
    return 0
