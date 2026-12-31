"""One local, exclusive H08 transfer. Never terminate a worker or scan for another service."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import lifecycle as life
from lifecycle import bench, h, verify


def prepare(b, original):
    from toolkit import binding, socket_check
    # Require the same trusted bench entry point, revision and interpreter.
    h.require(b.revision == h.checkout()[1] and bench.verify(b.port) == b.revision,
              "start the verified bench on this revision")
    h.require(json.loads((bench.DATA / "h01.json").read_bytes()) == b.config,
              "bench mapping differs")
    executable = Path(sys.executable)
    argv = bench.command("ps", "-ww", "-p", str(b.original), "-o", "command=")
    h.require(argv.startswith(str(executable) + " -IB "), "use the same bench Python interpreter")
    h.require(bench.command("ps", "-p", str(b.original), "-o", "uid=") == str(os.getuid()),
              "unexpected listener owner")
    subprocess.run([sys.executable, "-IB", "-c",
                    "import fastapi,uvicorn,meshtastic.tcp_interface"], timeout=15,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    identity = bench.process(b.original)
    verify(b.session()[0] == b.original and binding(b) == original, "dashboard changed")
    socket_check(b.config, b.original)
    verify(bench.process(b.original) == identity, "process changed")
    return identity


def release(b, identity):
    # No escalation, process group signalling or forced termination.
    verify(bench.listener(b.port) == b.original and bench.process(b.original) == identity,
           "listener replaced")
    b.release_requested = True
    os.kill(b.original, signal.SIGTERM)
    wait_for_exit(b)


def wait_for_exit(b):
    until = time.monotonic() + 40
    while time.monotonic() < until:
        if b.absent() and not subprocess.run(["ps", "-p", str(b.original), "-o", "pid="],
                                             timeout=5, capture_output=True).stdout.strip():
            life.ownership(b.config, None)
            return
        time.sleep(1)
    raise h.Missing("dashboard exit not proven")


def resume(b):
    h.require(b.absent(), "listener already running")
    life.ownership(b.config, None)
    verify(h.checkout() == (h.PASS, b.revision), "checkout changed")
    verify(json.loads((bench.DATA / "h01.json").read_bytes()) == b.config, "mapping changed")
    stat = (bench.DATA / "dashboard.sqlite3").stat()
    verify(b.database == (stat.st_dev, stat.st_ino), "database changed")
    proc = subprocess.Popen([sys.executable, "-IB", bench.ENTRY, "launch"], cwd=bench.ROOT,
                            start_new_session=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    until = time.monotonic() + 100
    while time.monotonic() < until:
        h.require(proc.poll() is None, "launcher exited")
        if not b.absent():
            verify(bench.listener(b.port) == proc.pid, "listener replaced")
            if h.probe(lambda: h.dashboard(b.config, True))[0] == h.PASS:
                return
        time.sleep(2)
    raise h.Missing("dashboard restoration timed out")
