#!/usr/bin/env python3
"""Report whether the installed iOS app is connected to a receiver."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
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
        select_device,
    )
    from .close import app_process_id
else:
    from build_install import (
        IOS_BUNDLE_IDENTIFIER,
        command_error_detail,
        list_iphone_devices,
        select_device,
    )
    from close import app_process_id


ROOT = Path(__file__).resolve().parents[3]
STATUS_PATH = "Library/Application Support/receiver-connection-status.json"
STATUS_TIMEOUT_SECONDS = 20


def read_connection_status(device_identifier: str, request_id: str) -> dict[str, object]:
    deadline = time.monotonic() + STATUS_TIMEOUT_SECONDS
    with tempfile.TemporaryDirectory(prefix="dog-tracker-status-") as directory:
        output_path = Path(directory) / "receiver-connection-status.json"
        last_error = "The app did not return its connection status."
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
                    STATUS_PATH,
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
                    last_error = f"Could not read connection status: {error}"
                else:
                    if isinstance(response, dict) and response.get("requestID") == request_id:
                        return response
                    last_error = "The app returned status for a different request."
            else:
                detail = result.stderr or result.stdout
                if detail:
                    last_error = detail.strip()
            time.sleep(1)
    raise TimeoutError(f"Timed out waiting for connection status. {last_error}")


def request_connection_status(device_identifier: str) -> dict[str, object]:
    request_id = str(uuid.uuid4())
    url = f"dogtracking://connection-status?request={quote(request_id, safe='')}"
    subprocess.run(
        [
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
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return read_connection_status(device_identifier, request_id)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check whether Dog Tracking is connected to a receiver."
    )
    parser.add_argument("--device", help="iPhone UDID; prompts if multiple iPhones are available.")
    args = parser.parse_args()

    if platform.system() != "Darwin":
        print("ERROR: Checking an iOS receiver connection requires macOS with Xcode.")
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

    try:
        process_id = app_process_id(device.identifier)
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError, ValueError) as error:
        print(f"ERROR: Could not inspect iPhone processes: {command_error_detail(error)}")
        return 1

    if process_id is None:
        print(f"Dog Tracking is not running on {device.description}; no receiver is connected.")
        return 0

    try:
        print(f"Checking receiver connection on {device.description}...")
        response = request_connection_status(device.identifier)
    except (OSError, subprocess.SubprocessError, TimeoutError) as error:
        print(f"ERROR: Could not check connection: {command_error_detail(error)}")
        return 1

    connected = response.get("connected")
    if not isinstance(connected, bool):
        print("ERROR: The app returned malformed connection status.")
        return 1
    if not connected:
        print(f"Dog Tracking is not connected to a receiver on {device.description}.")
        return 0

    name = response.get("receiverName")
    identifier = response.get("receiverID")
    detail = f"{name}" if isinstance(name, str) and name else "receiver"
    if isinstance(identifier, str) and identifier:
        detail += f" ({identifier})"
    print(f"Dog Tracking is connected to {detail} on {device.description}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
