import unittest
from decimal import Decimal

from solution import quote


class QuoteTests(unittest.TestCase):
    def test_r01_invalid_amount_and_percentage_format(self):
        invalid_values = (
            None, 10, 10.0, Decimal("10"), b"10", "", " 10", "10 ",
            "10\n", "+10", "-0", "1e1", ".5", "10.", "10.001",
            "000000010", "1,000", "１２", "1.٢",
        )
        for value in invalid_values:
            for field, args in (
                ("subtotal", (value, "10", "pickup")),
                ("discount_percent", ("10", value, "pickup")),
            ):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError) as raised:
                        quote(*args)
                    self.assertEqual(raised.exception.args, (field,))

    def test_r01_discount_percent_bounds(self):
        for rate, expected_discount in (("0", "0.00"), ("100.00", "10.00")):
            with self.subTest(rate=rate):
                self.assertEqual(quote("10", rate, "pickup")["discount"], expected_discount)

        for rate in ("100.01", "101"):
            with self.subTest(rate=rate):
                with self.assertRaises(ValueError) as raised:
                    quote("10", rate, "pickup")
                self.assertEqual(raised.exception.args, ("discount_percent",))

    def test_r01_invalid_delivery(self):
        class EqualToPickup:
            def __eq__(self, other):
                return other == "pickup"

        for delivery in (None, 0, b"ship", "", "Pickup", " ship", "ship ", "ship\n", EqualToPickup()):
            with self.subTest(delivery=delivery):
                with self.assertRaises(ValueError) as raised:
                    quote("10", "0", delivery)
                self.assertEqual(raised.exception.args, ("delivery",))

    def test_r01_validation_order(self):
        cases = (
            (("bad", "bad", "bad"), "subtotal"),
            (("bad", "0", "bad"), "subtotal"),
            (("10", "bad", "bad"), "discount_percent"),
            (("10", "100.01", "bad"), "discount_percent"),
        )
        for args, first_invalid in cases:
            with self.subTest(args=args):
                with self.assertRaises(ValueError) as raised:
                    quote(*args)
                self.assertEqual(raised.exception.args, (first_invalid,))

    def test_r02_discount_rounding_and_net(self):
        cases = (
            ("1", "0.49", "0.00", "1.00"),
            ("1", "0.50", "0.01", "0.99"),
            ("1", "0.51", "0.01", "0.99"),
            ("0.05", "50", "0.03", "0.02"),
            ("123.45", "12.34", "15.23", "108.22"),
        )
        for subtotal, rate, discount, net in cases:
            with self.subTest(subtotal=subtotal, rate=rate):
                result = quote(subtotal, rate, "pickup")
                self.assertEqual((result["discount"], result["net"]), (discount, net))

    def test_r03_shipping_threshold_uses_net(self):
        cases = (
            ("55.54", "10", "ship", "49.99", "5.00"),
            ("62.50", "20", "ship", "50.00", "0.00"),
            ("62.51", "20", "ship", "50.01", "0.00"),
            ("55.54", "10", "pickup", "49.99", "0.00"),
            ("50", "100", "ship", "0.00", "5.00"),
        )
        for subtotal, rate, delivery, net, shipping in cases:
            with self.subTest(subtotal=subtotal, rate=rate, delivery=delivery):
                result = quote(subtotal, rate, delivery)
                self.assertEqual((result["net"], result["shipping"]), (net, shipping))

    def test_r04_service_fee_rounding(self):
        for subtotal, fee in (("0.19", "0.00"), ("0.20", "0.01"), ("0.21", "0.01"), ("1", "0.03")):
            with self.subTest(subtotal=subtotal):
                self.assertEqual(quote(subtotal, "0", "pickup")["service_fee"], fee)

    def test_r04_service_fee_uses_net_without_shipping(self):
        for delivery in ("pickup", "ship"):
            with self.subTest(delivery=delivery):
                self.assertEqual(quote("40", "50", delivery)["service_fee"], "0.50")
        self.assertEqual(quote("40", "100", "ship")["service_fee"], "0.00")

    def test_r05_total_and_output_format(self):
        cases = (
            (("00000040.0", "00000012.50", "ship"), {
                "subtotal": "40.00", "discount": "5.00", "net": "35.00",
                "shipping": "5.00", "service_fee": "0.88", "total": "40.88",
            }),
            (("99999999.99", "0", "pickup"), {
                "subtotal": "99999999.99", "discount": "0.00", "net": "99999999.99",
                "shipping": "0.00", "service_fee": "2500000.00", "total": "102499999.99",
            }),
            (("0", "100", "pickup"), {
                "subtotal": "0.00", "discount": "0.00", "net": "0.00",
                "shipping": "0.00", "service_fee": "0.00", "total": "0.00",
            }),
        )
        for args, expected in cases:
            with self.subTest(args=args):
                self.assertDictEqual(quote(*args), expected)


if __name__ == "__main__":
    unittest.main()
