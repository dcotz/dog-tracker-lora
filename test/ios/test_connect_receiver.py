import unittest
from unittest.mock import patch

from ..utilities.ios.connect_receiver import choose_receiver


class ChooseReceiverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.devices = [
            {"id": "receiver-1", "name": "First receiver"},
            {"id": "receiver-2", "name": "Second receiver"},
        ]

    @patch("builtins.input", side_effect=["not a number", "3", "2"])
    def test_prompts_again_until_a_valid_choice(self, _input: object) -> None:
        self.assertEqual(choose_receiver(self.devices), self.devices[1])

    @patch("builtins.input", return_value="q")
    def test_can_cancel_without_connecting(self, _input: object) -> None:
        self.assertIsNone(choose_receiver(self.devices))


if __name__ == "__main__":
    unittest.main()
