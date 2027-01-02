"""Run the shared receiver workflow against selected physical devices."""
import subprocess
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_SCRIPT = ROOT / "test" / "run_receiver_workflow.py"


class MobileReceiverHardwareTests(unittest.TestCase):
    """Run the same real-hardware workflow independently on each platform."""

    def run_platform(self, platform: str) -> None:
        subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "--platform", platform],
            cwd=ROOT,
            check=True,
        )

    def test_android_receiver_workflow(self) -> None:
        """Run the shared scenario on the configured physical Android device."""
        self.run_platform("android")

    def test_ios_receiver_workflow(self) -> None:
        """Run the shared scenario on the configured physical iPhone."""
        self.run_platform("ios")


if __name__ == "__main__":
    unittest.main()
