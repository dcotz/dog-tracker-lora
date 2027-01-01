#!/usr/bin/env python3
"""Navigate to a tab in the installed iOS app."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
from pathlib import Path

from build_install import (
    IOS_BUNDLE_IDENTIFIER,
    command_error_detail,
    list_iphone_devices,
    run_step,
    select_device,
)


ROOT = Path(__file__).resolve().parents[3]
TABS = ("map", "compass", "tracking", "status", "messages")


def main() -> int:
    parser = argparse.ArgumentParser(description="Open a tab in the installed iOS app.")
    parser.add_argument("--tab", required=True, type=str.lower, choices=TABS)
    parser.add_argument("--device", help="iPhone UDID; prompts if multiple iPhones are available.")
    args = parser.parse_args()

    if platform.system() != "Darwin":
        print("ERROR: iOS navigation requires macOS with Xcode.")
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

    url = f"dogtracking://tab/{args.tab}"
    failures: list[str] = []
    navigated = run_step(
        f"Open {args.tab.title()} tab on {device.description}",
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
    if not navigated:
        return 1
    print(f"Opened {args.tab.title()} tab on {device.description}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
