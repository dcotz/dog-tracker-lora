"""Live channel 1 broadcasts between a handheld and the home station."""
import unittest

from test.shared.messaging_steps import MessagingSteps
from test.utilities.ios.device import IOSDevice


class IOSMessagingTests(MessagingSteps, unittest.TestCase):
    platform = "ios"
    device_factory = IOSDevice
