import json
import tempfile
import unittest
from pathlib import Path

from ..utilities.ios.run_receiver_workflow import (
    load_parameters,
    receiver_matches,
    resolve_parameters,
)


class ReceiverMatchTests(unittest.TestCase):
    """Test receiver matching and private-config/CLI parameter handling."""

    def test_matches_receiver_name_without_case_sensitivity(self) -> None:
        """Match a receiver name regardless of capitalization."""
        self.assertTrue(receiver_matches({"receiverName": "Handheld"}, "handheld"))

    def test_matches_bluetooth_uuid_without_case_sensitivity(self) -> None:
        """Match a Bluetooth receiver ID regardless of capitalization."""
        self.assertTrue(receiver_matches({"receiverID": "ABCD-1234"}, "abcd-1234"))

    def test_rejects_a_different_receiver(self) -> None:
        """Reject a connected receiver that does not match the requested one."""
        self.assertFalse(receiver_matches({"receiverName": "Handheld"}, "Other receiver"))

    def test_reads_parameters_and_accepts_cli_overrides(self) -> None:
        """Load parameters from JSON and prefer a CLI device override."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "setup-parameters.json"
            path.write_text(
                json.dumps({"iphone_id": "phone", "android_id": "tablet", "receiver_id": "Bea"}),
                encoding="utf-8",
            )
            parameters = load_parameters(path)

        self.assertEqual(
            resolve_parameters(parameters, "override-phone", None),
            ("override-phone", "Bea"),
        )


if __name__ == "__main__":
    unittest.main()
