#!/usr/bin/env python3
"""Build the Android and iOS apps from this checkout and install where possible."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, NamedTuple, Sequence, TypeVar


ROOT = Path(__file__).resolve().parents[1]
ANDROID_DIR = ROOT / "apps" / "android"
IOS_DIR = ROOT / "apps" / "ios"
IOS_PROJECT = IOS_DIR / "DogTracking.xcodeproj"
IOS_SCHEME = "DogTracking"
ANDROID_APK = ANDROID_DIR / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
IOS_DERIVED_DATA = IOS_DIR / "DerivedData"


class AndroidDevice(NamedTuple):
    serial: str
    description: str


class IOSDevice(NamedTuple):
    identifier: str
    udid: str
    description: str


T = TypeVar("T")


def parse_android_devices(output: str) -> list[AndroidDevice]:
    devices: list[AndroidDevice] = []
    for line in output.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 2:
            continue
        serial, state = fields[:2]
        if state != "device":
            print(f"Skipping Android device {serial}: adb state is {state}.")
            continue
        details = dict(field.split(":", 1) for field in fields[2:] if ":" in field)
        description = details.get("model", details.get("product", serial)).replace("_", " ")
        devices.append(AndroidDevice(serial, description))
    return devices


def find_adb() -> str | None:
    adb_on_path = shutil.which("adb")
    if adb_on_path:
        return adb_on_path

    sdk_roots = [
        os.environ.get("ANDROID_HOME"),
        os.environ.get("ANDROID_SDK_ROOT"),
        str(Path.home() / "Library" / "Android" / "sdk"),
    ]
    for sdk_root in sdk_roots:
        if sdk_root:
            adb = Path(sdk_root) / "platform-tools" / "adb"
            if adb.is_file() and os.access(adb, os.X_OK):
                return str(adb)
    return None


def list_android_devices(adb: str) -> list[AndroidDevice]:
    result = subprocess.run(
        [adb, "devices", "-l"],
        check=True,
        capture_output=True,
        text=True,
    )
    return parse_android_devices(result.stdout)


def list_ios_devices() -> list[IOSDevice]:
    with tempfile.TemporaryDirectory(prefix="dog-tracker-devices-") as directory:
        output_path = Path(directory) / "devices.json"
        subprocess.run(
            [
                "xcrun",
                "devicectl",
                "list",
                "devices",
                "--json-output",
                str(output_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        data = json.loads(output_path.read_text(encoding="utf-8"))

    if not isinstance(data, dict) or not isinstance(data.get("result"), dict):
        raise ValueError("Xcode returned an unexpected device list.")
    devices = data["result"].get("devices", [])
    if not isinstance(devices, list):
        raise ValueError("Xcode returned an unexpected device list.")

    iphone_devices: list[IOSDevice] = []
    for device in devices:
        if not isinstance(device, dict):
            continue
        hardware = device.get("hardwareProperties", {})
        connection = device.get("connectionProperties", {})
        if not isinstance(hardware, dict) or not isinstance(connection, dict):
            continue
        if (
            hardware.get("platform") != "iOS"
            or hardware.get("reality") != "physical"
            or 1 not in hardware.get("supportedDeviceFamilies", [])
            or connection.get("pairingState") != "paired"
        ):
            continue
        identifier = device.get("identifier")
        udid = hardware.get("udid")
        if not identifier or not udid:
            continue
        properties = device.get("deviceProperties", {})
        if not isinstance(properties, dict):
            properties = {}
        description = (
            properties.get("name")
            or hardware.get("marketingName")
            or hardware.get("productType")
            or "iPhone"
        )
        iphone_devices.append(IOSDevice(identifier, udid, description))
    return iphone_devices


def command_error_detail(error: Exception) -> str:
    if isinstance(error, subprocess.CalledProcessError):
        detail = error.stderr or error.stdout
        if detail:
            return detail.strip()
    return str(error)


def select_device(
    devices: Sequence[T],
    requested: str | None,
    identifier: Callable[[T], str],
    description: Callable[[T], str],
    option_name: str,
) -> T | None:
    if requested:
        for device in devices:
            if requested == identifier(device):
                return device
        raise ValueError(f"{option_name} {requested!r} is not a ready connected device.")

    if not devices:
        return None
    if len(devices) == 1:
        return devices[0]
    if not sys.stdin.isatty():
        raise ValueError(
            f"Multiple devices are connected; rerun interactively or specify {option_name}."
        )

    print(f"\nSelect a {option_name.removeprefix('--').replace('-', ' ')}:")
    for index, device in enumerate(devices, start=1):
        print(f"  {index}. {description(device)} ({identifier(device)})")
    while True:
        choice = input("Number, or q to skip installation: ").strip()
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


def run_step(label: str, command: list[str], cwd: Path, failures: list[str]) -> bool:
    print(f"\n== {label} ==")
    print("$ " + " ".join(command))
    try:
        result = subprocess.run(command, cwd=cwd, check=False)
    except FileNotFoundError as error:
        print(f"ERROR: Required command was not found: {error.filename}")
        failures.append(label)
        return False
    if result.returncode != 0:
        print(f"ERROR: {label} failed with exit code {result.returncode}.")
        failures.append(label)
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build both apps from the current checkout and install on available devices."
    )
    parser.add_argument(
        "--android-device",
        help="Install to this adb serial; prompts if multiple devices are connected.",
    )
    parser.add_argument(
        "--ios-device",
        help="Install to this iPhone UDID; prompts if multiple devices are connected.",
    )
    args = parser.parse_args()

    if platform.system() != "Darwin":
        print("ERROR: iOS device builds and installs require macOS with Xcode.")
        return 2

    failures: list[str] = []
    adb = find_adb()
    android_devices: list[AndroidDevice] = []
    if adb:
        try:
            android_devices = list_android_devices(adb)
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"ERROR: Could not query Android devices: {command_error_detail(error)}")
            failures.append("Android device detection")
    elif args.android_device:
        print("ERROR: adb was not found; install Android SDK Platform Tools.")
        failures.append("Android device detection")
    else:
        print("adb was not found; Android will build, but installation will be skipped.")

    try:
        ios_devices = list_ios_devices()
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError, ValueError) as error:
        print(f"ERROR: Could not query iOS devices: {command_error_detail(error)}")
        ios_devices = []
        failures.append("iOS device detection")

    try:
        android_device = select_device(
            android_devices,
            args.android_device,
            lambda device: device.serial,
            lambda device: device.description,
            "--android-device",
        )
    except ValueError as error:
        print(f"ERROR: {error}")
        android_device = None
        failures.append("Android device selection")

    try:
        ios_device = select_device(
            ios_devices,
            args.ios_device,
            lambda device: device.udid,
            lambda device: device.description,
            "--ios-device",
        )
    except ValueError as error:
        print(f"ERROR: {error}")
        ios_device = None
        failures.append("iOS device selection")

    gradle = ANDROID_DIR / "gradlew"
    android_built = run_step(
        "Build Android debug APK",
        [str(gradle), ":app:assembleDebug"],
        ANDROID_DIR,
        failures,
    )
    if android_built and android_device:
        if run_step(
            f"Install Android APK on {android_device.description}",
            [adb or "adb", "-s", android_device.serial, "install", "-r", str(ANDROID_APK)],
            ROOT,
            failures,
        ):
            print(f"Installed Android app on {android_device.description}.")
    elif android_built:
        print(f"No Android device selected; built APK at {ANDROID_APK}, installation skipped.")

    if ios_device:
        destination = f"id={ios_device.udid}"
        product_directory = "Debug-iphoneos"
    else:
        destination = "generic/platform=iOS Simulator"
        product_directory = "Debug-iphonesimulator"
        print("No iPhone selected; building the iOS Simulator app and skipping installation.")

    xcodebuild = [
        "xcodebuild",
        "-project",
        str(IOS_PROJECT),
        "-scheme",
        IOS_SCHEME,
        "-configuration",
        "Debug",
        "-destination",
        destination,
        "-derivedDataPath",
        str(IOS_DERIVED_DATA),
    ]
    if not ios_device:
        xcodebuild.append("CODE_SIGNING_ALLOWED=NO")
    xcodebuild.append("build")

    ios_built = run_step("Build iOS app", xcodebuild, ROOT, failures)
    ios_app = IOS_DERIVED_DATA / "Build" / "Products" / product_directory / "DogTracking.app"
    if ios_built and ios_device:
        if not ios_app.is_dir():
            print(f"ERROR: Expected iOS app bundle was not produced: {ios_app}")
            failures.append("iOS app output")
        elif run_step(
            f"Install iOS app on {ios_device.description}",
            [
                "xcrun",
                "devicectl",
                "device",
                "install",
                "app",
                "--device",
                ios_device.identifier,
                str(ios_app),
            ],
            ROOT,
            failures,
        ):
            print(f"Installed iOS app on {ios_device.description}.")

    if failures:
        print("\nFinished with errors: " + ", ".join(failures))
        return 1
    print("\nBuild/install run completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
