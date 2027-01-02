"""Real-hardware profile configuration tests."""
import unittest

from test.shared.profile_steps import ProfileSteps
from test.utilities.android.device import AndroidDevice


class AndroidProfileTests(ProfileSteps, unittest.TestCase):
    platform = "android"
    device_factory = AndroidDevice
