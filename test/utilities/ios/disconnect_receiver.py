#!/usr/bin/env python3
"""Open Tracking and disconnect the currently connected receiver."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from pathlib import Path

from build_install import (
    IOS_BUNDLE_IDENTIFIER,
    command_error_detail,
    list_iphone_devices,
    run_step,
    select_device,
)


ROOT = Path(__file__).resolve().parents[3]
NAVIGATE_SCRIPT = Path(__file__).with_name("navigate.py")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Open Tracking and disconnect the connected receiver, if any."
    )
    parser.add_argument("--device", help="iPhone UDID; prompts if multiple iPhones are available.")
    args = parser.parse_args()

    if platform.system() != "Darwin":
        print("ERROR: iOS receiver disconnection requires macOS with Xcode.")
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

    disconnected = run_step(
        f"Disconnect receiver on {device.description}",
        [
            "xcrun",
            "devicectl",
            "device",
            "process",
            "launch",
            "--device",
            device.identifier,
            "--payload-url",
            "dogtracking://disconnect",
            IOS_BUNDLE_IDENTIFIER,
        ],
        ROOT,
        failures,
    )
    if not disconnected:
        return 1

    print(f"Disconnect requested on {device.description}; no saved receiver settings were cleared.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
