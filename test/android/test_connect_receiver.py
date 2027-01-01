import unittest
from unittest.mock import patch

from test.utilities.android.connect_receiver import choose_receiver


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


if __name__ == "__main__":
    unittest.main()
