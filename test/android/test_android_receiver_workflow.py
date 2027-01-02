"""Per-phase real-hardware receiver workflow tests for Android."""
import unittest

from test.shared.receiver_workflow_steps import ReceiverWorkflowSteps
from test.utilities.android.device import AndroidDevice


class AndroidReceiverWorkflowTests(ReceiverWorkflowSteps, unittest.TestCase):
    platform = "android"
    device_factory = AndroidDevice
