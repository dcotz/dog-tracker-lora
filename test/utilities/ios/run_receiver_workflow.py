#!/usr/bin/env python3
"""iPhone adapter and compatibility entry point for the shared scenario."""
import platform
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    __package__ = "test.utilities.ios"

from ..shared import receiver as shared
from ..shared.receiver import load_parameters, receiver_matches
from .build_install import IOS_BUNDLE_IDENTIFIER, list_iphone_devices, select_device
from .check_receiver_connection import request_connection_status
from .close import app_process_id

UTILITIES = Path(__file__).resolve().parent


def resolve_parameters(parameters, device_override, receiver_override):
    return shared.resolve("ios", parameters, device_override, receiver_override)


def run(command, label, timeout):
    # Existing native commands can echo private device identifiers and URLs.
    result = subprocess.run(command, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{label} failed with exit code {result.returncode}.")


class IOSDevice:
    def __init__(self, udid):
        if platform.system() != "Darwin":
            raise RuntimeError("The iOS workflow requires macOS with Xcode.")
        device = select_device(list_iphone_devices(), udid, lambda d: d.udid, lambda d: d.description)
        if not device:
            raise RuntimeError("Requested iPhone unavailable.")
        self.udid = device.udid
        self.identifier = device.identifier

    def utility(self, script, *flags):
        run([sys.executable, str(UTILITIES / script), "--device", self.udid, *flags],
            script, 1100 if script == "build_install.py" else 60)

    def build_install(self, *, no_launch, skip_if_current):
        flags = []
        if no_launch:
            flags.append("--no-launch")
        if skip_if_current:
            flags.append("--skip-if-current")
        self.utility("build_install.py", *flags)

    def launch(self):
        self.utility("launch.py")

    def navigate(self, tab):
        self.utility("navigate.py", "--tab", tab)

    def request(self, url):
        run(["xcrun", "devicectl", "device", "process", "launch", "--device",
             self.identifier, "--payload-url", url, IOS_BUNDLE_IDENTIFIER], "Receiver request", 30)

    def status(self):
        try:
            response = request_connection_status(self.identifier)
        except TimeoutError:
            # The native timeout may contain the device ID or local file paths.
            raise TimeoutError("iPhone status request timed out.") from None
        if not isinstance(response, dict) or type(response.get("connected")) is not bool:
            raise RuntimeError("Malformed iPhone connection status.")
        if response["connected"] and not any(isinstance(response.get(key), str) and response[key].strip()
                                             for key in ("receiverID", "receiverName")):
            raise RuntimeError("Connected iPhone omitted receiver identity.")
        return response

    def connected(self, timeout):
        deadline = time.monotonic() + timeout
        data = self.status()
        if time.monotonic() > deadline:
            raise TimeoutError("Initial iPhone status timed out.")
        return data["connected"]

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
        self.request("dogtracking://connect?receiver=" + quote(selector, safe=""))
        self.wait(True, timeout, selector)

    def disconnect(self, timeout):
        self.request("dogtracking://disconnect")
        self.wait(False, timeout)

    def close(self):
        self.utility("close.py")
        for _ in range(5):
            if app_process_id(self.identifier) is None:
                return
            time.sleep(1)
        raise RuntimeError("iOS app still running after close.")


def main():
    return shared.main("ios")


if __name__ == "__main__":
    raise SystemExit(main())
