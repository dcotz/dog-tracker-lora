"""Single event-loop owner of the latest report for each registered node."""
import json
import math
import sqlite3

from .tracks import Tracks
from radio.readings import coordinates, packet_reading


def number(value):
    return value if type(value) in (float, int) and math.isfinite(value) else None


def timestamp(raw, now):
    # Unset device clocks are common. Never stamp those as fresh GPS fixes.
    if not raw:
        return None
    if number(raw) is None or raw > now + 30:
        raise ValueError("Invalid clock")
    return raw if raw >= 1577836800 else None


def newer(old, report):
    if not old:
        return True
    if report["id"] and report["id"] == old["id"]:
        return False
    # Compare like clocks when possible. A queued packet without a fix time
    # needs a radio timestamp to displace a dated fix.
    if report["source"] and old["source"]:
        return report["source"] > old["source"]
    if "fix" in report:
        # Position ordering uses fix, then report time, then radio RX. A
        # delayed packet cannot win just because it reached the server later.
        previous = old["source"] or old["rx"]
        candidate = report["source"] or report["rx"]
        if previous is None:
            return True
        if not candidate or candidate <= previous:
            return False
        return bool(report["source"] or not old["rx"] or candidate > old["rx"])
    if not report["source"] and old["source"] and (report["rx"] or 0) <= old["source"]:
        return False
    if report["rx"] and old["rx"]:
        return report["rx"] > old["rx"]
    if not (report["source"] or report["rx"] or old["source"] or old["rx"]):
        return report["imported"] > old["imported"]
    return (report["source"] or report["rx"] or 0) > (old["source"] or old["rx"] or 0)


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.tracks = Tracks(self.db)
        self.db.execute("CREATE TABLE IF NOT EXISTS profiles (node TEXT PRIMARY KEY, data TEXT NOT NULL)")
        self.observed = {}
        self.db.execute("CREATE TABLE IF NOT EXISTS pins (node TEXT PRIMARY KEY, mode TEXT, lat REAL, lon REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS map_labels (node TEXT PRIMARY KEY, label TEXT)")
        # Upgrade existing label rows in place without losing their names.
        if "color" not in {row[1] for row in self.db.execute("PRAGMA table_info(map_labels)")}:
            self.db.execute("ALTER TABLE map_labels ADD COLUMN color TEXT")
        self.profiles = {node: json.loads(data) for node, data in
                         self.db.execute("SELECT node, data FROM profiles")}

    def save(self, profile, route=None):
        with self.db:
            if route:
                self.tracks.write(profile["node"], route)
            self.db.execute("INSERT OR REPLACE INTO profiles VALUES (?, ?)",
                            (profile["node"], json.dumps(profile, allow_nan=False)))
        self.profiles[profile["node"]] = profile
        if route:
            self.tracks.routes[profile["node"]] = route

    def delete(self, node):
        with self.db:
            self.db.execute("DELETE FROM profiles WHERE node=?", (node,))
            self.db.execute("DELETE FROM routes WHERE node=?", (node,))
        self.tracks.routes.pop(node, None)
        self.profiles.pop(node, None)

    def appearance(self, node):
        row = self.db.execute("SELECT label, color FROM map_labels WHERE node=?", (node,)).fetchone()
        label, color = row or ("", None)
        return dict(mapLabel=label, mapColor=color or "#1976d2")

    def set_map_label(self, node, label, color):
        with self.db:
            self.db.execute("""
                INSERT INTO map_labels(node, label, color) VALUES (?, ?, ?)
                ON CONFLICT(node) DO UPDATE SET label=excluded.label,
                    color=COALESCE(excluded.color, map_labels.color)
            """, (node, label, color))

    def pin(self, node):
        row = self.db.execute("SELECT mode, lat, lon FROM pins WHERE node=?", (node,)).fetchone()
        mode, lat, lon = row or ("auto", None, None)
        return dict(mode=mode, lat=lat, lon=lon)

    def set_pin(self, node, mode, lat, lon):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO pins VALUES (?,?,?,?)", (node, mode, lat, lon))

    def ingest(self, packet, now, cached=False, receiver=None):
        """Return True only after committing a valid replacement to disk."""
        fields = packet_reading(packet)
        if not fields:
            return False
        node, metrics, pos, telemetry = fields
        profile = self.profiles.get(node) or self.observed.get(node, {"node": node})
        report = dict(rx=timestamp(packet.get("rxTime"), now), imported=now,
                      id=packet.get("id"), rssi=number(packet.get("rxRssi")),
                      snr=number(packet.get("rxSnr")))
        if telemetry:
            key = "battery"
            level = metrics.get("batteryLevel") if isinstance(metrics, dict) else None
            if type(level) is not int or level < 0:
                return False
            report.update(level=level if level <= 100 else None, powered=level > 100,
                          source=timestamp(packet["decoded"]["telemetry"].get("time"), now))
        else:
            key = "position"
            if not isinstance(pos, dict) or pos.get("fixQuality") == 0 or pos.get("fixType") in (0, 1):
                return False
            if any(isinstance(pos.get(k), bool) for k in ("latitude", "longitude", "latitudeI", "longitudeI")):
                return False
            point = coordinates(pos)
            if not point:
                return False
            # Time is the position report clock. Only timestamp identifies a GPS fix.
            fix = timestamp(pos.get("timestamp"), now)
            report.update(lat=point[0], lon=point[1], fix=fix,
                          source=fix or timestamp(pos.get("time"), now),
                          alt=None if pos.get("fixType") == 2 else number(pos.get("altitude")))
        old = profile.get(key)
        if cached and old:
            # Cache reads carry no new packet receipt or telemetry clock.
            if key == "battery" and (old["level"], old["powered"]) == (report["level"], report["powered"]):
                return False
            if key == "position" and not report["source"] and all(
                    report[k] == old[k] for k in ("lat", "lon", "alt")):
                return False
        if not (cached and key == "battery") and not newer(old, report):
            return False
        updated = {**profile, key: report}
        route = None
        if key == "position" and not cached and (node in self.profiles or node == receiver):
            # A fixed receiver pin is a display reference, not a series of fixes.
            if node != receiver or self.pin(node)["mode"] != "manual":
                route = self.tracks.append(node, report)
        if node in self.profiles:
            self.save(updated, route)
        else:
            if route:
                with self.db:
                    self.tracks.write(node, route)
                self.tracks.routes[node] = route
            self.observed[node] = updated
        return True
