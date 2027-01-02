#!/usr/bin/env python3
"""Build the Android debug app from this checkout and install it if possible."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, NamedTuple, Sequence, TypeVar


ROOT = Path(__file__).resolve().parents[3]
ANDROID_DIR = ROOT / "apps" / "android"
APK = ANDROID_DIR / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"


class AndroidDevice(NamedTuple):
    serial: str
    description: str


T = TypeVar("T")


def parse_devices(output: str) -> list[AndroidDevice]:
    devices: list[AndroidDevice] = []
    for line in output.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 2:
            continue
        serial, state = fields[:2]
        if state != "device":
            print(f"Skipping Android device: adb state is {state}.")
            continue
        details = dict(field.split(":", 1) for field in fields[2:] if ":" in field)
        description = details.get("model", details.get("product", "Android")).replace("_", " ")
        devices.append(AndroidDevice(serial, description))
    return devices


def list_devices(adb: str) -> list[AndroidDevice]:
    result = subprocess.run(
        [adb, "devices", "-l"],
        check=True,
        capture_output=True,
        text=True,
    )
    return parse_devices(result.stdout)


def find_adb() -> str | None:
    adb_on_path = shutil.which("adb")
    if adb_on_path:
        return adb_on_path

    sdk_roots = [
        os.environ.get("ANDROID_HOME"),
        os.environ.get("ANDROID_SDK_ROOT"),
        str(Path.home() / "Library" / "Android" / "sdk"),
        str(Path.home() / "Android" / "Sdk"),
    ]
    for sdk_root in sdk_roots:
        if sdk_root:
            for name in ("adb", "adb.exe"):
                adb = Path(sdk_root) / "platform-tools" / name
                if adb.is_file() and os.access(adb, os.X_OK):
                    return str(adb)
    return None


def gradle_environment(adb: str | None) -> dict[str, str]:
    environment = os.environ.copy()
    android_home = environment.get("ANDROID_HOME")
    if android_home and Path(android_home).is_dir():
        return environment

    candidates = [
        environment.get("ANDROID_SDK_ROOT"),
        str(Path(adb).resolve().parent.parent) if adb else None,
        str(Path.home() / "Library" / "Android" / "sdk"),
        str(Path.home() / "Android" / "Sdk"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_dir():
            environment["ANDROID_HOME"] = candidate
            break
    return environment


def select_device(
    devices: Sequence[T],
    requested: str | None,
    identifier: Callable[[T], str],
    description: Callable[[T], str],
) -> T | None:
    if requested:
        for device in devices:
            if requested == identifier(device):
                return device
        raise ValueError(f"Requested Android device is not ready or connected.")

    if not devices:
        return None
    if len(devices) == 1:
        return devices[0]
    if not sys.stdin.isatty():
        raise ValueError("Multiple Android devices are connected; specify --device.")

    print("\nSelect an Android device:")
    for index, device in enumerate(devices, start=1):
        print(f"  {index}. {description(device)}")
    while True:
        choice = input("Number, or q to cancel: ").strip()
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


def run_step(
    label: str,
    command: list[str],
    cwd: Path,
    failures: list[str],
    environment: dict[str, str] | None = None,
) -> bool:
    print(f"\n== {label} ==")
    if "-s" not in command:
        print("$ " + " ".join(command))
    try:
        result = subprocess.run(command, cwd=cwd, env=environment, check=False)
    except FileNotFoundError as error:
        print(f"ERROR: Required command was not found: {error.filename}")
        failures.append(label)
        return False
    if result.returncode != 0:
        print(f"ERROR: {label} failed with exit code {result.returncode}.")
        failures.append(label)
        return False
    return True


def command_error_detail(error: Exception) -> str:
    if isinstance(error, subprocess.CalledProcessError):
        detail = error.stderr or error.stdout
        if detail:
            return detail.strip()
    return str(error)


PACKAGE = "com.dcotz.dogtracking"


def app_version_from_build_settings(source: str) -> tuple[str, str]:
    version = re.search(r"""(?m)^\s*versionName\s+['"]([^'"]+)['"]""", source)
    code = re.search(r"(?m)^\s*versionCode\s+(\d+)\s*$", source)
    if not version or not code:
        raise ValueError("Cannot read Android versionName and versionCode.")
    return version[1], code[1]


def installed_app_version(dump: str) -> tuple[str, str] | None:
    # An older debug APK can have the same version but no bench interface.
    if PACKAGE + ".RECEIVER_BENCH" not in dump:
        return None
    version = re.search(r"(?m)^\s*versionName=(\S+)", dump)
    code = re.search(r"(?m)^\s*versionCode=(\d+)\b", dump)
    return (version[1], code[1]) if version and code else None


def is_current_app(installed, project) -> bool:
    return installed is not None and installed == project


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the Android debug APK from this checkout and install it if possible."
    )
    parser.add_argument("--device", help="adb serial to install to; prompts if multiple are connected.")
    parser.add_argument("--no-launch", action="store_true", help="Install without launching.")
    parser.add_argument("--skip-if-current", action="store_true", help="Reuse a matching bench build.")
    args = parser.parse_args()

    adb = find_adb()
    devices: list[AndroidDevice] = []
    failures: list[str] = []
    if adb:
        try:
            devices = list_devices(adb)
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"ERROR: Could not query Android devices: {command_error_detail(error)}")
            failures.append("Android device detection")
    elif args.device:
        print("ERROR: adb was not found; install Android SDK Platform Tools.")
        failures.append("Android device detection")
    else:
        print("adb was not found; the APK will build, but installation will be skipped.")

    try:
        device = select_device(devices, args.device, lambda item: item.serial, lambda item: item.description)
    except ValueError as error:
        print(f"ERROR: {error}")
        device = None
        failures.append("Android device selection")

    if failures:
        return 1
    skip = False
    if device and adb:
        try:
            dump = subprocess.run([adb, "-s", device.serial, "shell", "dumpsys", "package", PACKAGE],
                                  capture_output=True, text=True, check=True, timeout=15).stdout
            project = app_version_from_build_settings((ANDROID_DIR / "app/build.gradle").read_text())
            skip = args.skip_if_current and is_current_app(installed_app_version(dump), project)
            if not skip and "versionCode=" in dump:
                running = subprocess.run([adb, "-s", device.serial, "shell", "pidof", PACKAGE],
                                         capture_output=True, timeout=10)
                if running.returncode != 1 or running.stderr or running.stdout.strip():
                    print("ERROR: Close Dog Tracking before replacing it. Check Hiking Mode first.")
                    return 1
        except (ValueError, OSError, subprocess.SubprocessError):
            print("ERROR: Could not verify installed Android build or process.")
            return 1
    if skip:
        print(f"Dog Tracking {project[0]} (build {project[1]}) is current. Skipping build and installation.")
    else:
        gradle = ANDROID_DIR / ("gradlew.bat" if os.name == "nt" else "gradlew")
        command = [str(gradle), ":app:assembleDebug"]
        if os.name == "nt":
            command.insert(0, "cmd")
            command.insert(1, "/c")
        if not run_step("Build Android debug APK", command, ANDROID_DIR, failures, gradle_environment(adb)):
            return 1
        if not device:
            print("No Android device selected. Built APK only.")
            return 0
        if not run_step("Install Android APK", [adb, "-s", device.serial, "install", "-r", str(APK)],
                        ROOT, failures):
            return 1
    if args.no_launch:
        print("Skipping app launch as requested.")
    elif not run_step("Launch Android app", [adb, "-s", device.serial, "shell", "am", "start",
                                            "-n", PACKAGE + "/.MainActivity"], ROOT, failures):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
