"""Real-hardware Show on Map workflow."""
import unittest

from test.shared.disable_node_steps import DisableNodeSteps
from test.utilities.ios.device import IOSDevice


class IOSDisableNodeTests(DisableNodeSteps, unittest.TestCase):
    platform = "ios"
    device_factory = IOSDevice
