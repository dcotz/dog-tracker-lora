"""Run the shared receiver workflow against both configured physical devices."""
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_SCRIPT = ROOT / "test" / "run_receiver_workflow.py"


class MobileReceiverHardwareTests(unittest.TestCase):
    """Exercise the same receiver workflow on real iOS and Android hardware."""

    def test_receiver_workflow_completes_on_both_platforms(self) -> None:
        """Run iOS and Android sequentially; this test requires both devices."""
        subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "--platform", "both"],
            cwd=ROOT,
            check=True,
        )


if __name__ == "__main__":
    unittest.main()
