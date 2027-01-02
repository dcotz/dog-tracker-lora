import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_SCRIPT = ROOT / "test" / "utilities" / "ios" / "run_receiver_workflow.py"


class IOSReceiverWorkflowTests(unittest.TestCase):
    """Run the receiver workflow as a real-iPhone integration test."""

    def test_receiver_workflow_completes_on_configured_iphone(self) -> None:
        """Build/install if needed, launch, handle receiver state, visit Map, disconnect, close."""
        # Keep child output visible so the workflow's timestamped phase logs reach VS Code.
        subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT)],
            cwd=ROOT,
            check=True,
        )


if __name__ == "__main__":
    unittest.main()
