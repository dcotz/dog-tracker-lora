import unittest

from ..utilities.ios.build_install import app_version_from_build_settings, is_current_app


class CurrentAppTests(unittest.TestCase):
    """Test how the installer decides whether a device has the current app."""

    def test_same_version_and_build_is_current(self) -> None:
        """Treat matching marketing version and build number as current."""
        self.assertTrue(is_current_app(("1.3.2", "42"), ("1.3.2", "42")))

    def test_different_build_is_not_current(self) -> None:
        """Require an install when the build number differs."""
        self.assertFalse(is_current_app(("1.3.2", "41"), ("1.3.2", "42")))

    def test_missing_install_is_not_current(self) -> None:
        """Require an install when no app is installed."""
        self.assertFalse(is_current_app(None, ("1.3.2", "42")))

    def test_reads_version_and_build_for_app_target(self) -> None:
        """Read the app version and build from DogTracking's Xcode settings."""
        settings = [
            {
                "target": "DogTracking",
                "buildSettings": {
                    "MARKETING_VERSION": "1.3.2",
                    "CURRENT_PROJECT_VERSION": "42",
                },
            }
        ]
        self.assertEqual(app_version_from_build_settings(settings), ("1.3.2", "42"))


if __name__ == "__main__":
    unittest.main()
