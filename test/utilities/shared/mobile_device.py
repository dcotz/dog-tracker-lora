"""Contract and manual command dispatch shared by the two mobile devices."""
from __future__ import annotations

import argparse
import subprocess
import sys
from typing import Callable, Protocol, Sequence, TypeVar

TABS = ("map", "compass", "tracking", "status", "messages")


class UnsafeSession(RuntimeError):
    """Do not disconnect or close a session that may be in active use."""


class MobileDevice(Protocol):
    """Timeouts are seconds. Never silently accept a missing acknowledgement."""

    def build_install(self, *, no_launch: bool, skip_if_current: bool) -> None: ...
    def launch(self) -> None: ...
    def running(self) -> bool: ...
    def status(self) -> dict: ...
    def print_status(self) -> None: ...
    def connected(self, timeout: int) -> bool:
        """Return a validated current state, never a saved identity."""
        ...
    def connect(self, selector: str | None, timeout: int) -> None:
        """Wait for a live receiver matching the selected name or native ID."""
        ...
    def disconnect(self, timeout: int) -> None:
        """Verify disconnected, including when already disconnected."""
        ...
    def navigate(self, tab: str) -> None: ...
    def close(self) -> None:
        """Verify process exit."""
        ...


def receiver_matches(response, selector):
    return bool(selector) and any(
        isinstance(response.get(key), str) and response[key].casefold() == selector.casefold()
        for key in ("receiverID", "receiverName")
    )


T = TypeVar("T")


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
        raise ValueError("Requested device is not ready or connected.")

    if not devices:
        return None
    if len(devices) == 1:
        return devices[0]
    if not sys.stdin.isatty():
        raise ValueError("Multiple devices are connected; specify --device.")

    print("\nSelect a device:")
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


def device_cli(action, factory):
    """The legacy commands only choose an operation. Native work lives in device.py."""
    parser = argparse.ArgumentParser(description=f"Dog Tracking: {action}")
    parser.add_argument("--device", help="Device identifier (optional for a single device)")
    if action == "build_install":
        parser.add_argument("--no-launch", action="store_true")
        parser.add_argument("--skip-if-current", action="store_true")
    if action == "navigate":
        parser.add_argument("--tab", required=True, choices=TABS, type=str.lower)
    if action == "connect":
        parser.add_argument("--receiver", help="Exact name or full platform identifier")
    if action in ("connect", "disconnect", "check"):
        parser.add_argument("--connection-timeout", type=int, default=60)
    args = parser.parse_args()
    if getattr(args, "connection_timeout", 60) < 1:
        parser.error("--connection-timeout must be positive")
    try:
        device = factory(args.device, build_only=action == "build_install" and not args.device)
        if action == "build_install":
            device.build_install(no_launch=args.no_launch, skip_if_current=args.skip_if_current)
        elif action == "launch":
            device.launch()
        elif action == "close":
            device.close()
        elif action == "navigate":
            device.navigate(args.tab)
        elif action == "check":
            if device.running():
                device.print_status()
            else:
                print("Dog Tracking is not running. No receiver connected.")
        elif action in ("connect", "disconnect"):
            device.navigate("tracking")
            if action == "connect":
                device.connect(args.receiver, args.connection_timeout)
            else:
                device.disconnect(args.connection_timeout)
        else:
            parser.error("Unknown operation")
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, EOFError) as error:
        detail = str(error) if isinstance(error, (RuntimeError, TimeoutError, ValueError)) else type(error).__name__
        print(f"ERROR: {detail}")
        return 1
