"""Fresh copies of synthetic Meshtastic inputs. No SDK or radio needed."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
EPOCH = 1_700_000_000
PACKET_FILES = ("positions", "telemetry", "messages")


def scenarios(kind):
    """Load an ordered array of cases. Reset application state between cases."""
    return json.loads((HERE / f"{kind}.json").read_text(encoding="utf-8"))


def packets():
    """Yield every named radio packet in file order, excluding local lifecycle events."""
    for kind in PACKET_FILES:
        for case in scenarios(kind):
            yield from case["steps"]


def fingerprint(packet, frame):
    """Detect edits to either side of a generated pair in the offline suite."""
    source = json.dumps(packet, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(source + b"\0" + frame).hexdigest()
