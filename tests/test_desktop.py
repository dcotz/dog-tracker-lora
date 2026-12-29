"""Exercise the formatter shared by Log and Monitor without starting Qt."""

import unittest

from apps.desktop.shared.packet_format import clean, sender_info


class PacketLabels(unittest.TestCase):
    def test_resolve_sender_by_id(self):
        directory = {"!20000001": "A", "!20000002": "B"}
        self.assertEqual(sender_info({"from": 0x20000002}, directory), ("!20000002", "B"))

    def test_one_console_line(self):
        self.assertEqual(clean("first\nsecond"), "first second")
