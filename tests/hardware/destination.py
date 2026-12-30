"""Xcode 16 destination-only test plan for an already installed HIL runner."""
from copy import deepcopy

RUNNER = "com.dcotz.DogTracking.Handheld.xctrunner"
BUNDLE = "__TESTHOST__/PlugIns/Handheld.xctest"


def installed_plan(plan):
    result = deepcopy(plan)
    config, = result["TestConfigurations"]
    target, = config["TestTargets"]
    if (target["TestHostBundleIdentifier"] != RUNNER or target["TestBundlePath"] != BUNDLE
            or target["BlueprintName"] != "Handheld" or target["IsUITestBundle"] is not True
            or target.get("UseUITargetAppProvidedByTests") is not True):
        raise ValueError("unexpected physical test target")
    for key in ("DSTROOTPath", "TestHostPath", "TestBundlePath", "UITargetAppPath", "DependentProductPaths"):
        target.pop(key, None)
    target.update(UseDestinationArtifacts=True, TestBundleDestinationRelativePath=BUNDLE,
                  UITargetAppBundleIdentifier="com.dcotz.DogTracking")
    return result


def prepare(source, directory):
    """Only accept a local, operator-supplied Xcode plan outside the checkout."""
    import os
    import plistlib
    from pathlib import Path
    import preflight as h

    path = Path(source).expanduser().resolve()
    h.require(path.is_file() and not path.is_relative_to(h.ROOT) and path.suffix == ".xctestrun"
              and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o022
              and path.stat().st_size <= 1048576, "use a private local Handheld test plan")
    try:
        plan = installed_plan(plistlib.loads(path.read_bytes()))
    except (ValueError, KeyError, TypeError, AttributeError, plistlib.InvalidFileException):
        raise h.Missing("unsupported standalone Handheld test plan") from None
    output = Path(directory) / "installed.xctestrun"
    output.write_bytes(plistlib.dumps(plan))
    return output
