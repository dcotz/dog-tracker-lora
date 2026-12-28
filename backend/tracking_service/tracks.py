"""Opt-in routes. All changes run on the same event loop as latest readings."""
import json
import time


class Tracks:
    def __init__(self, db):
        self.db = db
        db.execute("CREATE TABLE IF NOT EXISTS routes (node TEXT PRIMARY KEY, data TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS route_options (id INTEGER PRIMARY KEY, capacity INTEGER, fade INTEGER)")
        limit, fade = db.execute("SELECT capacity, fade FROM route_options WHERE id=1").fetchone() or (100, 1)
        self.options = dict(limit=limit, fade=bool(fade))
        self.routes = {node: json.loads(data) for node, data in db.execute("SELECT node, data FROM routes")}

    def write(self, node, route):
        """Write inside the caller's transaction, including position updates."""
        self.db.execute("INSERT OR REPLACE INTO routes VALUES (?, ?)", (node, json.dumps(route)))

    def configure(self, limit, fade):
        # Apply the cap immediately, including to stopped routes.
        trimmed = {node: dict(route, points=route["points"][-limit:])
                   for node, route in self.routes.items() if len(route["points"]) > limit}
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO route_options VALUES (1, ?, ?)", (limit, fade))
            for node, route in trimmed.items():
                self.write(node, route)
        self.options = dict(limit=limit, fade=fade)
        self.routes.update(trimmed)

    def control(self, node, action):
        route = self.routes.get(node, dict(active=False, points=[]))
        if action == "clear":
            route = dict(route, points=[], since=time.time())
        elif route["active"] == (action == "start"):
            return
        else:
            route = dict(route, active=action == "start", since=time.time())
        with self.db:
            self.write(node, route)
        self.routes[node] = route

    def append(self, node, report):
        """Return a replacement route without mutating earlier WebSocket snapshots."""
        route = self.routes.get(node)
        if not route or not route["active"] or report["imported"] < route["since"]:
            return None
        points = route["points"]
        # A resumed recording starts a separate line across an intentional pause.
        start = not points or points[-1][2] < route["since"]
        point = [report["lat"], report["lon"], report["imported"], start]
        return dict(route, points=(points + [point])[-self.options["limit"]:])
