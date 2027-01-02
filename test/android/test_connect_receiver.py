import io
import unittest
from test.utilities.android import device as receiver
from unittest.mock import patch

from test.utilities.android.device import choose_receiver


class ChooseReceiverTests(unittest.TestCase):
    """Test receiver selection prompts without scanning or connecting to hardware."""

    def setUp(self) -> None:
        """Provide two choices so selection and invalid input can be exercised."""
        self.devices = [
            {"id": "receiver-1", "name": "First receiver"},
            {"id": "receiver-2", "name": "Second receiver"},
        ]

    @patch("builtins.input", side_effect=["not a number", "3", "2"])
    def test_prompts_again_until_a_valid_choice(self, _input: object) -> None:
        """Keep prompting after invalid input, then return the selected receiver."""
        self.assertEqual(choose_receiver(self.devices), self.devices[1])

    @patch("builtins.input", return_value="q")
    def test_can_cancel_without_connecting(self, _input: object) -> None:
        """Return no selection when the user cancels."""
        self.assertIsNone(choose_receiver(self.devices))


class LocalOutputTests(unittest.TestCase):
    def exercise(self, interactive, redirected=False):
        devices = [dict(name="Example", id=f"02:00:00:00:00:0{i}") for i in (1, 2)]
        output = io.StringIO()
        with patch("sys.stdin.isatty", return_value=interactive), patch("sys.stdout", output), \
                patch.object(output, "isatty", return_value=not redirected), \
                patch("builtins.input", return_value="2"), patch("sys.argv", ["check_receiver_connection.py"]), \
                patch.object(receiver.AndroidDevice, "__init__", return_value=None), \
                patch.object(receiver.AndroidDevice, "running", return_value=True), \
                patch.object(receiver.AndroidDevice, "status") as status:
            status.return_value = dict(
                connected=True, receiverName="Example", receiverID=devices[1]["id"])
            self.assertEqual(receiver.cli("check"), 0)
            self.assertEqual(receiver.choose_receiver(devices), devices[1])
        return output.getvalue()

    def test_interactive_status_and_duplicate_names_show_full_addresses(self):
        self.assertEqual(self.exercise(True).splitlines(), [
            "Connected to Example (02:00:00:00:00:02).",
            "1. Example (02:00:00:00:00:01)",
            "2. Example (02:00:00:00:00:02)",
        ])

    def test_unattended_and_redirected_output_omit_identities(self):
        for output in (self.exercise(False), self.exercise(True, redirected=True)):
            self.assertEqual(output.splitlines(), ["Connected.", "1. Receiver 1", "2. Receiver 2"])


if __name__ == "__main__":
    unittest.main()
