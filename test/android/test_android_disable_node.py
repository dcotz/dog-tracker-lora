"""Real-hardware Show on Map workflow."""
import unittest

from test.shared.disable_node_steps import DisableNodeSteps
from test.utilities.android.device import AndroidDevice


class AndroidDisableNodeTests(DisableNodeSteps, unittest.TestCase):
    platform = "android"
    device_factory = AndroidDevice
