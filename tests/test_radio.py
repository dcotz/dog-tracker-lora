"""Smoke checks for the shared decoder without connecting to a receiver."""

import unittest

from radio.readings import coordinates


class Coordinates(unittest.TestCase):
    def test_scaled_equator_position(self):
        self.assertEqual(coordinates({"latitudeI": 0, "longitudeI": 10000000}), (0, 1))

    def test_reject_unset_position(self):
        self.assertIsNone(coordinates({"latitude": 0, "longitude": 0}))
