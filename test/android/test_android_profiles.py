"""Real-hardware profile configuration tests."""
import unittest

from test.shared.profile_steps import ProfileSteps
from test.utilities.android.device import AndroidDevice


class AndroidProfileTests(ProfileSteps, unittest.TestCase):
    """Check duplicate IDs and clean up temporary profiles on the device.

    Run the whole class. The ordered steps live in test/shared/profile_steps.py.
    """

    platform = "android"
    device_factory = AndroidDevice
