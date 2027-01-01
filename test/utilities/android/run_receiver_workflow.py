#!/usr/bin/env python3
"""Android adapter and compatibility entry point for the shared scenario."""
import sys
import time
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    __package__ = "test.utilities.android"

from ..shared import receiver as shared
from ..shared.receiver import load_parameters, log, receiver_matches
from .receiver import HikingActive, Tablet, utility


def resolve_parameters(parameters, device_override, receiver_override):
    return shared.resolve("android", parameters, device_override, receiver_override)


def close(tablet):
    if tablet.running():
        tablet.safe()
        utility("close.py", tablet.serial)
        if tablet.running():
            raise RuntimeError("App still running after close.")


class AndroidDevice:
    def __init__(self, tablet):
        self.tablet = tablet
        self.on_map = False

    def build_install(self, *, no_launch, skip_if_current):
        flags = []
        if no_launch:
            flags.append("--no-launch")
        if skip_if_current:
            flags.append("--skip-if-current")
        utility("build_install.py", self.tablet.serial, *flags)
        if self.tablet.running():
            self.tablet.safe()

    def launch(self):
        utility("launch.py", self.tablet.serial)

    def connected(self, timeout):
        self.tablet.open()
        return self.tablet.wait(timeout)["connected"]

    def connect(self, selector, timeout):
        # Tablet.connect binds the selection to its scan and checks the full live address.
        self.tablet.connect(selector, timeout)

    def disconnect(self, timeout):
        if self.on_map:
            self.on_map = False
            self.tablet.foreground()
        self.tablet.disconnect(timeout)

    def navigate(self, tab):
        self.tablet.open(tab)
        self.on_map = tab == "map"

    def close(self):
        close(self.tablet)


def cleanup(tablet):
    shared.cleanup(AndroidDevice(tablet), log)


def workflow(tablet, receiver, timeout):
    shared.workflow(AndroidDevice(tablet), receiver, timeout, report=log, sleep=time.sleep)


def main():
    return shared.main("android")


if __name__ == "__main__":
    raise SystemExit(main())
