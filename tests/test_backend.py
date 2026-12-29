"""Smoke checks for the dashboard's latest position selection."""

import unittest

from backend.tracking_service.state import newer


class PositionOrdering(unittest.TestCase):
    def setUp(self):
        self.old = dict(id=11, fix=100, source=100, rx=110, imported=120)

    def test_replayed_packet(self):
        self.assertFalse(newer(self.old, dict(self.old, rx=130, imported=140)))

    def test_undated_replacement(self):
        incoming = dict(id=12, fix=None, source=None, rx=None, imported=140)
        self.assertFalse(newer(self.old, incoming))

    def test_new_fix(self):
        self.assertTrue(newer(self.old, dict(self.old, id=12, fix=130, source=130, rx=140, imported=150)))
