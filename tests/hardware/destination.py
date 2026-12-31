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
    """Require the original Xcode plan and a verified private location inside the checkout."""
    import os
    import plistlib
    from pathlib import Path
    import preflight as h

    import private_paths
    path = private_paths.input_path(source)
    h.require(path.is_file() and path.suffix == ".xctestrun"
              and path.stat().st_uid == os.getuid() and not path.stat().st_mode & 0o022
              and path.stat().st_size <= 1048576, "use a private local Handheld test plan")
    try:
        original = plistlib.loads(path.read_bytes())
        if path.is_relative_to(h.ROOT):
            target = original["TestConfigurations"][0]["TestTargets"][0]
            host = "__TESTROOT__/Debug-iphoneos/Handheld-Runner.app"
            h.require(target.get("TestHostPath") == host and target.get("ProductModuleName") == "Handheld"
                      and target.get("IsXCTRunnerHostedTestBundle") is True
                      and target.get("DependentProductPaths") == [host, host + "/PlugIns/Handheld.xctest"]
                      and not any(key in target for key in ("UseDestinationArtifacts", "UITargetAppPath",
                                                           "TestBundleDestinationRelativePath", "UITargetAppBundleIdentifier")),
                      "original physical Handheld plan required")
        plan = installed_plan(original)
        import navigation
        env = plan["TestConfigurations"][0]["TestTargets"][0].setdefault("EnvironmentVariables", {})
        import active
        env.pop("HIL_ACTION", None)
        env.pop("HIL_EXPECTED", None)
        if active.enabled.get() and active.action.get():
            env["HIL_ACTION"], env["HIL_EXPECTED"] = active.action.get()
        env["HIL_AUTO_TABS"] = "1" if navigation.automatic.get() else "0"
    except (ValueError, IndexError, KeyError, TypeError, AttributeError, plistlib.InvalidFileException):
        raise h.Missing("unsupported standalone Handheld test plan") from None
    output = Path(directory) / "installed.xctestrun"
    output.write_bytes(plistlib.dumps(plan))
    return output
