"""Latest per-node readings. No SDK, UI or recording dependencies."""

import re
from dataclasses import dataclass, replace
from datetime import datetime, timezone


@dataclass(frozen=True)
class Readings:
    """Independent battery and position samples. Missing receipt times mean cached data."""

    level: int | None = None
    battery_at: datetime | None = None
    point: tuple[float, float] | None = None
    position_at: datetime | None = None
    fix_at: datetime | None = None
    no_fix: bool = False
    altitude_m: int | None = None


def coordinate(position, axis):
    """Read decimal degrees or Meshtastic's scaled integer representation."""
    if position.get(axis) is not None:
        return position[axis]
    scaled = position.get(axis + "I")
    return scaled / 10_000_000 if scaled is not None else None


def coordinates(position):
    """Return a valid coordinate pair, allowing zero on either axis alone."""
    try:
        lat = float(coordinate(position, "latitude"))
        lon = float(coordinate(position, "longitude"))
    except (TypeError, ValueError, OverflowError):
        return None
    if (lat, lon) == (0, 0) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def update(previous, metrics, position, received=None):
    """Merge only reported values. A no-fix packet cannot refresh an older point."""
    if isinstance(metrics, dict):
        level = metrics.get("batteryLevel")
        if type(level) is int and level >= 0:
            previous = replace(previous, level=level, battery_at=received)
    if isinstance(position, dict):
        point = coordinates(position)
        if not point or position.get("fixType") == 1:
            return replace(previous, no_fix=True)
        # Position.timestamp is GPS time. Position.time and node.lastHeard
        # can describe unrelated clock or radio activity.
        stamp = position.get("timestamp")
        fix = None
        if type(stamp) is int and 0 < stamp <= 0xffffffff:
            try:
                fix = datetime.fromtimestamp(stamp, timezone.utc)
            except (ValueError, OverflowError, OSError):
                pass
        # Only report MSL altitude from this fix. A 2D report has no usable height.
        altitude = position.get("altitude")
        if type(altitude) is not int or position.get("fixType") == 2:
            altitude = None
        previous = replace(previous, point=point, position_at=received, fix_at=fix,
                           altitude_m=altitude, no_fix=False)
    return previous


def packet_sender(packet):
    """Return a canonical sender ID even when the payload is encrypted."""
    number = packet.get("from")
    if type(number) is int and 0 < number < 0xffffffff:
        node = f"!{number:08x}"
    else:
        node = packet.get("fromId")
        if not isinstance(node, str) or not re.fullmatch(r"![0-9a-fA-F]{8}", node):
            return None
        node = node.lower()
    return node


def packet_reading(packet):
    """Return sender, device metrics, position and a telemetry flag for recognised packets."""
    decoded = packet.get("decoded")
    if packet.get("encrypted") or not isinstance(decoded, dict):
        return None
    node = packet_sender(packet)
    if not node:
        return None
    port = decoded.get("portnum", packet.get("portnum"))
    if port in ("POSITION_APP", 3):
        return node, None, decoded.get("position"), False
    telemetry = decoded.get("telemetry")
    if port in ("TELEMETRY_APP", 67):
        # The port identifies telemetry even for sensor reports without device metrics.
        metrics = telemetry.get("deviceMetrics") if isinstance(telemetry, dict) else None
        return node, metrics, None, True
    return None
