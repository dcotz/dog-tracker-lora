"""Per-phase real-hardware receiver workflow tests for iOS."""
import unittest

from test.shared.receiver_workflow_steps import ReceiverWorkflowSteps
from test.utilities.ios.device import IOSDevice


class IOSReceiverWorkflowTests(ReceiverWorkflowSteps, unittest.TestCase):
    """Keep the same receiver connected while the Map tab is open.

    Run the whole class. The ordered steps live in test/shared/receiver_workflow_steps.py.
    """

    platform = "ios"
    device_factory = IOSDevice
