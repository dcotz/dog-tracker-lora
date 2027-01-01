import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_SCRIPT = ROOT / "test" / "utilities" / "android" / "run_receiver_workflow.py"


class AndroidReceiverWorkflowTests(unittest.TestCase):
    """Run the receiver workflow as a real-Android integration test."""

    def test_receiver_workflow_completes_on_configured_android(self) -> None:
        """Build/install if needed, launch, handle receiver state, visit Map, disconnect, close."""
        # Keep child output visible so the workflow's timestamped phase logs reach VS Code.
        subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT)],
            cwd=ROOT,
            check=True,
        )


if __name__ == "__main__":
    unittest.main()
