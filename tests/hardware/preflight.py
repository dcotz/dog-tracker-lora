"""H01 metadata or H02 live receiver checks (--sync): read installed app metadata and the existing local dashboard."""
import argparse
from hil_progress import emit
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

import report_paths

ROOT = Path(__file__).resolve().parents[2]
ANDROID = "com.dcotz.dogtracking"
IOS = "com.dcotz.DogTracking"
PASS, FAIL, BLOCKED, SKIP, NA = "PASS", "FAIL", "BLOCKED", "NOT RUN", "NOT APPLICABLE"


class Missing(Exception):
    """A fixed, safe diagnostic, never raw tool output."""


def require(condition, reason):
    if not condition:
        raise Missing(reason)


def run(*args):
    # GUI-launched shells on macOS often omit Android Studio's platform-tools.
    if args[0] == "adb":
        import shutil
        sdk = Path.home() / "Library/Android/sdk/platform-tools/adb"
        if not shutil.which("adb") and sdk.is_file():
            args = (str(sdk), *args[1:])
    try:
        result = subprocess.run(args, cwd=ROOT, timeout=18, capture_output=True,
                                stdin=subprocess.DEVNULL, check=True)
    except FileNotFoundError:
        raise Missing("tool missing") from None
    except subprocess.TimeoutExpired:
        raise Missing("tool timed out") from None
    except subprocess.CalledProcessError:
        raise Missing("command failed or unsupported") from None
    return result.stdout.decode().strip()


def unique(items):
    values = list(items)
    require(len(values) == 1, "missing or ambiguous evidence")
    return values[0]


def source_build(path, version, code):
    source = (ROOT / path).read_text()
    # Xcode repeats the same values for Debug and Release.
    return (unique(set(re.findall(version, source))), unique(set(re.findall(code, source))))


def android(serial):
    require(re.fullmatch(r"[A-Za-z0-9_-]+", serial), "configure tablet serial")
    rows = run("adb", "devices", "-l").splitlines()
    row = unique(r.split() for r in rows if r.split()[:1] == [serial])
    require(row[1] == "device" and any(x.startswith("usb:") for x in row),
            "expected authorised USB tablet")

    def shell(*args):
        return run("adb", "-s", serial, "shell", *args)

    require(shell("getprop", "ro.product.model") == "SM-T580"
            and shell("getprop", "ro.build.version.sdk") == "27", "expected SM-T580 API 27")
    data = shell("dumpsys", "package", ANDROID)
    require(re.findall(r"(?m)^\s*Package \[([^\]]+)\]", data) == [ANDROID]
            and re.search(r"(?m)^\s*User 0: .*\binstalled=true\b", data),
            "package missing or unsupported")
    return (unique(re.findall(r"(?m)^\s*versionName=(\S+)", data)),
            unique(re.findall(r"(?m)^\s*versionCode=(\d+)\b", data)))


def core_device(*args):
    data = json.loads(run("xcrun", "devicectl", "--quiet", *args, "--timeout", "12",
                          "--json-output", "-"))
    require(data["info"]["outcome"] == "success", "devicectl incomplete")
    return data["result"]


def ios(identifier):
    require(re.fullmatch(r"[0-9A-Fa-f-]{36}", identifier), "configure iPhone identifier")
    devices = core_device("list", "devices")["devices"]
    device = unique(d for d in devices if d["identifier"] == identifier)
    connection = device["connectionProperties"]
    require(connection["transportType"] == "wired" and connection["pairingState"] == "paired"
            and device["hardwareProperties"]["marketingName"].startswith("iPhone SE"),
            "expected paired wired iPhone SE")
    result = core_device("device", "info", "apps", "--device", identifier, "--bundle-id", IOS)
    require(result["deviceIdentifier"] == identifier, "app list belongs to another device")
    app = unique(a for a in result["apps"] if a["bundleIdentifier"] == IOS)
    return app["version"], app["bundleVersion"]


def installed(actual, expected, evidence=None):
    version, code = actual
    require(re.fullmatch(r"\d+\.\d+\.\d+", version) and re.fullmatch(r"\d+", code),
            "unsupported build metadata")
    if evidence is not None:
        evidence["installed"] = dict(version=version, build=code)
    observed = f"{version} ({code})"
    if actual != expected:
        raise Missing(f"installed {observed}, expected {expected[0]} ({expected[1]})")
    return PASS, f"installed {observed}, version and build match"


def peer(node, expected):
    require(re.fullmatch(r"![0-9a-f]{8}", node) and node not in ("!ffffffff", "!00000000"),
            "missing or unsupported live node ID")
    if node != expected:
        return FAIL, "live receiver ID differs from assigned role"
    return PASS, "live receiver ID matches"


def tablet_screen(raw, expected):
    # Android 8 appends a dump status line after the XML when writing to the TTY.
    xml, end, tail = raw.partition("</hierarchy>")
    require(end and len(raw) <= 2_000_000 and "<!" not in xml and "<" not in tail,
            "incomplete or ambiguous tablet screen")
    root = ET.fromstring(xml + end)
    require(root.tag == "hierarchy" and len(root) == 1 and root[0].get("package") == ANDROID,
            "open Dog Tracking on the tablet")

    def widget(n, kind, label):
        return (n.get("package") == ANDROID and n.get("class") == "android.widget." + kind
                and n.get("text") == label)

    # Profiles.kt renders the handheld fields as siblings, before saved profiles.
    sections = [list(parent)[i+1:] for parent in root.iter() for i, n in enumerate(parent)
                if widget(n, "TextView", "Handheld receiver")]
    require(len(sections) == 1, "show Handheld receiver on Tracking")
    rows = sections[0]
    require(rows and widget(rows[0], "TextView", rows[0].get("text"))
            and re.fullmatch(r"Connected(?: • [0-9]+ records)?", rows[0].get("text", "")),
            "handheld disconnected or synchronisation not confirmed")
    stop = unique(i for i, n in enumerate(rows)
                  if widget(n, "Button", "Disconnect") and n.get("enabled") == "true")
    require(not any(widget(n, "Button", "Reset receivers…") or widget(n, "Button", "Cancel")
                    for n in rows[:stop]), "not a settled handheld section")
    identity = unique(m[1] for n in rows[1:stop]
                      if n.get("package") == ANDROID and n.get("class") == "android.widget.TextView"
                      and (m := re.fullmatch(r".+ · (![0-9a-f]{8})(?:\s.*)?", n.get("text", ""), re.S)))
    return peer(identity, expected)


def foreground(serial):
    windows = run("adb", "-s", serial, "shell", "dumpsys", "window", "windows")
    require(any("mCurrentFocus=" in line and ANDROID + "/" in line for line in windows.splitlines()),
            "bring tablet Tracking to foreground")


def screen(serial):
    return run("adb", "-s", serial, "shell", "-tt", "uiautomator", "dump", "/dev/tty")


def tablet_sync(config):
    foreground(config["tablet_serial"])
    raw = screen(config["tablet_serial"])
    return tablet_screen(raw, config["berry_node"])


def read_state(config):
    host = ipaddress.IPv4Address(config["host"])
    port = config["port"]
    # A numeric address assigned to this Mac only. No proxy, redirects or credentials.
    require(isinstance(config["host"], str) and str(host) in re.findall(r"\binet ([0-9.]+)", run("ifconfig"))
            and (host.is_loopback or host.is_private) and type(port) is int and 1 <= port <= 65535,
            "expected a local private IPv4 address and valid port")
    require(type(config["sarn_port"]) is int, "invalid SARN port")
    body = run("curl", "-q", "--noproxy", "*", "--silent", "--max-time", "5",
               "--max-filesize", "8388608", "--write-out", "\n%{http_code}",
               f"http://{host}:{port}/api/state")
    payload, _, status = body.rpartition("\n")
    require(status == "200", "dashboard unavailable or access restricted")
    return json.loads(payload)


def dashboard(config, sync=False, *, state=None):
    receiver = (read_state(config) if state is None else state)["receiver"]
    require(receiver["connected"] is True, "receiver offline or unknown")
    target = receiver["target"]
    if sync:
        # Receiver.info() reports ready only after subscription. Never log the generation.
        require(receiver["switching"] is False and receiver["status"] == "Connected"
                and re.fullmatch("[0-9a-f]{24}", receiver["generation"]),
                "no settled dashboard subscription")
        status, detail = peer(receiver["node"], config["sarn_node"])
        if status != PASS:
            return status, detail
    require(re.fullmatch("![0-9a-f]{8}", config["sarn_node"])
            and config["sarn_node"] not in ("!ffffffff", "!00000000")
            and receiver["node"] == config["sarn_node"], "missing or unexpected receiver identity")
    require(target["transport"] == "wifi", "SARN node matches, expected Wi-Fi")
    require(target["address"] == config["sarn_host"]
            and type(target["port"]) is int and target["port"] == config["sarn_port"],
            "SARN node and Wi-Fi match, check the configured TCP address and port")
    if sync:
        return PASS, "active dashboard subscription, receiver ID and Wi-Fi endpoint match"
    return PASS, "SARN node and Wi-Fi endpoint match the reported connection only"


def probe(check):
    try:
        return check()
    except Missing as error:
        return BLOCKED, str(error)
    except (ET.ParseError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
        return BLOCKED, "malformed or unsupported evidence"
    except OSError:
        return BLOCKED, "local file or tool inaccessible"


def checkout():
    sha = run("git", "rev-parse", "--verify", "HEAD")
    require(re.fullmatch("[0-9a-f]{40}", sha), "unknown revision")
    require(not run("git", "status", "--porcelain", "--untracked-files=normal"), "dirty checkout")
    return PASS, sha


def mapping(config):
    require(isinstance(config, dict) and set(config) == {
        "tablet_serial", "iphone_identifier", "host", "port", "sarn_host", "sarn_port",
        "tiff_node", "berry_node", "sarn_node"}, "invalid configuration keys")
    require(re.fullmatch(r"[A-Za-z0-9_-]+", config["tablet_serial"])
            and re.fullmatch(r"[0-9A-Fa-f-]{36}", config["iphone_identifier"]),
            "configure both device identifiers")
    nodes = [config[k + "_node"] for k in ("tiff", "berry", "sarn")]
    require(all(re.fullmatch("![0-9a-f]{8}", n) and n not in ("!ffffffff", "!00000000")
                for n in nodes), "configure three valid node IDs")
    require(isinstance(config["sarn_host"], str) and config["sarn_host"].strip()
            and type(config["sarn_port"]) is int and 1 <= config["sarn_port"] <= 65535,
            "configure SARN TCP endpoint")
    if len(set(nodes)) != 3:
        return FAIL, "receiver roles must use distinct nodes"
    return PASS, "distinct receiver roles configured"


INVENTORY = {"checkout", "mapping", "host", "Android USB", "iOS wired", "backend build"}
LIVE = {"dashboard receiver", "iOS BLE TIFF", "Android BLE Berry"}


def evaluate(path, sync=False, retry=False, signed=False):
    rows = []

    def record(name, outcome, required=True):
        status, detail = outcome
        if required:
            emit(f"{name} · {status}", "check" if status == PASS else "attention")
        rows.append(dict(check=name, status=status, detail=detail, required=required))
        return status

    def load():
        nonlocal config
        require(path.is_file() and path.stat().st_size <= 16384, "missing or oversized configuration")
        config = json.loads(path.read_text())
        return mapping(config)

    config = {}
    record("checkout", probe(checkout))
    record("mapping", probe(load))
    supported = platform.system() == "Darwin"
    record("host", (PASS, "macOS") if supported else (BLOCKED, "macOS required"))

    def observe(name, check):
        record(name, probe(check) if supported and isinstance(config, dict) and config else (SKIP, "check prerequisites"))

    def mobile(name, package, query, *source):
        evidence = {"package": package}

        def compare():
            expected = source_build(*source)
            evidence["expected"] = dict(version=expected[0], build=expected[1])
            return installed(query(), expected, evidence)

        observe(name, compare)
        rows[-1]["evidence"] = evidence

    emit("Checking USB access and installed application builds")
    mobile("Android USB", ANDROID, lambda: android(config["tablet_serial"]),
           "apps/android/app/build.gradle", r"versionName '([^']+)'", r"versionCode (\d+)")
    mobile("iOS wired", IOS, lambda: ios(config["iphone_identifier"]),
           "apps/ios/DogTracking.xcodeproj/project.pbxproj",
           r"MARKETING_VERSION = ([\d.]+);", r"CURRENT_PROJECT_VERSION = (\d+);")
    def api():
        require(all(r["status"] == PASS for r in rows if r["check"] in
                    {"host", "checkout", "mapping"}), "check dashboard prerequisites")
        state = read_state(config)
        require(isinstance(state, dict) and isinstance(state.get("receiver"), dict)
                and isinstance(state.get("profiles"), dict), "dashboard API unavailable")
        return PASS, state

    emit("Checking local dashboard API")
    api_status, snapshot = probe(api)
    if sync:
        prerequisites = {r["check"]: r["status"] for r in rows}

        def ready(*names):
            return all(prerequisites[key] == PASS for key in ("checkout", "mapping", "host", *names))

        skipped = (SKIP, "check prerequisites and device build")
        record("dashboard receiver", probe(lambda: dashboard(config, True, state=snapshot))
               if ready() and api_status == PASS else skipped)
        import mobile
        def tablet(config):
            import navigation
            if navigation.automatic.get():
                navigation.select(config, "Tracking")
            import active
            return (mobile.retry if retry or active.saved.get() else tablet_sync)(config)
        emit("Tablet · opening Tracking and checking live receiver ID")
        record("Android BLE Berry", probe(lambda: tablet(config)) if ready("Android USB") else skipped)
        def phone():
            require(signed, "live localID and Disconnect require signed UI evidence")
            import active
            if active.saved.get():
                return active.saved_phone(config)
            return mobile.iphone(config)
        emit("iPhone · checking live ID. Keep unlocked and approve UI Automation if prompted.")
        record("iOS BLE TIFF", probe(phone) if ready("iOS wired") else skipped)

    # Service provenance is independent of the radio's current connection state.
    def backend_build():
        import bench_server
        require(api_status == PASS, "dashboard API unavailable")
        try:
            revision = bench_server.verify(config["port"])
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError):
            raise Missing("no verified bench launch for the listening process") from None
        return PASS, "verified listener and matching source at " + revision

    emit("Verifying dashboard process and running source")
    record("backend build", probe(backend_build))
    record("Mesh Toolkit", (NA, "exclusive SARN use reserved for H08"), required=False)
    return rows


def outcome(rows, *, sync=True):
    required = [row["status"] for row in rows if row["required"]]
    expected = INVENTORY | LIVE if sync else INVENTORY
    if FAIL in required:
        return FAIL, 1
    if (len(required) != len(expected) or {r["check"] for r in rows if r["required"]} != expected
            or any(status != PASS for status in required)):
        return BLOCKED, 2
    return PASS, 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="override local HIL mapping")
    parser.add_argument("--sync", action="store_true", help="H02 read-only receiver synchronisation")
    parser.add_argument("--retry-tablet", action="store_true", help="tap saved Retry once on idle Tracking")
    parser.add_argument("--signed-ios", action="store_true", help="run the dedicated physical UI test")
    args = parser.parse_args()
    import private_paths
    private_paths.configure(parser, args)
    if (args.retry_tablet or args.signed_ios) and not args.sync:
        parser.error("bench actions require --sync")
    case = "H02" if args.sync else "H01"
    write = new_writer(case=case)
    rows = evaluate(args.config, args.sync, args.retry_tablet, args.signed_ios)
    status, code = outcome(rows, sync=args.sync)
    return write(case, rows, status, code)


def new_writer(*, paired=False, case=None):
    try:
        run = report_paths.reserve(ROOT)
        if case:
            run.activate(case)
    except OSError:
        print("Cannot reserve hardware report folder", file=sys.stderr)
        raise SystemExit(3) from None

    def write(case, rows, status, code):
        return write_report(case, rows, status, code, run=run, paired=paired)
    return write


def write_report(case, rows, status, code, *, run=None, paired=False):
    now = datetime.now(timezone.utc)
    revision = rows[0]["detail"] if rows[0]["status"] == PASS else None
    report = dict(schema=1, case=case, utc=now.isoformat(), checkout_sha=revision,
                  status=status, exit_code=code, checks=rows)
    summary = [f"{case} {status} • {now.isoformat()}"]
    summary.extend(f"{r['check']}: {r['status']} — {r['detail']}" for r in rows)
    try:
        run = run or report_paths.reserve(ROOT)
        folder = run.case_folder(case) if paired else run.folder
        report.update(run.metadata)
        summary.insert(0, f"{run.folder.name} • {run.started.isoformat()}")
        readable = "\n".join(summary) + "\n"
        print(readable, end="")
        report_paths.save(folder, report, readable)
        print(folder.relative_to(ROOT))
    except OSError:
        print("Report write failed", file=sys.stderr)
        return 3
    return code


if __name__ == "__main__":
    sys.modules["preflight"] = sys.modules[__name__]
    sys.exit(main())
