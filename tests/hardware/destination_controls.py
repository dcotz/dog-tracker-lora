"""Fictional destination-only plan and command checks. Never launch Xcode."""
import os
import plistlib
from pathlib import Path
import tempfile
from private_paths import work
import unittest
from unittest.mock import patch

import destination as d
import mobile
import preflight as h


class Destination(unittest.TestCase):
    def setUp(self):
        self.target = dict(TestHostBundleIdentifier=d.RUNNER, TestBundlePath=d.BUNDLE,
                           BlueprintName="Handheld", IsUITestBundle=True,
                           UseUITargetAppProvidedByTests=True, DSTROOTPath="/tmp/fictional",
                           TestHostPath="host", UITargetAppPath="app", DependentProductPaths=["host"])
        self.plan = dict(TestConfigurations=[dict(TestTargets=[self.target])])

    def test_tab_opt_in_only_in_temporary_plan(self):
        import navigation
        with tempfile.TemporaryDirectory(dir=work()) as folder:
            source = Path(folder) / "original.xctestrun"
            source.write_bytes(plistlib.dumps(self.plan))
            with patch.object(h, "ROOT", Path(folder)/"fixture-repo"):
                for value in (False, True, False):
                    token = navigation.automatic.set(value)
                    try:
                        result = plistlib.loads(d.prepare(source, folder).read_bytes())
                        env = result["TestConfigurations"][0]["TestTargets"][0]["EnvironmentVariables"]
                        self.assertEqual(env["HIL_AUTO_TABS"], str(int(value)))
                        self.assertEqual(plistlib.loads(source.read_bytes()), self.plan)
                    finally:
                        navigation.automatic.reset(token)

    def test_only_installed(self):
        target = d.installed_plan(self.plan)["TestConfigurations"][0]["TestTargets"][0]
        self.assertTrue(target["UseDestinationArtifacts"])
        self.assertEqual(target["TestBundleDestinationRelativePath"], d.BUNDLE)
        self.assertEqual(target["UITargetAppBundleIdentifier"], h.IOS)
        self.assertIn("DSTROOTPath", self.target)
        self.assertFalse({"TestBundlePath", "TestHostPath", "UITargetAppPath",
                          "DSTROOTPath", "DependentProductPaths"}.intersection(target))

    def test_unrelated_and_extra_targets(self):
        self.target["TestHostBundleIdentifier"] = "unrelated"
        with self.assertRaises(ValueError):
            d.installed_plan(self.plan)
        self.target["TestHostBundleIdentifier"] = d.RUNNER
        self.plan["TestConfigurations"][0]["TestTargets"].append(self.target)
        with self.assertRaises(ValueError):
            d.installed_plan(self.plan)

    def test_timeout_no_install_or_fallback(self):
        device = dict(identifier="wired", hardwareProperties=dict(udid="a"*24),
                      connectionProperties=dict(transportType="wired"))
        with tempfile.TemporaryDirectory(dir=work()) as folder:
            path = Path(folder)/"fixture.xctestrun"
            path.write_bytes(plistlib.dumps(self.plan))
            with patch.object(h, "ROOT", Path(folder)/"fixture-repo"), patch.dict(os.environ, DOG_TRACKING_INSTALLED_XCTESTRUN=str(path)), \
                    patch.object(mobile.report_paths, "evidence", return_value=Path("/fiction")), \
                    patch.object(mobile.private_paths, "work", return_value=folder), \
                    patch.object(h, "core_device", side_effect=[dict(devices=[device]),
                                 dict(passcodeRequired=False), dict(apps=[dict(bundleIdentifier=d.RUNNER)])]), \
                    patch.object(mobile.subprocess, "Popen") as launch:
                proc = launch.return_value.__enter__.return_value
                proc.communicate.return_value = (b"Timed out while enabling automation mode.", None)
                with self.assertRaisesRegex(h.Missing, "automation timed out"):
                    mobile.physical_test({"iphone_identifier":"wired"}, "testLivePeer")
                launch.assert_called_once()
                args = launch.call_args.args[0]
                self.assertIn("test-without-building", args)
                self.assertNotIn("-project", args)
                self.assertNotIn("-allowProvisioningUpdates", args)


if __name__ == "__main__":
    unittest.main()
