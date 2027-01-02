#!/usr/bin/env python3
"""Build the iOS app from this checkout and install it if possible."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable, NamedTuple, Sequence, TypeVar


ROOT = Path(__file__).resolve().parents[3]
IOS_DIR = ROOT / "apps" / "ios"
IOS_PROJECT = IOS_DIR / "DogTracking.xcodeproj"
IOS_SCHEME = "DogTracking"
IOS_BUNDLE_IDENTIFIER = "com.dcotz.DogTracking"
DERIVED_DATA = Path.home() / "Library" / "Developer" / "Xcode" / "DerivedData" / "DogTrackingBuildInstall"


class IOSDevice(NamedTuple):
    identifier: str
    udid: str
    description: str


T = TypeVar("T")
AppVersion = tuple[str, str]


def list_iphone_devices() -> list[IOSDevice]:
    with tempfile.TemporaryDirectory(prefix="dog-tracker-devices-") as directory:
        output_path = Path(directory) / "devices.json"
        subprocess.run(
            ["xcrun", "devicectl", "list", "devices", "--json-output", str(output_path)],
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

    iphones: list[IOSDevice] = []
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
        iphones.append(IOSDevice(identifier, udid, description))
    return iphones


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
        raise ValueError(f"iPhone {requested!r} is not paired or available to Xcode.")

    if not devices:
        return None
    if len(devices) == 1:
        return devices[0]
    if not sys.stdin.isatty():
        raise ValueError("Multiple iPhones are available; specify --device.")

    print("\nSelect an iPhone:")
    for index, device in enumerate(devices, start=1):
        print(f"  {index}. {description(device)} ({identifier(device)})")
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


def command_error_detail(error: Exception) -> str:
    if isinstance(error, subprocess.CalledProcessError):
        detail = error.stderr or error.stdout
        if detail:
            return detail.strip()
    return str(error)


def app_version_from_build_settings(data: object) -> AppVersion:
    if not isinstance(data, list):
        raise ValueError("Xcode returned unexpected build settings.")
    for target in data:
        if not isinstance(target, dict) or target.get("target") != IOS_SCHEME:
            continue
        settings = target.get("buildSettings")
        if not isinstance(settings, dict):
            raise ValueError("Xcode returned incomplete app build settings.")
        version = settings.get("MARKETING_VERSION")
        build = settings.get("CURRENT_PROJECT_VERSION")
        if not isinstance(version, str) or not isinstance(build, str):
            raise ValueError("The app build settings are missing the version or build number.")
        return version, build
    raise ValueError("Xcode did not return build settings for the app target.")


def project_app_version() -> AppVersion:
    result = subprocess.run(
        [
            "xcodebuild",
            "-showBuildSettings",
            "-json",
            "-project",
            str(IOS_PROJECT),
            "-scheme",
            IOS_SCHEME,
            "-configuration",
            "Debug",
            "-destination",
            "generic/platform=iOS",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return app_version_from_build_settings(json.loads(result.stdout))


def installed_app_version(device_identifier: str) -> AppVersion | None:
    with tempfile.TemporaryDirectory(prefix="dog-tracker-installed-app-") as directory:
        output_path = Path(directory) / "apps.json"
        subprocess.run(
            [
                "xcrun",
                "devicectl",
                "device",
                "info",
                "apps",
                "--device",
                device_identifier,
                "--bundle-id",
                IOS_BUNDLE_IDENTIFIER,
                "--json-output",
                str(output_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        data = json.loads(output_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("result"), dict):
        raise ValueError("Xcode returned an unexpected installed-app list.")
    apps = data["result"].get("apps")
    if not isinstance(apps, list):
        raise ValueError("Xcode returned an unexpected installed-app list.")
    for app in apps:
        if not isinstance(app, dict) or app.get("bundleIdentifier") != IOS_BUNDLE_IDENTIFIER:
            continue
        version = app.get("version")
        build = app.get("bundleVersion")
        if not isinstance(version, str) or not isinstance(build, str):
            raise ValueError("Xcode returned incomplete installed-app version information.")
        return version, build
    return None


def is_current_app(installed: AppVersion | None, project: AppVersion) -> bool:
    return installed == project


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
        description="Build the iOS app from this checkout and install it if possible."
    )
    parser.add_argument("--device", help="iPhone UDID to install to; prompts if multiple are available.")
    parser.add_argument(
        "--no-launch",
        action="store_true",
        help="Install the app without launching it afterward.",
    )
    parser.add_argument(
        "--skip-if-current",
        action="store_true",
        help="Skip building and installation if the same app version and build are already installed.",
    )
    args = parser.parse_args()

    if platform.system() != "Darwin":
        print("ERROR: iOS builds and installs require macOS with Xcode.")
        return 2

    failures: list[str] = []
    try:
        devices = list_iphone_devices()
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError, ValueError) as error:
        print(f"ERROR: Could not query iPhones: {command_error_detail(error)}")
        devices = []
        failures.append("iPhone detection")

    try:
        device = select_device(devices, args.device, lambda item: item.udid, lambda item: item.description)
    except ValueError as error:
        print(f"ERROR: {error}")
        device = None
        failures.append("iPhone selection")

    if device and args.skip_if_current:
        try:
            current_version = project_app_version()
            installed_version = installed_app_version(device.identifier)
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError, ValueError) as error:
            print(f"ERROR: Could not compare app versions before building: {command_error_detail(error)}")
            return 1
        if is_current_app(installed_version, current_version):
            print(
                f"Dog Tracking {current_version[0]} (build {current_version[1]}) "
                f"is already installed on {device.description}; skipping build and installation."
            )
            if args.no_launch:
                print("Skipping app launch as requested.")
            elif run_step(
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
            ):
                print(f"Launched iOS app on {device.description}.")
            return 1 if failures else 0

    if device:
        destination = "generic/platform=iOS"
        product_directory = "Debug-iphoneos"
        print("Building the iOS app independently of the selected iPhone.")
    else:
        destination = "generic/platform=iOS Simulator"
        product_directory = "Debug-iphonesimulator"
        print("No iPhone selected; building the unsigned Simulator app and skipping installation.")

    command = [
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
        str(DERIVED_DATA),
    ]
    if not device:
        command.append("CODE_SIGNING_ALLOWED=NO")
    command.append("build")

    built = run_step("Build iOS app", command, ROOT, failures)
    app = DERIVED_DATA / "Build" / "Products" / product_directory / "DogTracking.app"
    if built and device:
        if not app.is_dir():
            print(f"ERROR: Expected iOS app bundle was not produced: {app}")
            failures.append("iOS app output")
        elif run_step(
            f"Install iOS app on {device.description}",
            [
                "xcrun",
                "devicectl",
                "device",
                "install",
                "app",
                "--device",
                device.identifier,
                str(app),
            ],
            ROOT,
            failures,
        ):
            print(f"Installed iOS app on {device.description}.")
            if args.no_launch:
                print("Skipping app launch as requested.")
            elif run_step(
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
            ):
                print(f"Launched iOS app on {device.description}.")

    if failures:
        print("\nFinished with errors: " + ", ".join(failures))
        return 1
    print("\niOS build/install/launch run completed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
