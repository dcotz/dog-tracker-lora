"""Live channel 1 broadcasts between a handheld and the home station."""
import unittest

from test.shared.messaging_steps import MessagingSteps
from test.utilities.ios.device import IOSDevice


class IOSMessagingTests(MessagingSteps, unittest.TestCase):
    """Send two real channel broadcasts using the handheld and home station.

    Run the whole class. The ordered steps live in test/shared/messaging_steps.py.
    """

    platform = "ios"
    device_factory = IOSDevice
