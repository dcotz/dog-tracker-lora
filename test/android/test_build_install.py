"""Version and installer checks with fictional APK metadata."""
import unittest
from unittest.mock import patch
from test.utilities.android import device as b


class BuildInstallTests(unittest.TestCase):
    def test_same_version_and_build_is_current(self):
        self.assertTrue(b.is_current_app(("1.0", "4"), ("1.0", "4")))

    def test_different_build_is_not_current(self):
        self.assertFalse(b.is_current_app(("1.0", "3"), ("1.0", "4")))

    def test_missing_install_is_not_current(self):
        self.assertFalse(b.is_current_app(None, ("1.0", "4")))

    def test_reads_version_and_build_for_app_target(self):
        self.assertEqual(b.app_version_from_build_settings("versionCode 4\nversionName '1.0'"), ("1.0", "4"))

    def test_matching_old_apk_requires_bench(self):
        dump = "versionCode=4 minSdk=27\nversionName=1.0"
        self.assertIsNone(b.installed_app_version(dump))
        self.assertEqual(b.installed_app_version(dump + "\n" + b.PACKAGE + ".RECEIVER_BENCH"), ("1.0", "4"))

    def test_current_build_launch_is_optional(self):
        device = b.AndroidTarget("test", "tablet")
        with patch.object(b, "list_devices", return_value=[device]), patch.object(b, "find_adb", return_value="adb"), \
                patch.object(b.AndroidDevice, "launch") as step, patch.object(b.AndroidDevice, "command", return_value=""), \
                patch.object(b, "is_current_app", return_value=True):
            for extra in (["--no-launch"], []):
                with patch("sys.argv", ["build_install.py", "--skip-if-current", *extra]):
                    self.assertEqual(b.cli("build_install"), 0)
                    self.assertEqual(step.call_count, int(not extra))
