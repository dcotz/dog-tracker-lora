"""Per-phase real-hardware receiver workflow tests for iOS."""
import unittest

from test.shared.receiver_workflow_steps import ReceiverWorkflowSteps
from test.utilities.ios.device import IOSDevice


class IOSReceiverWorkflowTests(ReceiverWorkflowSteps, unittest.TestCase):
    platform = "ios"
    device_factory = IOSDevice
