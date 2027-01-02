"""Real-hardware Show on Map workflow."""
import unittest

from test.shared.disable_node_steps import DisableNodeSteps
from test.utilities.ios.device import IOSDevice


class IOSDisableNodeTests(DisableNodeSteps, unittest.TestCase):
    """Hide profiles one at a time and restore their map markers.

    Run the whole class. The ordered steps live in test/shared/disable_node_steps.py.
    """

    platform = "ios"
    device_factory = IOSDevice
