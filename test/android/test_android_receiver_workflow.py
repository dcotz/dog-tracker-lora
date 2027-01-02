"""Per-phase real-hardware receiver workflow tests for Android."""
import unittest

from test.shared.receiver_workflow_steps import ReceiverWorkflowSteps
from test.utilities.android.device import AndroidDevice


class AndroidReceiverWorkflowTests(ReceiverWorkflowSteps, unittest.TestCase):
    """Keep the same receiver connected while the Map tab is open.

    Run the whole class. The ordered steps live in test/shared/receiver_workflow_steps.py.
    """

    platform = "android"
    device_factory = AndroidDevice
