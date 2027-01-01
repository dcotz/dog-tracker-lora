import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_SCRIPT = ROOT / "test" / "utilities" / "ios" / "run_receiver_workflow.py"


class IOSReceiverWorkflowTests(unittest.TestCase):
    def test_receiver_workflow_completes_on_configured_iphone(self) -> None:
        subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT)],
            cwd=ROOT,
            check=True,
        )


if __name__ == "__main__":
    unittest.main()
