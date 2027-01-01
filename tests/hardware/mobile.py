"""Explicit, bounded bench actions. No app launch, pairing, GPS or settings taps."""
import hashlib
from hil_progress import emit
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

import preflight as h
import xcproof
import private_paths
import report_paths


def retry_target(raw):
    # Only the saved-device Retry in an idle Tracking section. Never tap a scan result.
    xml, end, tail = raw.partition("</hierarchy>")
    h.require(end and len(raw) <= 2_000_000 and "<!" not in xml and "<" not in tail,
              "invalid hierarchy")
    tree = ET.fromstring(xml + end)
    h.require(tree.tag == "hierarchy" and len(tree) == 1 and
              all(n.get("package") == h.ANDROID for n in tree.iter("node")), "wrong foreground")
    rows = h.unique(list(parent)[i+1:] for parent in tree.iter() for i, n in enumerate(parent)
                    if n.get("text") == "Handheld receiver")
    import active
    status = rows[0].get("text", "") if rows else ""
    offline = status.startswith("Disconnected") or (active.enabled.get()
              and re.fullmatch(r"Read timed out|Link lost \(\d+\)", status))
    h.require(offline and
              not any(n.get("text") in ("Disconnect", "Cancel", "Stop scan") for n in tree.iter()),
              "not idle, check Tracking manually")
    button = h.unique(n for row in rows for n in row.iter() if n.get("text") == "Retry")
    h.require(button.get("class") == "android.widget.Button" and
              button.get("enabled") == button.get("clickable") == "true",
              "saved Retry unavailable")
    bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", button.get("bounds", ""))
    h.require(bounds, "missing button geometry")
    x, y, right, bottom = map(int, bounds.groups())
    h.require(right > x and bottom > y, "empty button geometry")
    return str((x + right)//2), str((y + bottom)//2)


def retry(config):
    serial = config["tablet_serial"]
    def inspect():
        h.foreground(serial)
        return h.screen(serial)

    raw = inspect()
    if h.probe(lambda: h.tablet_screen(raw, config["berry_node"]))[0] in (h.PASS, h.FAIL):
        return h.tablet_screen(raw, config["berry_node"])
    point = retry_target(raw)
    h.require(point == retry_target(inspect()), "Tracking moved, no tap")
    h.foreground(serial)
    h.run("adb", "-s", serial, "shell", "input", "tap", *point)
    emit("Tablet · saved Retry tapped. Waiting for Bluetooth sync")
    time.sleep(12)
    return h.tablet_screen(inspect(), config["berry_node"])


def verdict(log, expected):
    log = xcproof.payload(log, "testLivePeer")
    h.require(log.count("H02_LIVE_") == 1, "missing or ambiguous live marker")
    digest = h.unique(re.findall(r"(?m)^H02_LIVE_([a-f0-9]{64})\s*$", log))
    h.require(digest not in {hashlib.sha256(n.encode()).hexdigest() for n in ("!00000000","!ffffffff")},
              "invalid live ID")
    if digest != hashlib.sha256(expected.encode()).hexdigest():
        return h.FAIL, "live iPhone peer differs from assignment"
    return h.PASS, "connected iPhone handheld ID matches"


def physical_test(config, method):
    device = h.unique(d for d in h.core_device("list", "devices")["devices"]
                      if d["identifier"] == config["iphone_identifier"])
    udid = device["hardwareProperties"]["udid"]
    h.require(device["connectionProperties"]["transportType"] == "wired" and
              re.fullmatch("[A-Fa-f0-9-]{24,40}", udid), "wired destination unavailable")
    evidence = report_paths.evidence()
    with tempfile.TemporaryDirectory(prefix="ios-", dir=private_paths.work()) as directory:
        return _run_test(config, method, udid, directory, evidence)


def _run_test(config, method, udid, directory, evidence):
    plan = os.environ.get("DOG_TRACKING_INSTALLED_XCTESTRUN")
    if plan is None and os.path.lexists(private_paths.base() / "Handheld.xctestrun"):
        plan = private_paths.base() / "Handheld.xctestrun"
    if plan is None:
        import active
        h.require(not active.enabled.get(), "installed HIL plan required")
        h.require(not os.path.lexists(private_paths.base() / "h01.json"),
                  "local HIL configuration requires the original installed Handheld plan")
    if plan is not None:
        import destination
        identifier = config["iphone_identifier"]
        lock = h.core_device("device", "info", "lockState", "--device", identifier)
        if lock.get("passcodeRequired") is not False:
            emit("Unlock the iPhone, then rerun the blocked check.", "attention")
        h.require(lock.get("passcodeRequired") is False, "unlock the wired iPhone")
        apps = h.core_device("device", "info", "apps", "--device", identifier)["apps"]
        h.unique(app for app in apps if app.get("bundleIdentifier") == destination.RUNNER)
        prepared = destination.prepare(plan, directory)
        args = ["xcodebuild", "test-without-building", "-xctestrun", str(prepared),
                "-destination", "platform=iOS,id=" + udid, "-destination-timeout", "15",
                "-parallel-testing-enabled", "NO", "-only-testing:Handheld/Handheld/" + method,
                "-resultBundlePath", str(evidence / "proof.xcresult")]
    else:
        project = h.ROOT / "apps/ios/DogTracking.xcodeproj/project.pbxproj"
        team = h.unique(set(re.findall(r"DEVELOPMENT_TEAM = ([A-Z0-9]{10});", project.read_text())))
        # Keep Xcode artefacts private, outside Git. Never request provisioning updates.
        args = ["xcodebuild", "-project", "tests/hardware/ios/Handheld.xcodeproj",
                "-scheme", "Handheld", "-destination", "platform=iOS,id=" + udid,
                "-destination-timeout", "15", "-derivedDataPath", directory,
                "-parallel-testing-enabled", "NO", "-disableAutomaticPackageResolution",
                "DEVELOPMENT_TEAM=" + team, "-only-testing:Handheld/Handheld/" + method, "test"]
        args.extend(["-resultBundlePath", str(evidence / "proof.xcresult")])
    with subprocess.Popen(args, cwd=h.ROOT, env=dict(os.environ, TMPDIR=directory), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True) as proc:
        try:
            output = proc.communicate(timeout=180)[0].decode(errors="replace")
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            raise h.Missing("physical XCTest timed out") from None
    h.require("Timed out while enabling automation mode" not in output,
              "XCTest automation timed out; unlock and check Settings > Developer > Enable UI Automation")
    h.require("DSTROOT install style" not in output, "use the installed Handheld runner plan")
    h.require("provisioning profile" not in output.lower() or not proc.returncode,
              "signed UI runner needs a local provisioning profile")
    h.require(proc.returncode == 0, "XCTest unavailable, check signing, trust and unlock")
    return xcproof.read(evidence / "proof.xcresult", method, udid)


def iphone(config):
    return verdict(physical_test(config, "testLivePeer"), config["tiff_node"])
