"""Launch the trusted-LAN bench dashboard from a fresh Git snapshot, or verify its listener."""
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
ENTRY = "tests/hardware/bench_server.py"
PARTS = ("backend/tracking_service", "apps/web", "libraries/radio", ENTRY)
DATA = Path.home() / ".dog-tracking"


def check(value):
    if not value:
        raise ValueError("unverified bench listener")


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, stderr=subprocess.DEVNULL, timeout=8).decode().strip()


def digest(files):
    hashes = [(k, hashlib.sha256(v).hexdigest()) for k, v in sorted(files.items())]
    return hashlib.sha256(json.dumps(hashes).encode()).hexdigest()


def archive(ref="HEAD"):
    sha = command("git", "rev-parse", "--verify", ref)
    check(re.fullmatch("[a-f0-9]{40}", sha))
    data = subprocess.check_output(["git", "archive", sha, *PARTS], cwd=ROOT, timeout=12)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        files = {m.name: tar.extractfile(m).read() for m in tar if m.isfile()}
    check(files.get(ENTRY) == Path(__file__).read_bytes())
    return sha, files


def snapshot(folder, sealed=None):
    files = {}
    for path in folder.rglob("*"):
        st = path.lstat()
        check(not path.is_symlink() and not st.st_mode & 0o222)
        if sealed is not None:
            check(st.st_ctime_ns <= sealed)
        if path.is_file():
            files[path.relative_to(folder).as_posix()] = path.read_bytes()
    return digest(files)


def process(pid):
    start = command("ps", "-p", str(pid), "-o", "lstart=")
    binary = command("lsof", "-a", "-p", str(pid), "-d", "txt", "-Fn").splitlines()[2]
    check(start and binary.startswith("n/") and Path(binary[1:]).name.lower().startswith("python"))
    return dict(pid=pid, start=start, executable=binary[1:])


def listener(port):
    return int(command("lsof", "-nP", "-t", "-iTCP:" + str(port), "-sTCP:LISTEN"))


def validate(record, actual, expected, port):
    check(record["process"] == actual and record["digest"] == expected and
          record["port"] == port and re.fullmatch("[0-9a-f]{40}", record["revision"]))
    return record["revision"]


def verify(port):
    # Discover the source and receipt via the actual listening PID, never a configured path.
    pid = listener(port)
    cwd = command("lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn").splitlines()
    check(cwd[:2] == ["p" + str(pid), "fcwd"] and cwd[2].startswith("n/"))
    root = Path(cwd[2][1:])
    check(root.parent.parent == DATA and root.parent.name.startswith("bench-") and root.name == "source")
    receipt = root.parent / "receipt.json"
    check(not receipt.is_symlink() and receipt.stat().st_uid == os.getuid() and
          receipt.stat().st_size < 4096 and receipt.stat().st_mode & 0o777 == 0o400)
    held = command("lsof", "-a", "-p", str(pid), "-Fn", str(receipt)).splitlines()
    check("n" + str(receipt) in held)
    record = json.loads(receipt.read_text())
    actual = process(pid)
    argv = command("ps", "-ww", "-p", str(pid), "-o", "command=")
    check(argv.endswith(f" -IB {root / ENTRY} serve {record['revision']} {record['digest']}"))
    expected = digest(archive()[1])
    check(snapshot(root, receipt.stat().st_ctime_ns) == expected)
    check(listener(port) == pid and process(pid) == actual)
    revision = validate(record, actual, expected, port)
    check(digest(archive(revision)[1]) == expected)
    return revision


def prepare():
    check(sys.flags.isolated and not command("git", "status", "--porcelain"))
    cfg = json.loads((DATA / "h01.json").read_text())
    # A launch is never a takeover. The normal backend also holds its own DB lock.
    busy = subprocess.run(["lsof", "-nP", "-iTCP:" + str(cfg["port"]), "-sTCP:LISTEN"],
                          capture_output=True, timeout=8)
    check(busy.returncode == 1 and not busy.stdout and not busy.stderr)
    sha, files = archive()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="bench-")) / "source"
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o400)
    for path in [*folder.rglob("*"), folder]:
        if path.is_dir():
            path.chmod(0o500)
    check(snapshot(folder) == digest(files))
    os.chdir(folder)
    os.execv(sys.executable, [sys.executable, "-IB", str(folder / ENTRY), "serve", sha, digest(files)])


def serve(sha, expected):
    check(sys.flags.isolated and sys.dont_write_bytecode and Path.cwd() == ROOT)
    check(snapshot(ROOT) == expected and re.fullmatch("[a-f0-9]{40}", sha))
    cfg = json.loads((DATA / "h01.json").read_text())
    host, port = str(ipaddress.IPv4Address(cfg["host"])), cfg["port"]
    check(ipaddress.ip_address(host).is_private and type(port) is int and 1 <= port <= 65535)
    check((DATA / "dashboard.sqlite3").is_file())
    record = dict(revision=sha, digest=expected, process=process(os.getpid()), port=port)
    receipt = ROOT.parent / "receipt.json"
    with receipt.open("x") as f:
        json.dump(record, f)
    receipt.chmod(0o400)
    sys.path.insert(0, str(ROOT))
    import importlib.util
    check(list(importlib.util.find_spec("backend").submodule_search_locations) == [str(ROOT / "backend")])
    # Keep the exact receipt inode open for the entire normal server lifetime.
    with receipt.open():
        sys.argv = ["backend.tracking_service", "--trusted-lan", "--bind", host, "--port", str(port)]
        runpy.run_module("backend.tracking_service", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["launch"]:
        prepare()
    elif len(sys.argv) == 4 and sys.argv[1] == "serve":
        serve(*sys.argv[2:])
    else:
        sys.exit("Expected launch")
