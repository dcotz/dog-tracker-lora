#!/usr/bin/env python3
"""Terminate the installed iOS app without building, installing, or uninstalling it."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import tempfile
from pathlib import Path
from typing import Any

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


def find_app_process_id(data: dict[str, Any]) -> int | None:
    result = data.get("result")
    if not isinstance(result, dict):
        raise ValueError("Xcode returned an unexpected process list.")
    processes = result.get("runningProcesses")
    if not isinstance(processes, list):
        raise ValueError("Xcode returned an unexpected process list.")

    for process in processes:
        if not isinstance(process, dict):
            continue
        string_values = [value for value in process.values() if isinstance(value, str)]
        executable_path = next(
            (
                value.replace("\\", "/")
                for value in string_values
                if value.endswith(".app/DogTracking")
                or value.endswith(".app/DogTracking.debug.dylib")
            ),
            "",
        )
        if IOS_BUNDLE_IDENTIFIER not in string_values and not executable_path:
            if "DogTracking" not in string_values:
                continue

        for key, value in process.items():
            normalized_key = "".join(character for character in key.lower() if character.isalnum())
            if normalized_key not in {"pid", "processid", "processidentifier"}:
                continue
            if isinstance(value, int) and value > 0:
                return value
            if isinstance(value, str) and value.isdigit() and int(value) > 0:
                return int(value)
        raise ValueError("Xcode found the app process but did not report its process ID.")
    return None


def app_process_id(device_identifier: str) -> int | None:
    with tempfile.TemporaryDirectory(prefix="dog-tracker-processes-") as directory:
        output_path = Path(directory) / "processes.json"
        subprocess.run(
            [
                "xcrun",
                "devicectl",
                "device",
                "info",
                "processes",
                "--device",
                device_identifier,
                "--json-output",
                str(output_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        data = json.loads(output_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Xcode returned an unexpected process list.")
    return find_app_process_id(data)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Terminate the installed iOS app without building or uninstalling it."
    )
    parser.add_argument("--device", help="iPhone UDID; prompts if multiple iPhones are available.")
    args = parser.parse_args()

    if platform.system() != "Darwin":
        print("ERROR: Closing an iOS app requires macOS with Xcode.")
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
        print(f"Dog Tracking is not running on {device.description}; nothing to close.")
        return 0

    failures: list[str] = []
    closed = run_step(
        f"Close iOS app on {device.description}",
        [
            "xcrun",
            "devicectl",
            "device",
            "process",
            "terminate",
            "--device",
            device.identifier,
            "--pid",
            str(process_id),
        ],
        ROOT,
        failures,
    )
    if not closed:
        return 1
    print(f"Closed iOS app on {device.description}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
