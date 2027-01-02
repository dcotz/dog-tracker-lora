#!/usr/bin/env python3
"""Xcode, devicectl and app URL operations for an iPhone."""

from __future__ import annotations

import json
import platform
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import quote

from ..shared.mobile_device import TABS, UnsafeSession, device_cli, receiver_matches, select_device
from ..shared.receiver import log

ROOT = Path(__file__).resolve().parents[3]
IOS_DIR = ROOT / "apps" / "ios"
IOS_PROJECT = IOS_DIR / "DogTracking.xcodeproj"
IOS_SCHEME = "DogTracking"
IOS_BUNDLE_IDENTIFIER = "com.dcotz.DogTracking"
DERIVED_DATA = Path.home() / "Library" / "Developer" / "Xcode" / "DerivedData" / "DogTrackingBuildInstall"


class IPhoneTarget(NamedTuple):
    identifier: str
    udid: str
    description: str


AppVersion = tuple[str, str]


def list_iphone_devices() -> list[IPhoneTarget]:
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

    iphones: list[IPhoneTarget] = []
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
        iphones.append(IPhoneTarget(identifier, udid, description))
    return iphones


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


def run(command, label, timeout):
    # Existing native commands can echo private device identifiers and URLs.
    result = subprocess.run(command, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{label} failed with exit code {result.returncode}.")


class IOSDevice:
    """One selected iPhone, with no second Python interpreter or BLE session."""

    def __init__(self, udid=None, *, build_only=False):
        if platform.system() != "Darwin":
            raise RuntimeError("The iOS workflow requires macOS with Xcode.")
        device = select_device(list_iphone_devices(), udid, lambda d: d.udid, lambda d: f"{d.description} ({d.udid})")
        if not device and not build_only:
            raise RuntimeError("Requested iPhone unavailable.")
        self.identifier = device.identifier if device else None

    def build_install(self, *, no_launch=False, skip_if_current=False):
        project = project_app_version() if self.identifier and skip_if_current else None
        if project:
            log(f"iOS project version {project[0]} (build {project[1]}).")
        if project and is_current_app(installed_app_version(self.identifier), project):
            print("iOS build is current. Skipping build and installation.")
        else:
            log("Building the iOS debug app with Xcode.")
            destination = "generic/platform=iOS" if self.identifier else "generic/platform=iOS Simulator"
            command = ["xcodebuild", "-project", str(IOS_PROJECT), "-scheme", IOS_SCHEME,
                       "-configuration", "Debug", "-destination", destination,
                       "-derivedDataPath", str(DERIVED_DATA)]
            if not self.identifier:
                command.append("CODE_SIGNING_ALLOWED=NO")
            run([*command, "build"], "iOS build", 1000)
            if not self.identifier:
                print("Built unsigned Simulator app only.")
                return
            app = DERIVED_DATA / "Build/Products/Debug-iphoneos/DogTracking.app"
            if not app.is_dir():
                raise RuntimeError("Expected iOS app bundle was not produced.")
            log("Installing the debug app on the configured iPhone.")
            run(["xcrun", "devicectl", "device", "install", "app", "--device",
                 self.identifier, str(app)], "iOS install", 120)
            if project and not is_current_app(installed_app_version(self.identifier), project):
                raise RuntimeError(f"iOS installation did not match expected version and build {project}.")
            if project:
                log("Verified the installed iOS version and build.")
        if not no_launch:
            self.launch()

    def launch(self, url=None):
        command = ["xcrun", "devicectl", "device", "process", "launch", "--device", self.identifier]
        if url:
            command.extend(["--payload-url", url])
        run([*command, IOS_BUNDLE_IDENTIFIER], "iOS launch or URL request", 60)

    def navigate(self, tab):
        if tab not in TABS:
            raise ValueError("Invalid tab")
        log(f"Navigating to {tab.capitalize()}.")
        self.launch(f"dogtracking://tab/{tab}")

    def node_request(self, action):
        response = self.response(action, "receiver-nodes.json", 20)
        if response.get("unsafe"):
            raise UnsafeSession("Hiking Mode active.")
        return response

    def chat_request(self, action):
        return self.node_request(f"chat/{action}")

    def profile_request(self, action, profile=None):
        command = f"profiles/{action}"
        if profile:
            command += "/" + profile
        return self.node_request(command)

    def map_nodes(self):
        return self.node_request("nodes")

    def set_node_visible(self, node, shown):
        action = "show" if shown else "hide"
        if self.node_request(f"{action}/{node}").get("shown") is not shown:
            raise RuntimeError(f"Status did not confirm visibility for {node}.")

    def running(self):
        return app_process_id(self.identifier) is not None

    def close(self):
        pid = app_process_id(self.identifier)
        if pid is None:
            return
        run(["xcrun", "devicectl", "device", "process", "terminate", "--device",
             self.identifier, "--pid", str(pid)], "Close iPhone app", 60)
        for _ in range(5):
            if not self.running():
                return
            time.sleep(1)
        raise RuntimeError("iOS app still running after close.")

    def response(self, action, filename, timeout):
        """Read only the private app response matching this URL request."""
        # Each operation overwrites a file in the app container. An earlier
        # response may still be readable while the new URL is being processed.
        request_id = str(uuid.uuid4())
        self.launch(f"dogtracking://{action}?request={request_id}")
        deadline = time.monotonic() + timeout
        with tempfile.TemporaryDirectory(prefix="dog-tracker-response-") as directory:
            output = Path(directory) / filename
            while time.monotonic() < deadline:
                result = subprocess.run([
                    "xcrun", "devicectl", "device", "copy", "from",
                    "--device", self.identifier, "--source", "Library/Application Support/" + filename,
                    "--destination", str(output), "--domain-type", "appDataContainer",
                    "--domain-identifier", IOS_BUNDLE_IDENTIFIER, "--timeout", "5",
                ], capture_output=True, timeout=12)
                if result.returncode == 0 and output.is_file():
                    try:
                        data = json.loads(output.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        data = None
                    if isinstance(data, dict) and data.get("requestID") == request_id:
                        return data
                time.sleep(1)
        raise TimeoutError("iPhone response timed out.")

    def print_status(self):
        data = self.status()
        if data["connected"]:
            print("Connected to", data.get("receiverName") or "receiver",
                  "(" + str(data.get("receiverID") or "unknown") + ")")
        else:
            print("Disconnected.")

    def status(self):
        try:
            response = self.response("connection-status", "receiver-connection-status.json", 20)
        except TimeoutError:
            # The native timeout may contain the device ID or local file paths.
            raise TimeoutError("iPhone status request timed out.") from None
        if not isinstance(response, dict) or type(response.get("connected")) is not bool:
            raise RuntimeError("Malformed iPhone connection status.")
        if not isinstance(response.get("status"), str) or not response["status"].strip():
            raise RuntimeError("iPhone connection status omitted its state.")
        if response["connected"] and not any(isinstance(response.get(key), str) and response[key].strip()
                                             for key in ("receiverID", "receiverName")):
            raise RuntimeError("Connected iPhone omitted receiver identity.")
        return response

    def connected(self, timeout):
        deadline = time.monotonic() + timeout
        # During launch the app can briefly report disconnected before it
        # starts reconnecting. Allow that transition to settle before scanning.
        disconnected_since = None
        while True:
            data = self.status()
            if data["connected"]:
                return True

            state = data["status"].strip().casefold()
            now = time.monotonic()
            if state.startswith("disconnected"):
                if state != "disconnected":
                    return False
                if disconnected_since is None:
                    disconnected_since = now
                elif now - disconnected_since >= 1:
                    return False
            else:
                disconnected_since = None

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise UnsafeSession("iPhone connection state did not settle; leaving the app open.")
            time.sleep(min(1, remaining))

    def wait(self, expected, timeout, selector=None):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            response = self.status()
            if response["connected"] == expected and time.monotonic() <= deadline:
                if expected and not receiver_matches(response, selector):
                    raise RuntimeError("Connected to a different receiver.")
                return
            time.sleep(min(2, max(0, deadline - time.monotonic())))
        raise TimeoutError("Receiver transition not confirmed before timeout.")

    def connect(self, selector, timeout):
        log("Scanning for nearby Bluetooth receivers on the iPhone.")
        data = self.response("scan", "receiver-scan-results.json", min(timeout, 30))
        devices = data.get("devices")
        if data.get("error") or not isinstance(devices, list) or not devices:
            raise RuntimeError("iPhone scan failed or no receivers found.")
        if not all(isinstance(item, dict) and isinstance(item.get("name"), str)
                   and isinstance(item.get("id"), str) and item["id"] for item in devices):
            raise RuntimeError("Malformed iPhone scan results.")

        if selector is None:
            choice = choose_receiver(devices)
            if not choice:
                print("Cancelled.")
                return
        else:
            matches = [
                item for item in devices
                if selector.casefold() in (item["id"].casefold(), item["name"].casefold())
            ]
            if not matches:
                raise RuntimeError(
                    "Configured iOS receiver was not discovered. Use its exact advertised name or peripheral UUID."
                )
            if len(matches) > 1:
                raise RuntimeError("Multiple iOS receivers matched. Use a full peripheral UUID.")
            choice = matches[0]

        log(f"Selected one receiver from {len(devices)} scan results. Waiting for Bluetooth.")
        identifier = choice["id"]
        self.launch("dogtracking://connect?receiver=" + quote(identifier, safe=""))
        self.wait(True, timeout, identifier)

    def disconnect(self, timeout):
        self.launch("dogtracking://disconnect")
        self.wait(False, timeout)


def cli():
    return device_cli(IOSDevice)


if __name__ == "__main__":
    raise SystemExit(cli())
