#!/usr/bin/env python3
"""Navigate to a tab in the installed Android app."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

from build_install import (
    command_error_detail,
    find_adb,
    list_devices,
    run_step,
    select_device,
)


ROOT = Path(__file__).resolve().parents[3]
PACKAGE_ID = "com.dcotz.dogtracking"
ACTIVITY = f"{PACKAGE_ID}/.MainActivity"
TAB_ACTION = f"{PACKAGE_ID}.OPEN_TAB"
TABS = ("map", "compass", "tracking", "status", "messages")


def main() -> int:
    parser = argparse.ArgumentParser(description="Open a tab in the installed Android app.")
    parser.add_argument("--tab", required=True, type=str.lower, choices=TABS)
    parser.add_argument("--device", help="adb serial; prompts if multiple devices are connected.")
    args = parser.parse_args()

    adb = find_adb()
    if not adb:
        print("ERROR: adb was not found; install Android SDK Platform Tools.")
        return 1

    try:
        devices = list_devices(adb)
        device = select_device(
            devices,
            args.device,
            lambda item: item.serial,
            lambda item: item.description,
        )
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f"ERROR: Could not select an Android device: {command_error_detail(error)}")
        return 1

    if not device:
        print("ERROR: No Android device is available.")
        return 1

    try:
        installed = subprocess.run(
            [adb, "-s", device.serial, "shell", "pm", "path", PACKAGE_ID],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"ERROR: Could not check the installed Android app: {command_error_detail(error)}")
        return 1

    if not installed.stdout.strip().startswith("package:"):
        print("ERROR: The app is not installed. Run test/utilities/android/build_install.py first.")
        return 1

    failures: list[str] = []
    navigated = run_step(
        f"Open {args.tab.title()} tab on {device.description}",
        [
            adb,
            "-s",
            device.serial,
            "shell",
            "am",
            "start",
            "-n",
            ACTIVITY,
            "-a",
            TAB_ACTION,
            "--es",
            "tab",
            args.tab,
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
