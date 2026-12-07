import unittest
from decimal import Decimal

from solution import quote


class QuoteTests(unittest.TestCase):
    def test_r01_invalid_subtotal(self):
        invalid_values = (
            None, 12, 12.5, Decimal("12.50"), b"12.50", True,
            "", "123456789", "000000000", "1.234", ".5", "1.",
            " 1", "1 ", "1\n", "+1", "-0", "1e2", "1,000", "１２", "1.٢",
        )
        for subtotal in invalid_values:
            with self.subTest(subtotal=subtotal):
                with self.assertRaises(ValueError) as error:
                    quote(subtotal, "0", "pickup")
                self.assertEqual(error.exception.args, ("subtotal",))

    def test_r01_invalid_discount_percent(self):
        invalid_values = (
            None, 10, 10.5, Decimal("10.50"), b"10", False,
            "", "000000000", "1.234", ".5", "1.", " 1", "1 ", "1\n",
            "+1", "-0.01", "1e1", "1,0", "١٢", "1.２", "100.01", "101",
        )
        for discount_percent in invalid_values:
            with self.subTest(discount_percent=discount_percent):
                with self.assertRaises(ValueError) as error:
                    quote("12.50", discount_percent, "pickup")
                self.assertEqual(error.exception.args, ("discount_percent",))

    def test_r01_invalid_delivery(self):
        for delivery in (None, 0, b"ship", ["ship"], "", "PICKUP", "Ship",
                         " ship", "pickup ", "ship\n", "delivery"):
            with self.subTest(delivery=delivery):
                with self.assertRaises(ValueError) as error:
                    quote("12.50", "0", delivery)
                self.assertEqual(error.exception.args, ("delivery",))

    def test_r01_validation_order(self):
        cases = (
            (("bad", "bad", "bad"), "subtotal"),
            (("bad", "0", "bad"), "subtotal"),
            (("12.50", "bad", "bad"), "discount_percent"),
        )
        for args, field in cases:
            with self.subTest(args=args):
                with self.assertRaises(ValueError) as error:
                    quote(*args)
                self.assertEqual(error.exception.args, (field,))

    def test_r01_valid_input_boundaries(self):
        cases = (
            ("0", "0", "0.00", "0.00"),
            ("00000001.2", "00000000.00", "1.20", "0.00"),
            ("99999999.99", "00000100.00", "99999999.99", "99999999.99"),
        )
        for subtotal, percent, expected_subtotal, expected_discount in cases:
            with self.subTest(subtotal=subtotal, percent=percent):
                result = quote(subtotal, percent, "pickup")
                self.assertEqual(result["subtotal"], expected_subtotal)
                self.assertEqual(result["discount"], expected_discount)

    def test_r02_discount_rounding_and_net(self):
        cases = (
            ("0.49", "1", "0.00", "0.49"),
            ("0.50", "1", "0.01", "0.49"),
            ("0.51", "1", "0.01", "0.50"),
            ("19.99", "12.34", "2.47", "17.52"),
            ("12.34", "100", "12.34", "0.00"),
        )
        for subtotal, percent, discount, net in cases:
            with self.subTest(subtotal=subtotal, percent=percent):
                result = quote(subtotal, percent, "pickup")
                self.assertEqual((result["discount"], result["net"]), (discount, net))

    def test_r03_shipping_uses_discounted_net(self):
        cases = (
            ("100", "50.01", "ship", "5.00"),  # net = 49.99
            ("100", "50.00", "ship", "0.00"),  # net = 50.00
            ("100", "49.99", "ship", "0.00"),  # net = 50.01
            ("100", "50.01", "pickup", "0.00"),
            ("50.01", "0.02", "ship", "0.00"),  # net = 50.00 after discount rounding
        )
        for subtotal, percent, delivery, shipping in cases:
            with self.subTest(subtotal=subtotal, percent=percent, delivery=delivery):
                self.assertEqual(quote(subtotal, percent, delivery)["shipping"], shipping)

    def test_r04_service_fee_rounding(self):
        cases = (
            ("0.19", "0", "0.00"),
            ("0.20", "0", "0.01"),
            ("0.21", "0", "0.01"),
            ("0.21", "5", "0.01"),  # net = 0.20 after discount rounding
        )
        for subtotal, percent, expected_fee in cases:
            with self.subTest(subtotal=subtotal, percent=percent):
                self.assertEqual(quote(subtotal, percent, "pickup")["service_fee"],
                                 expected_fee)

    def test_r04_service_fee_uses_net_and_excludes_shipping(self):
        for delivery in ("pickup", "ship"):
            with self.subTest(delivery=delivery):
                self.assertEqual(quote("20", "25", delivery)["service_fee"], "0.38")

    def test_r05_total_and_exact_output(self):
        cases = (
            (("00020.0", "25", "ship"), {
                "subtotal": "20.00", "discount": "5.00", "net": "15.00",
                "shipping": "5.00", "service_fee": "0.38", "total": "20.38",
            }),
            (("12.34", "100", "ship"), {
                "subtotal": "12.34", "discount": "12.34", "net": "0.00",
                "shipping": "5.00", "service_fee": "0.00", "total": "5.00",
            }),
            (("99999999.99", "0", "pickup"), {
                "subtotal": "99999999.99", "discount": "0.00", "net": "99999999.99",
                "shipping": "0.00", "service_fee": "2500000.00", "total": "102499999.99",
            }),
        )
        for args, expected in cases:
            with self.subTest(args=args):
                result = quote(*args)
                self.assertIsInstance(result, dict)
                self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
