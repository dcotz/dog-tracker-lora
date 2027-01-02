#!/usr/bin/env python3
"""Scan for receivers on an iPhone and prompt which one to connect."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import quote

if __package__:
    from .build_install import (
        IOS_BUNDLE_IDENTIFIER,
        command_error_detail,
        list_iphone_devices,
        run_step,
        select_device,
    )
else:
    from build_install import (
        IOS_BUNDLE_IDENTIFIER,
        command_error_detail,
        list_iphone_devices,
        run_step,
        select_device,
    )


ROOT = Path(__file__).resolve().parents[3]
NAVIGATE_SCRIPT = Path(__file__).with_name("navigate.py")
SCAN_RESULTS_PATH = "Library/Application Support/receiver-scan-results.json"
SCAN_TIMEOUT_SECONDS = 30


def read_scan_results(device_identifier: str, request_id: str) -> dict[str, object]:
    deadline = time.monotonic() + SCAN_TIMEOUT_SECONDS
    with tempfile.TemporaryDirectory(prefix="dog-tracker-scan-") as directory:
        output_path = Path(directory) / "receiver-scan-results.json"
        last_error = "The app did not return scan results."
        print("Waiting for the iPhone to finish its receiver scan...")
        while time.monotonic() < deadline:
            result = subprocess.run(
                [
                    "xcrun",
                    "devicectl",
                    "device",
                    "copy",
                    "from",
                    "--device",
                    device_identifier,
                    "--source",
                    SCAN_RESULTS_PATH,
                    "--destination",
                    str(output_path),
                    "--domain-type",
                    "appDataContainer",
                    "--domain-identifier",
                    IOS_BUNDLE_IDENTIFIER,
                    "--timeout",
                    "5",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode == 0 and output_path.is_file():
                try:
                    response = json.loads(output_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError) as error:
                    last_error = f"Could not read scan results: {error}"
                else:
                    if isinstance(response, dict) and response.get("requestID") == request_id:
                        return response
                    last_error = "The app returned results for a different scan request."
            else:
                detail = result.stderr or result.stdout
                if detail:
                    last_error = detail.strip()
            time.sleep(1)
    raise TimeoutError(f"Timed out waiting for receiver scan results. {last_error}")


def choose_receiver(devices: list[dict[str, str]]) -> dict[str, str] | None:
    print("\nReceivers found:")
    for index, device in enumerate(devices, start=1):
        print(f"  {index}. {device['name']} ({device['id']})")

    while True:
        choice = input("Choose a receiver number, or q to cancel: ").strip()
        if choice.lower() == "q":
            return None
        try:
            index = int(choice)
        except ValueError:
            print("Enter a listed number or q.")
            continue
        if 1 <= index <= len(devices):
            return devices[index - 1]
        print("Enter a listed number or q.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scan for receivers on an iPhone and prompt which one to connect."
    )
    parser.add_argument("--device", help="iPhone UDID; prompts if multiple iPhones are available.")
    args = parser.parse_args()

    if platform.system() != "Darwin":
        print("ERROR: iOS receiver connection requires macOS with Xcode.")
        return 2
    if not sys.stdin.isatty():
        print("ERROR: Receiver selection requires an interactive terminal.")
        return 2

    try:
        devices = list_iphone_devices()
        device = select_device(
            devices,
            args.device,
            lambda item: item.udid,
            lambda item: item.description,
        )
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError, ValueError) as error:
        print(f"ERROR: Could not select an iPhone: {command_error_detail(error)}")
        return 1

    if not device:
        print("ERROR: No paired iPhone is available.")
        return 1

    failures: list[str] = []
    navigated = run_step(
        f"Open Tracking tab on {device.description}",
        [
            sys.executable,
            str(NAVIGATE_SCRIPT),
            "--tab",
            "tracking",
            "--device",
            device.udid,
        ],
        ROOT,
        failures,
    )
    if not navigated:
        return 1

    request_id = str(uuid.uuid4())
    url = f"dogtracking://scan?request={quote(request_id, safe='')}"
    requested = run_step(
        f"Scan for receivers on {device.description}",
        [
            "xcrun",
            "devicectl",
            "device",
            "process",
            "launch",
            "--device",
            device.identifier,
            "--payload-url",
            url,
            IOS_BUNDLE_IDENTIFIER,
        ],
        ROOT,
        failures,
    )
    if not requested:
        return 1

    try:
        response = read_scan_results(device.identifier, request_id)
    except (OSError, subprocess.SubprocessError, TimeoutError) as error:
        print(f"ERROR: {error}")
        return 1

    if response.get("error"):
        print(f"ERROR: iPhone scan failed: {response['error']}")
        return 1
    raw_devices = response.get("devices")
    if not isinstance(raw_devices, list):
        print("ERROR: The iPhone returned malformed receiver scan results.")
        return 1
    devices = [
        {"id": item["id"], "name": item["name"]}
        for item in raw_devices
        if isinstance(item, dict)
        and isinstance(item.get("id"), str)
        and isinstance(item.get("name"), str)
    ]
    if not devices:
        print("No receivers were found.")
        return 1

    receiver = choose_receiver(devices)
    if not receiver:
        print("Cancelled; no receiver was connected.")
        return 0

    url = f"dogtracking://connect?receiver={quote(receiver['id'], safe='')}"
    connected = run_step(
        f"Connect to {receiver['name']} on {device.description}",
        [
            "xcrun",
            "devicectl",
            "device",
            "process",
            "launch",
            "--device",
            device.identifier,
            "--payload-url",
            url,
            IOS_BUNDLE_IDENTIFIER,
        ],
        ROOT,
        failures,
    )
    if not connected:
        return 1

    print(f"Connection requested for {receiver['name']}. Check the Tracking tab for the result.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
