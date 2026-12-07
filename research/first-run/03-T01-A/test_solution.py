import unittest
from decimal import Decimal

from solution import quote


class QuoteTests(unittest.TestCase):
    def test_r01_valid_amounts_and_discount_bounds(self):
        cases = (
            ("0", "0", "0.00", "0.00"),
            ("00000001.2", "00000000.01", "1.20", "0.00"),
            ("1.20", "00000100.00", "1.20", "1.20"),
            ("99999999.99", "0", "99999999.99", "0.00"),
        )
        for subtotal, percent, expected_subtotal, expected_discount in cases:
            with self.subTest(subtotal=subtotal, discount_percent=percent):
                result = quote(subtotal, percent, "pickup")
                self.assertEqual(result["subtotal"], expected_subtotal)
                self.assertEqual(result["discount"], expected_discount)

    def test_r01_invalid_numeric_input(self):
        invalid_values = (
            "", " 1", "1 ", "\t1", "1\n", "+1", "-0", "1e0", "1,000",
            ".5", "1.", "1.234", "000000001", "1_0", "１", "1.٢",
            1, 1.0, Decimal("1"), True, None, b"1",
        )
        for value in invalid_values:
            with self.subTest(parameter="subtotal", value=value):
                with self.assertRaises(ValueError) as error:
                    quote(value, "0", "pickup")
                self.assertEqual(error.exception.args, ("subtotal",))

            with self.subTest(parameter="discount_percent", value=value):
                with self.assertRaises(ValueError) as error:
                    quote("1", value, "pickup")
                self.assertEqual(error.exception.args, ("discount_percent",))

        for value in ("100.01", "101"):
            with self.subTest(parameter="discount_percent", value=value):
                with self.assertRaises(ValueError) as error:
                    quote("1", value, "pickup")
                self.assertEqual(error.exception.args, ("discount_percent",))

    def test_r01_invalid_delivery(self):
        for delivery in ("", "Ship", "PICKUP", " ship", "pickup\n", "other", b"ship", None, 1):
            with self.subTest(delivery=delivery):
                with self.assertRaises(ValueError) as error:
                    quote("1", "0", delivery)
                self.assertEqual(error.exception.args, ("delivery",))

    def test_r01_validation_order(self):
        cases = (
            ("bad", "bad", "bad", "subtotal"),
            ("bad", "101", "pickup", "subtotal"),
            ("bad", "0", "bad", "subtotal"),
            ("1", "bad", "bad", "discount_percent"),
            ("1", "100.01", "bad", "discount_percent"),
        )
        for subtotal, percent, delivery, expected_error in cases:
            with self.subTest(subtotal=subtotal, discount_percent=percent, delivery=delivery):
                with self.assertRaises(ValueError) as error:
                    quote(subtotal, percent, delivery)
                self.assertEqual(error.exception.args, (expected_error,))

    def test_r02_discount_rounding_and_net(self):
        cases = (
            ("0.04", "10", "0.00", "0.04"),
            ("0.05", "10", "0.01", "0.04"),
            ("0.06", "10", "0.01", "0.05"),
            ("10.00", "12.34", "1.23", "8.77"),
            ("3.33", "100", "3.33", "0.00"),
        )
        for subtotal, percent, expected_discount, expected_net in cases:
            with self.subTest(subtotal=subtotal, discount_percent=percent):
                result = quote(subtotal, percent, "pickup")
                self.assertEqual(result["discount"], expected_discount)
                self.assertEqual(result["net"], expected_net)

    def test_r03_shipping_threshold_uses_discounted_net(self):
        cases = (
            ("50.00", "0.01", "ship", "5.00"),
            ("100.00", "50.01", "ship", "5.00"),
            ("100.00", "50.00", "ship", "0.00"),
            ("100.00", "49.99", "ship", "0.00"),
            ("100.00", "100", "ship", "5.00"),
            ("1.00", "0", "pickup", "0.00"),
        )
        for subtotal, percent, delivery, expected_shipping in cases:
            with self.subTest(subtotal=subtotal, discount_percent=percent, delivery=delivery):
                self.assertEqual(quote(subtotal, percent, delivery)["shipping"], expected_shipping)

    def test_r04_service_fee_rounding_and_base(self):
        cases = (
            ("0.19", "0", "pickup", "0.00"),
            ("0.20", "0", "pickup", "0.01"),
            ("0.21", "0", "pickup", "0.01"),
            ("1.00", "0", "pickup", "0.03"),
            ("1.00", "80", "ship", "0.01"),
            ("1.00", "100", "ship", "0.00"),
        )
        for subtotal, percent, delivery, expected_fee in cases:
            with self.subTest(subtotal=subtotal, discount_percent=percent, delivery=delivery):
                self.assertEqual(quote(subtotal, percent, delivery)["service_fee"], expected_fee)

    def test_r05_total_and_output_format(self):
        for subtotal, percent, delivery, expected in (
            ("000055.5", "12.50", "ship", {
                "subtotal": "55.50",
                "discount": "6.94",
                "net": "48.56",
                "shipping": "5.00",
                "service_fee": "1.21",
                "total": "54.77",
            }),
            ("99999999.99", "0", "pickup", {
                "subtotal": "99999999.99",
                "discount": "0.00",
                "net": "99999999.99",
                "shipping": "0.00",
                "service_fee": "2500000.00",
                "total": "102499999.99",
            }),
        ):
            with self.subTest(subtotal=subtotal, discount_percent=percent, delivery=delivery):
                self.assertDictEqual(quote(subtotal, percent, delivery), expected)
