#!/usr/bin/env python3
"""Launch the already-installed iOS app without building or installing it."""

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


ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Launch the installed iOS app without building or installing it."
    )
    parser.add_argument("--device", help="iPhone UDID; prompts if multiple iPhones are available.")
    args = parser.parse_args()

    if platform.system() != "Darwin":
        print("ERROR: Launching an iOS app requires macOS with Xcode.")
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
    launched = run_step(
        f"Launch iOS app on {device.description}",
        [
            "xcrun",
            "devicectl",
            "device",
            "process",
            "launch",
            "--device",
            device.identifier,
            IOS_BUNDLE_IDENTIFIER,
        ],
        ROOT,
        failures,
    )
    if not launched:
        return 1
    print(f"Launched iOS app on {device.description}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
