#!/usr/bin/env python3
"""Build, connect or disconnect, exercise the Map tab, then close the iOS app."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

if __package__:
    from .build_install import (
        IOS_BUNDLE_IDENTIFIER,
        command_error_detail,
        list_iphone_devices,
        select_device,
    )
    from .check_receiver_connection import request_connection_status
else:
    from build_install import (
        IOS_BUNDLE_IDENTIFIER,
        command_error_detail,
        list_iphone_devices,
        select_device,
    )
    from check_receiver_connection import request_connection_status


ROOT = Path(__file__).resolve().parents[3]
UTILITIES = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / "test" / "setup-parameters.json"
POLL_INTERVAL_SECONDS = 2
MAP_WAIT_SECONDS = 10


class WorkflowFailure(RuntimeError):
    pass


def load_parameters(path: Path) -> dict[str, object]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("The setup parameters file must contain a JSON object.")
    return data


def resolve_parameters(
    parameters: dict[str, object],
    device_override: str | None,
    receiver_override: str | None,
) -> tuple[str, str]:
    device = device_override or parameters.get("iphone_id")
    receiver = receiver_override or parameters.get("receiver_id")
    if not isinstance(device, str) or not device.strip():
        raise ValueError("Set iphone_id in test/setup-parameters.json or pass --device.")
    if not isinstance(receiver, str) or not receiver.strip():
        raise ValueError("Set receiver_id in test/setup-parameters.json or pass --receiver.")
    return device.strip(), receiver.strip()


def log(message: str) -> None:
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    print(f"[{timestamp}] {message}", flush=True)


def run_utility(script: str, *arguments: str) -> None:
    command = [sys.executable, str(UTILITIES / script), *arguments]
    log("Running: " + " ".join(command))
    result = subprocess.run(command, cwd=ROOT, check=False)
    if result.returncode:
        raise WorkflowFailure(f"{script} failed with exit code {result.returncode}.")


def send_app_url(device_identifier: str, url: str, action: str) -> None:
    command = [
        "xcrun",
        "devicectl",
        "device",
        "process",
        "launch",
        "--device",
        device_identifier,
        "--payload-url",
        url,
        IOS_BUNDLE_IDENTIFIER,
    ]
    log(f"{action}: {url}")
    try:
        result = subprocess.run(command, cwd=ROOT, check=False)
    except FileNotFoundError as error:
        raise WorkflowFailure(f"Required command was not found: {error.filename}") from error
    if result.returncode:
        raise WorkflowFailure(f"{action} failed with exit code {result.returncode}.")


def receiver_matches(response: dict[str, object], selector: str) -> bool:
    normalized = selector.casefold()
    return any(
        isinstance(response.get(field), str)
        and response[field].casefold() == normalized
        for field in ("receiverID", "receiverName")
    )


def wait_for_connection(
    device_identifier: str,
    expected_connected: bool,
    timeout_seconds: int,
    receiver: str | None = None,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    while True:
        response = request_connection_status(device_identifier)
        connected = response.get("connected")
        if not isinstance(connected, bool):
            raise WorkflowFailure("The app returned malformed connection status.")
        if connected == expected_connected:
            if connected and receiver and not receiver_matches(response, receiver):
                actual = response.get("receiverName") or response.get("receiverID") or "unknown receiver"
                raise WorkflowFailure(f"Connected to {actual}, not the requested receiver {receiver}.")
            return

        app_status = response.get("status")
        if isinstance(app_status, str) and app_status:
            log(f"App status: {app_status}")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            state = "connect" if expected_connected else "disconnect"
            raise WorkflowFailure(f"Timed out waiting for the app to {state}.")
        log(f"Still waiting for receiver to {'connect' if expected_connected else 'disconnect'}...")
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def disconnect_and_verify(device_identifier: str, timeout_seconds: int) -> None:
    send_app_url(device_identifier, "dogtracking://disconnect", "Request receiver disconnect")
    wait_for_connection(device_identifier, False, timeout_seconds)


def cleanup(device_identifier: str, device_udid: str) -> None:
    log("Attempting cleanup: disconnect receiver and close app.")
    try:
        disconnect_and_verify(device_identifier, 15)
    except (OSError, subprocess.SubprocessError, TimeoutError, WorkflowFailure) as error:
        log(f"Cleanup disconnect failed: {error}")
    try:
        run_utility("close.py", "--device", device_udid)
    except (OSError, subprocess.SubprocessError, WorkflowFailure) as error:
        log(f"Cleanup close failed: {error}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the iOS receiver connection and Map workflow test."
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="JSON test parameters file.")
    parser.add_argument("--device", help="Override the iPhone UDID from the config file.")
    parser.add_argument(
        "--receiver",
        help="Override the receiver name or full Bluetooth UUID from the config file.",
    )
    parser.add_argument(
        "--connection-timeout",
        type=int,
        default=60,
        help="Seconds to wait for connection or disconnection (default: 60).",
    )
    args = parser.parse_args()
    if args.connection_timeout < 1:
        parser.error("--connection-timeout must be greater than zero.")
    if platform.system() != "Darwin":
        print("ERROR: The iOS workflow requires macOS with Xcode.")
        return 2

    try:
        parameters = load_parameters(args.config) if args.config.is_file() else {}
        device_udid, receiver = resolve_parameters(parameters, args.device, args.receiver)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"ERROR: Could not load test parameters: {error}")
        return 2

    try:
        devices = list_iphone_devices()
        device = select_device(devices, device_udid, lambda item: item.udid, lambda item: item.description)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"ERROR: Could not select an iPhone: {command_error_detail(error)}")
        return 1
    if not device:
        print("ERROR: The requested iPhone is not available.")
        return 1

    app_started = False
    log(f"Starting receiver workflow on {device.description} ({device.udid}).")
    try:
        log("[1/6] Build and install the app.")
        run_utility(
            "build_install.py",
            "--device",
            device.udid,
            "--no-launch",
            "--skip-if-current",
        )

        log("[2/6] Launch the app.")
        run_utility("launch.py", "--device", device.udid)
        app_started = True

        log("[3/6] Check the current receiver connection.")
        response = request_connection_status(device.identifier)
        connected = response.get("connected")
        if not isinstance(connected, bool):
            raise WorkflowFailure("The app returned malformed connection status.")
        if connected:
            log(
                "Initially connected to "
                + str(response.get("receiverName") or response.get("receiverID") or "a receiver")
                + "."
            )
            log("[3.1/6] A receiver is connected; disconnect it.")
            disconnect_and_verify(device.identifier, args.connection_timeout)
        else:
            log(f"[3.2/6] No receiver is connected; connect to {receiver}.")
            selector = receiver
            send_app_url(
                device.identifier,
                f"dogtracking://connect?receiver={quote(selector, safe='')}",
                f"Request connection to {selector}",
            )
            wait_for_connection(
                device.identifier,
                True,
                args.connection_timeout,
                receiver=selector,
            )

        log("[4/6] Open the Map tab and wait 10 seconds.")
        run_utility("navigate.py", "--tab", "map", "--device", device.udid)
        for remaining in range(MAP_WAIT_SECONDS, 0, -1):
            log(f"Map dwell: {remaining} second(s) remaining.")
            time.sleep(1)

        log("[5/6] Disconnect from the receiver.")
        disconnect_and_verify(device.identifier, args.connection_timeout)

        log("[6/6] Close the app.")
        run_utility("close.py", "--device", device.udid)
        app_started = False
        log("PASS: Receiver workflow completed.")
        return 0
    except (OSError, subprocess.SubprocessError, TimeoutError, WorkflowFailure) as error:
        log(f"FAIL: {error}")
        if app_started:
            cleanup(device.identifier, device.udid)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
