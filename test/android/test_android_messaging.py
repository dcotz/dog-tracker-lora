"""Live channel 1 broadcasts between a handheld and the home station."""
import unittest

from test.shared.messaging_steps import MessagingSteps
from test.utilities.android.device import AndroidDevice


class AndroidMessagingTests(MessagingSteps, unittest.TestCase):
    platform = "android"
    device_factory = AndroidDevice
