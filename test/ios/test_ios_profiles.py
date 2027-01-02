"""Real-hardware profile configuration tests."""
import unittest

from test.shared.profile_steps import ProfileSteps
from test.utilities.ios.device import IOSDevice


class IOSProfileTests(ProfileSteps, unittest.TestCase):
    platform = "ios"
    device_factory = IOSDevice
