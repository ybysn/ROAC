import unittest
from decimal import Decimal

from solution import quote


class QuoteTests(unittest.TestCase):
    def test_r01_invalid_input(self):
        invalid_amounts = (
            None,
            False,
            10,
            10.0,
            Decimal("10"),
            b"10",
            "",
            " 10",
            "10 ",
            "10\n",
            "+10",
            "-0",
            "1e1",
            "1_0",
            "1,000",
            ".5",
            "5.",
            "5.001",
            "000000000",
            "１２",
            "1.٢",
        )
        for field, index in (("subtotal", 0), ("discount_percent", 1)):
            for value in invalid_amounts:
                with self.subTest(field=field, value=value):
                    args = ["10", "5", "pickup"]
                    args[index] = value
                    with self.assertRaises(ValueError) as error:
                        quote(*args)
                    self.assertEqual(error.exception.args, (field,))

        for value in ("100.01", "101"):
            with self.subTest(field="discount_percent", value=value):
                with self.assertRaises(ValueError) as error:
                    quote("10", value, "pickup")
                self.assertEqual(error.exception.args, ("discount_percent",))

        for value in ("", "Pickup", "SHIP", "ship ", "pickup\n", b"ship", None, 1):
            with self.subTest(field="delivery", value=value):
                with self.assertRaises(ValueError) as error:
                    quote("10", "5", value)
                self.assertEqual(error.exception.args, ("delivery",))

    def test_r01_validation_order(self):
        cases = (
            (("bad", "bad", "bad"), "subtotal"),
            (("bad", "0", "bad"), "subtotal"),
            (("10", "100.01", "bad"), "discount_percent"),
        )
        for args, field in cases:
            with self.subTest(args=args):
                with self.assertRaises(ValueError) as error:
                    quote(*args)
                self.assertEqual(error.exception.args, (field,))

    def test_r01_valid_amounts_and_discount_endpoints(self):
        cases = (
            ("0", "0", "0.00", "0.00", "0.00"),
            ("00000001.2", "00000000.00", "1.20", "0.00", "1.20"),
            ("99999999.99", "00000100.00", "99999999.99", "99999999.99", "0.00"),
        )
        for subtotal, percent, expected_subtotal, discount, net in cases:
            with self.subTest(subtotal=subtotal, percent=percent):
                result = quote(subtotal, percent, "pickup")
                self.assertEqual(result["subtotal"], expected_subtotal)
                self.assertEqual(result["discount"], discount)
                self.assertEqual(result["net"], net)

    def test_r02_discount_rounding_and_net(self):
        cases = (
            ("1.00", "0.49", "0.00", "1.00"),
            ("1.00", "0.50", "0.01", "0.99"),
            ("1.00", "0.51", "0.01", "0.99"),
            ("0.05", "10", "0.01", "0.04"),
            ("19.99", "12.34", "2.47", "17.52"),
        )
        for subtotal, percent, discount, net in cases:
            with self.subTest(subtotal=subtotal, percent=percent):
                result = quote(subtotal, percent, "pickup")
                self.assertEqual(result["discount"], discount)
                self.assertEqual(result["net"], net)

    def test_r03_shipping_uses_net_and_includes_threshold(self):
        cases = (
            ("55.55", "10", "49.99", "5.00"),
            ("55.56", "10", "50.00", "0.00"),
            ("50.01", "0.02", "50.00", "0.00"),
            ("55.57", "10", "50.01", "0.00"),
            ("50.00", "100", "0.00", "5.00"),
        )
        for subtotal, percent, net, shipping in cases:
            with self.subTest(subtotal=subtotal, percent=percent):
                result = quote(subtotal, percent, "ship")
                self.assertEqual(result["net"], net)
                self.assertEqual(result["shipping"], shipping)

    def test_r03_pickup_is_free_below_threshold(self):
        self.assertEqual(quote("49.99", "0", "pickup")["shipping"], "0.00")

    def test_r04_service_fee_rounding(self):
        cases = (
            ("0.19", "0", "0.00"),
            ("0.20", "0", "0.01"),
            ("0.21", "0", "0.01"),
            ("1.00", "0", "0.03"),
            ("1.00", "0.49", "0.03"),
        )
        for subtotal, percent, fee in cases:
            with self.subTest(subtotal=subtotal, percent=percent):
                self.assertEqual(quote(subtotal, percent, "pickup")["service_fee"], fee)

    def test_r04_service_fee_excludes_shipping_and_discount(self):
        for delivery, shipping in (("pickup", "0.00"), ("ship", "5.00")):
            with self.subTest(delivery=delivery):
                result = quote("10", "20", delivery)
                self.assertEqual(result["net"], "8.00")
                self.assertEqual(result["shipping"], shipping)
                self.assertEqual(result["service_fee"], "0.20")

    def test_r05_total_and_exact_output(self):
        cases = (
            (
                ("00001.0", "0.50", "ship"),
                {
                    "subtotal": "1.00",
                    "discount": "0.01",
                    "net": "0.99",
                    "shipping": "5.00",
                    "service_fee": "0.02",
                    "total": "6.01",
                },
            ),
            (
                ("0", "100", "pickup"),
                {
                    "subtotal": "0.00",
                    "discount": "0.00",
                    "net": "0.00",
                    "shipping": "0.00",
                    "service_fee": "0.00",
                    "total": "0.00",
                },
            ),
            (
                ("99999999.99", "0", "ship"),
                {
                    "subtotal": "99999999.99",
                    "discount": "0.00",
                    "net": "99999999.99",
                    "shipping": "0.00",
                    "service_fee": "2500000.00",
                    "total": "102499999.99",
                },
            ),
        )
        for args, expected in cases:
            with self.subTest(args=args):
                result = quote(*args)
                self.assertIsInstance(result, dict)
                self.assertEqual(result, expected)


if __name__ == "__main__":
    unittest.main()
