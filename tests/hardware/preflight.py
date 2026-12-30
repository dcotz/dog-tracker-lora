"""H01 only: read installed app metadata and the existing local dashboard."""
import argparse
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import platform
import re
import subprocess
import sys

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


def dashboard(config):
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
    receiver = json.loads(payload)["receiver"]
    require(receiver["connected"] is True, "receiver offline or unknown")
    target = receiver["target"]
    require(re.fullmatch("![0-9a-f]{8}", config["sarn_node"])
            and config["sarn_node"] not in ("!ffffffff", "!00000000")
            and receiver["node"] == config["sarn_node"], "missing or unexpected receiver identity")
    require(target["transport"] == "wifi", "SARN node matches, expected Wi-Fi")
    require(target["address"] == config["sarn_host"]
            and type(target["port"]) is int and target["port"] == config["sarn_port"],
            "SARN node and Wi-Fi match, check the configured TCP address and port")
    return PASS, "SARN node and Wi-Fi endpoint match the reported connection only"


def probe(check):
    try:
        return check()
    except Missing as error:
        return BLOCKED, str(error)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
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


def evaluate(path):
    rows = []

    def record(name, outcome, required=True):
        status, detail = outcome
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

    mobile("Android USB", ANDROID, lambda: android(config["tablet_serial"]),
           "apps/android/app/build.gradle", r"versionName '([^']+)'", r"versionCode (\d+)")
    mobile("iOS wired", IOS, lambda: ios(config["iphone_identifier"]),
           "apps/ios/DogTracking.xcodeproj/project.pbxproj",
           r"MARKETING_VERSION = ([\d.]+);", r"CURRENT_PROJECT_VERSION = (\d+);")
    observe("dashboard receiver", lambda: dashboard(config))
    # Device inventories cannot attest a live BLE peer. /api/state does not
    # publish a build identifier. Never substitute a config label or HEAD.
    for name in ("iOS BLE TIFF", "Android BLE Berry"):
        record(name, (BLOCKED, "no passive peer identity in app inventory"))

    def backend_build():
        version = unique(re.findall(r"^# Dog Tracking service ([\d.]+)$",
                                    (ROOT / "backend/tracking_service/README.md").read_text(), re.M))
        return BLOCKED, f"expected {version}, running revision unavailable from /api/state"

    record("backend build", probe(backend_build))
    record("Mesh Toolkit", (NA, "exclusive SARN use reserved for H08"), required=False)
    return rows


def outcome(rows):
    required = [row["status"] for row in rows if row["required"]]
    expected = {"checkout", "mapping", "host", "Android USB", "iOS wired", "dashboard receiver",
                "iOS BLE TIFF", "Android BLE Berry", "backend build"}
    if FAIL in required:
        return FAIL, 1
    if (len(required) != len(expected) or {r["check"] for r in rows if r["required"]} != expected
            or any(status != PASS for status in required)):
        return BLOCKED, 2
    return PASS, 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    rows = evaluate(args.config)
    status, code = outcome(rows)
    now = datetime.now(timezone.utc)
    revision = rows[0]["detail"] if rows[0]["status"] == PASS else None
    report = dict(schema=1, case="H01", utc=now.isoformat(), checkout_sha=revision,
                  status=status, exit_code=code, checks=rows)
    summary = [f"H01 {status} • {now.isoformat()}"]
    summary.extend(f"{r['check']}: {r['status']} — {r['detail']}" for r in rows)
    readable = "\n".join(summary) + "\n"
    print(readable, end="")
    try:
        folder = ROOT / "test-reports/hardware" / now.strftime("%Y%m%dT%H%M%S%fZ")
        folder.mkdir(parents=True)
        (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        (folder / "report.txt").write_text(readable)
        print(folder.relative_to(ROOT))
    except OSError:
        print("Report write failed", file=sys.stderr)
        return 3
    return code


if __name__ == "__main__":
    sys.exit(main())
