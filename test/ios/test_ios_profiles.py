"""Real-hardware profile configuration tests."""
import unittest

from test.shared.profile_steps import ProfileSteps
from test.utilities.ios.device import IOSDevice


class IOSProfileTests(ProfileSteps, unittest.TestCase):
    """Check duplicate IDs and clean up temporary profiles on the device.

    Run the whole class. The ordered steps live in test/shared/profile_steps.py.
    """

    platform = "ios"
    device_factory = IOSDevice
