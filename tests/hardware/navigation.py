"""Opt-in H02–H04 tab selection. Never tap a profile, dialog or radio control."""
from contextvars import ContextVar
import re
import time
import xml.etree.ElementTree as ET

import preflight as h

automatic = ContextVar("automatic", default=False)
TABS = ("Map", "Compass", "Tracking", "Status", "Messages")


def button(raw, target):
    xml, end, tail = raw.partition("</hierarchy>")
    h.require(target in ("Tracking", "Status", "Messages") and end and "<" not in tail
              and "<!" not in xml and len(raw) <= 2_000_000, "invalid navigation request")
    root = ET.fromstring(xml + end)
    h.require(root.tag == "hierarchy" and len(root) == 1
              and all(n.get("package") == h.ANDROID for n in root.iter("node")),
              "Dog Tracking must be foreground without overlays")
    # Match the entire five-button bar, including order, rather than a label in a profile.
    bar = h.unique(list(parent) for parent in root.iter() if len(parent) == len(TABS)
                   and all(n.get("class") == "android.widget.Button"
                           and n.get("text", "").split("\n")[-1] == name
                           for n, name in zip(parent, TABS)))
    node = bar[TABS.index(target)]
    bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
    h.require(bounds and node.get("enabled") == node.get("clickable") == "true",
              "unavailable navigation button")
    x, y, right, bottom = map(int, bounds.groups())
    h.require(x < right and y < bottom, "empty navigation button")
    return ((x + right) // 2, (y + bottom) // 2)


def select(config, target):
    serial = config["tablet_serial"]
    def read():
        h.foreground(serial)
        return button(h.screen(serial), target)
    point = read()
    h.require(point == read(), "unstable navigation button")
    h.foreground(serial)
    h.run("adb", "-s", serial, "shell", "input", "tap", *map(str, point))
    time.sleep(0.35)
    h.foreground(serial)
