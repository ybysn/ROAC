import unittest
from decimal import Decimal

from solution import quote


class QuoteTests(unittest.TestCase):
    def assert_invalid(self, parameter, subtotal, discount_percent, delivery):
        with self.assertRaises(ValueError) as raised:
            quote(subtotal, discount_percent, delivery)
        self.assertEqual(raised.exception.args, (parameter,))

    def test_r01_invalid_numeric_inputs(self):
        invalid_values = (
            "", " 1", "1 ", "1\n", "\t1", "+1", "-0", "1e1",
            ".5", "1.", "1.234", "000000001", "1_000", "1,000",
            "١", "１", "1.٢", b"1", None, True, 1, 1.0, Decimal("1"),
        )
        for value in invalid_values:
            with self.subTest(parameter="subtotal", value=value):
                self.assert_invalid("subtotal", value, "10", "pickup")
            with self.subTest(parameter="discount_percent", value=value):
                self.assert_invalid("discount_percent", "20", value, "pickup")

    def test_r01_discount_range(self):
        for value in ("100.01", "101", "99999999"):
            with self.subTest(value=value):
                self.assert_invalid("discount_percent", "10", value, "pickup")

    def test_r01_invalid_delivery(self):
        for value in ("", "SHIP", "Pickup", " ship", "ship\n", "pickup ",
                      "delivery", b"ship", None, 1):
            with self.subTest(value=value):
                self.assert_invalid("delivery", "10", "0", value)

    def test_r01_validation_order(self):
        cases = (
            ("subtotal", "invalid", "101", "invalid"),
            ("subtotal", "invalid", "101", "pickup"),
            ("subtotal", "invalid", "0", "invalid"),
            ("discount_percent", "10", "invalid", "invalid"),
            ("discount_percent", "10", "100.01", "invalid"),
        )
        for parameter, subtotal, discount_percent, delivery in cases:
            with self.subTest(subtotal=subtotal, discount_percent=discount_percent,
                              delivery=delivery):
                self.assert_invalid(parameter, subtotal, discount_percent, delivery)

    def test_r02_discount_rounding_and_net(self):
        cases = (
            ("0.49", "1", "0.00", "0.49"),
            ("0.50", "1", "0.01", "0.49"),
            ("0.51", "1", "0.01", "0.50"),
            ("0.29", "50", "0.15", "0.14"),
            ("12.34", "12.5", "1.54", "10.80"),
            ("99999999.99", "99.99", "99989999.99", "10000.00"),
            ("23.45", "00000000.00", "0.00", "23.45"),
            ("23.45", "00000100.00", "23.45", "0.00"),
        )
        for subtotal, rate, discount, net in cases:
            with self.subTest(subtotal=subtotal, rate=rate):
                result = quote(subtotal, rate, "pickup")
                self.assertEqual(result["discount"], discount)
                self.assertEqual(result["net"], net)

    def test_r03_shipping_uses_rounded_net(self):
        cases = (
            ("99.98", "50", "ship", "5.00"),
            ("100", "50", "ship", "0.00"),
            ("100.02", "50", "ship", "0.00"),
            ("50.01", "0.02", "ship", "0.00"),
            ("0", "0", "ship", "5.00"),
            ("99.98", "50", "pickup", "0.00"),
        )
        for subtotal, rate, delivery, shipping in cases:
            with self.subTest(subtotal=subtotal, rate=rate, delivery=delivery):
                self.assertEqual(quote(subtotal, rate, delivery)["shipping"], shipping)

    def test_r04_service_fee_rounding_and_base(self):
        cases = (
            ("0.19", "0", "pickup", "0.00"),
            ("0.20", "0", "pickup", "0.01"),
            ("0.21", "0", "pickup", "0.01"),
            ("1.00", "0", "pickup", "0.03"),
            ("80.00", "50", "pickup", "1.00"),
            ("80.00", "50", "ship", "1.00"),
            ("0.20", "2", "pickup", "0.01"),
            ("20", "100", "ship", "0.00"),
        )
        for subtotal, rate, delivery, fee in cases:
            with self.subTest(subtotal=subtotal, rate=rate, delivery=delivery):
                self.assertEqual(quote(subtotal, rate, delivery)["service_fee"], fee)

    def test_r05_total_and_output_format(self):
        cases = (
            ("00000042.5", "10", "ship", {
                "subtotal": "42.50", "discount": "4.25", "net": "38.25",
                "shipping": "5.00", "service_fee": "0.96", "total": "44.21",
            }),
            ("0.50", "1", "ship", {
                "subtotal": "0.50", "discount": "0.01", "net": "0.49",
                "shipping": "5.00", "service_fee": "0.01", "total": "5.50",
            }),
            ("99999999.99", "0", "pickup", {
                "subtotal": "99999999.99", "discount": "0.00", "net": "99999999.99",
                "shipping": "0.00", "service_fee": "2500000.00", "total": "102499999.99",
            }),
            ("10", "100", "pickup", {
                "subtotal": "10.00", "discount": "10.00", "net": "0.00",
                "shipping": "0.00", "service_fee": "0.00", "total": "0.00",
            }),
            ("0", "0", "pickup", {
                "subtotal": "0.00", "discount": "0.00", "net": "0.00",
                "shipping": "0.00", "service_fee": "0.00", "total": "0.00",
            }),
        )
        for subtotal, rate, delivery, expected in cases:
            with self.subTest(subtotal=subtotal, rate=rate, delivery=delivery):
                result = quote(subtotal, rate, delivery)
                self.assertIsInstance(result, dict)
                self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
