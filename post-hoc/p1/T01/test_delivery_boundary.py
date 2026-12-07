"""T01-R01 boundary from the frozen 09-T01-I-A test."""

import unittest

from solution import quote


class EqualToPickup:
    def __eq__(self, other):
        return other == "pickup"


class DeliveryTypeBoundary(unittest.TestCase):
    def test_r01_non_string_equal_to_pickup(self):
        with self.assertRaises(ValueError) as raised:
            quote("10", "0", EqualToPickup())
        self.assertEqual(raised.exception.args, ("delivery",))
