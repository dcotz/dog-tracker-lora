"""Capabilities for a single explicitly armed local run. No direct radio access."""
from contextvars import ContextVar
from contextlib import contextmanager
import re
import time

import preflight as h
import private_paths

enabled = ContextVar("active", default=False)
action = ContextVar("action", default=None)
saved = ContextVar("saved", default=False)
grant = ContextVar("grant", default=None)


@contextmanager
def command(kind, value):
    token = action.set((kind, value))
    try:
        yield
    finally:
        action.reset(token)


@contextmanager
def session(args, config):
    """Serialise active runs and bind one explicitly supplied grant to the verified local listener."""
    if not getattr(args, "automatic", False):
        yield
        return
    import os
    import fcntl
    import signal
    fd = os.open(private_paths.work() / "active.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        def cancel(*_):
            raise KeyboardInterrupt
        previous = signal.signal(signal.SIGTERM, cancel)
        token = enabled.set(True)
        try:
            if "H05" not in args.cases:
                yield
                return
            import messages
            spec = messages.plan(args.plan)
            generation, _ = messages.dashboard(h.read_state(config), config, spec, "")
            url = f'http://{config["host"]}:{config["port"]}'
            with Dashboard(config, url) as client:
                key = grant.set((client, url, spec, generation))
                try:
                    yield
                finally:
                    grant.reset(key)
        finally:
            enabled.reset(token)
            signal.signal(signal.SIGTERM, previous)


def supplied_password():
    """Only an explicit local pipe. Never prompt, read a file, or accept a CLI secret."""
    import os
    import select
    import stat
    import sys
    fd = sys.stdin.fileno()
    h.require(stat.S_ISFIFO(os.fstat(fd).st_mode), "pipe the dashboard password")
    limit = time.monotonic() + 10
    raw = bytearray()
    while len(raw) <= 1024:
        h.require(select.select([fd], [], [], max(0, limit-time.monotonic()))[0], "credential timeout")
        part = os.read(fd, 1026)
        if not part:
            break
        raw.extend(part)
    value = raw.decode().removesuffix("\n")
    h.require(0 < len(value) <= 256 and "\n" not in value and "\r" not in value, "invalid input")
    return value


class Dashboard:
    """Direct HTTP only. No proxies, redirects, persisted cookies or retries."""
    def __init__(self, config, url):
        self.host, self.port, self.url = config["host"], config["port"], url
        self.cookie = None

    def request(self, method, path, data=None):
        import http.client
        import json
        import bench_server
        conn = http.client.HTTPConnection(self.host, self.port, timeout=20)
        try:
            conn.connect()
            h.require(conn.sock.getpeername() == (self.host, self.port)
                      and conn.sock.getsockname()[0] == self.host, "local host only")
            h.require(bench_server.listener(self.port) == self.pid, "listener changed")
            headers = {"Origin": self.url, "Content-Type": "application/json"}
            if self.cookie:
                headers["Cookie"] = self.cookie
            conn.request(method, path, None if data is None else json.dumps(data), headers)
            reply = conn.getresponse()
            h.require(reply.status == 200, "dashboard denied request")
            if method == "POST" and path == "/api/access":
                value = reply.getheader("Set-Cookie", "").split(";")[0]
                h.require(re.fullmatch(r"receiver_access=[A-Za-z0-9_-]{32,64}", value), "missing grant")
                self.cookie = value
            return json.loads(reply.read(8192))
        finally:
            conn.close()

    def __enter__(self):
        import bench_server
        self.pid = bench_server.listener(self.port)
        bench_server.verify(self.port)
        h.require(self.request("GET", "/api/access").get("setup") is False, "setup required")
        self.request("POST", "/api/access", {"current": supplied_password()})
        return self

    def __exit__(self, *_):
        try:
            self.request("DELETE", "/api/access")
        except Exception:
            # H08 may already have replaced the process. Never send the cookie to its replacement.
            pass
        self.cookie = None


def broadcast(spec, generation, token):
    """Single API call. Never retry even if response processing fails."""
    client, url, approved, original = grant.get()
    h.require(generation == original, "dashboard session changed since approval")
    h.require(spec == approved and time.time() + 60 < spec["expires"]
              and re.fullmatch(r"TEST H05 [A-F0-9]{24}", token)
              and isinstance(generation, str) and generation, "invalid challenge")
    result = client.request("POST", "/api/messages",
                            {"slot": spec["slots"]["dashboard"], "generation": generation, "text": token})
    h.require(result.get("submitted") is True,
              "unconfirmed submission; never resend")


def android_button(config, match, guard):
    """Only exact, unique production controls on two stable foreground snapshots."""
    import navigation
    serial = config["tablet_serial"]
    def point():
        h.foreground(serial)
        raw = h.screen(serial)
        navigation.button(raw, "Tracking")
        guard(raw)
        nodes = navigation.ET.fromstring(raw.partition("</hierarchy>")[0] + "</hierarchy>").iter("node")
        control = h.unique(n for n in nodes if n.get("class") == "android.widget.Button"
                           and match(n.get("text", "")))
        h.require(control.get("enabled") == control.get("clickable") == "true", "button unavailable")
        bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", control.get("bounds", ""))
        h.require(bounds, "no bounds")
        x, y, r, b = map(int, bounds.groups())
        h.require(r > x and b > y, "empty bounds")
        return str((x+r)//2), str((y+b)//2)
    first = point()
    h.require(first == point(), "button moved")
    h.foreground(serial)
    h.run("adb", "-s", serial, "shell", "input", "tap", *first)
    time.sleep(.5)


def chat(config, spec):
    import navigation
    navigation.select(config, "Messages")
    prefix = f'{spec["slots"]["tablet"]} · {spec["channel"]}'
    android_button(config, lambda text: re.fullmatch(re.escape(prefix) + r" • \d+ unread", text.split("\n")[0]),
                   lambda raw: h.require('text="Fetch Messages"' in raw, "channel list unavailable"))


def saved_phone(config):
    import mobile
    try:
        # A verified live match or mismatch is final. No action runner is needed.
        return mobile.iphone(config)
    except h.Missing:
        # The signed control independently requires an idle disconnected UI to tap Retry.
        phone_control(config, "resume")
        return mobile.iphone(config)


def phone_control(config, op):
    import mobile
    import xcproof
    import hashlib
    expected = hashlib.sha256(config["tiff_node"].encode()).hexdigest()
    with command(op, expected):
        proof = mobile.physical_test(config, "testBenchControl")
        text = xcproof.payload(proof, "testBenchControl")
        h.require("HIL_ACTION_" + op in text.splitlines(), "unconfirmed device action")


def tracking(b):
    if b.target == "tablet":
        import navigation
        navigation.select(b.config, "Tracking")


def interrupt(b, case, pid):
    import lifecycle as life
    h.require(life.app_pid(b.config, b.target) == pid and b.connected(), "app changed")
    h.require(b.target in ("tablet", "iphone") and case in ("H06", "H07"), "invalid target")
    if b.target == "iphone":
        phone_control(b.config, "disconnect" if case == "H06" else "terminate")
    elif case == "H06":
        android_button(b.config, lambda t: t == "Disconnect",
                       lambda raw: h.require(life.tracking(raw, b.config["berry_node"]), "not ready"))
    else:
        h.run("adb", "-s", b.config["tablet_serial"], "shell", "am", "force-stop", h.ANDROID)


def recover(b):
    """Launch only an absent app. Allow startup auto-connect before a single saved Retry."""
    import lifecycle as life
    import mobile
    if b.absent():
        if b.target == "iphone":
            phone_control(b.config, "launch")
        else:
            h.run("adb", "-s", b.config["tablet_serial"], "shell", "am", "start", "-W",
                  "-n", h.ANDROID + "/.MainActivity")
        time.sleep(6)
    tracking(b)
    if b.target == "iphone":
        phone_control(b.config, "resume")
    else:
        raw = b.tablet()
        if h.probe(lambda: h.tablet_screen(raw, b.config["berry_node"]))[0] == h.BLOCKED:
            if h.probe(lambda: (h.PASS, mobile.retry_target(raw)))[0] == h.PASS:
                mobile.retry(b.config)
    until = time.monotonic() + 80
    while time.monotonic() < until:
        try:
            if b.connected():
                return
        except h.Missing:
            pass
        time.sleep(2)
    raise h.Missing("receiver did not recover")
