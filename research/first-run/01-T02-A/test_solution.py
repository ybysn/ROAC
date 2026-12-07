import unittest

from solution import clean_csv


class CleanCsvTests(unittest.TestCase):
    def test_r01_invalid_input(self):
        for data in (None, 42, "id,name,amount", bytearray(), memoryview(b"")):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AINPUT\Z"):
                    clean_csv(data)

    def test_r01_invalid_utf8(self):
        for data in (
            b"\xff",
            b"id,name,amount\nA,\xc3,1",
            b"id,name,amount\nA,\xed\xa0\x80,1",
        ):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AENCODING\Z"):
                    clean_csv(data)

    def test_r01_accepts_initial_bom_and_quoted_header(self):
        data = '\ufeff"id","name","amount"\nA,中文,1'.encode("utf-8")
        self.assertEqual(
            clean_csv(data),
            {"rows": [{"id": "A", "name": "中文", "amount": 1}], "errors": []},
        )

    def test_r01_invalid_header(self):
        for data in (
            b"",
            b"\xef\xbb\xbf",
            b"\nid,name,amount",
            b"\xef\xbb\xbf\xef\xbb\xbfid,name,amount",
            b"ID,name,amount",
            b"name,id,amount",
            b"id, name,amount",
            b"id,name",
            b"id,name,amount,extra",
            b'id,"name"x,amount',
            b'id,"na\nme",amount',
        ):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AHEADER\Z"):
                    clean_csv(data)

    def test_r02_line_endings_and_blank_line_numbers(self):
        for ending in (b"\n", b"\r\n", b"\r"):
            with self.subTest(ending=ending):
                data = ending.join(
                    (b"id,name,amount", b"", b" \t ", b"missing,amount", b"a,Last,2")
                )
                self.assertEqual(
                    clean_csv(data),
                    {
                        "rows": [{"id": "A", "name": "Last", "amount": 2}],
                        "errors": [{"line": 4, "code": "CSV"}],
                    },
                )

    def test_r02_mixed_line_endings(self):
        data = b"id,name,amount\r\nA,First,1\rbroken\nB,Second,2\r"
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "A", "name": "First", "amount": 1},
                    {"id": "B", "name": "Second", "amount": 2},
                ],
                "errors": [{"line": 3, "code": "CSV"}],
            },
        )

    def test_r02_csv_quotes(self):
        data = b'id,name,amount\nA,"North, ""West""",1\nB,Un"quoted,2\n'
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "A", "name": 'North, "West"', "amount": 1},
                    {"id": "B", "name": 'Un"quoted', "amount": 2},
                ],
                "errors": [],
            },
        )

    def test_r02_rejects_malformed_and_multiline_records(self):
        data = (
            b'id,name,amount\nA,"first\nsecond",1\n'
            b'B,"closed"x,2\nC,extra,3,\nD,Recovered,4\nE,"unfinished,5'
        )
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "D", "name": "Recovered", "amount": 4}],
                "errors": [
                    {"line": 2, "code": "CSV"},
                    {"line": 3, "code": "CSV"},
                    {"line": 4, "code": "CSV"},
                    {"line": 5, "code": "CSV"},
                    {"line": 7, "code": "CSV"},
                ],
            },
        )

    def test_r02_non_ascii_whitespace_is_not_a_blank_line(self):
        data = "id,name,amount\n\u00a0\n\v\n".encode("utf-8")
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [],
                "errors": [{"line": 2, "code": "CSV"}, {"line": 3, "code": "CSV"}],
            },
        )

    def test_r03_trims_ascii_whitespace_and_converts_fields(self):
        data = (
            'id,name,amount\n" \tab-09_cd \t"," \tMiXeD  \tName\t \t"," \t000042 "\n'
            'abcdefghijklmnop,"\u00a0Mark\u2028Two\u2029\ufeff",999999\n'
            "x,\u00a0,0"
        ).encode("utf-8")
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "AB-09_CD", "name": "MiXeD  \tName", "amount": 42},
                    {
                        "id": "ABCDEFGHIJKLMNOP",
                        "name": "\u00a0Mark\u2028Two\u2029\ufeff",
                        "amount": 999999,
                    },
                    {"id": "X", "name": "\u00a0", "amount": 0},
                ],
                "errors": [],
            },
        )

    def test_r03_invalid_ids(self):
        invalid_ids = ("", " \t", "a b", "a.b", "abcdefghijklmnopq", "é", "ſ", "Ａ", "a\u00a0")
        for value in invalid_ids:
            with self.subTest(value=value):
                data = f"id,name,amount\n{value},Name,1".encode("utf-8")
                self.assertEqual(
                    clean_csv(data), {"rows": [], "errors": [{"line": 2, "code": "ID"}]}
                )

    def test_r03_empty_names(self):
        data = b'id,name,amount\nA,,1\nB," \t ",2'
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [],
                "errors": [{"line": 2, "code": "NAME"}, {"line": 3, "code": "NAME"}],
            },
        )

    def test_r03_invalid_amounts(self):
        invalid_amounts = ("", " \t", "-1", "+1", "1.0", "1 2", "1_2", "0000000", "١٢", "12\u00a0")
        for value in invalid_amounts:
            with self.subTest(value=value):
                data = f"id,name,amount\nA,Name,{value}".encode("utf-8")
                self.assertEqual(
                    clean_csv(data), {"rows": [], "errors": [{"line": 2, "code": "AMOUNT"}]}
                )

    def test_r04_first_valid_id_wins(self):
        data = b"id,name,amount\n ab ,Bad,+1\nAb,First valid,2\n\tAB ,Later,3\n"
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "AB", "name": "First valid", "amount": 2}],
                "errors": [{"line": 2, "code": "AMOUNT"}, {"line": 4, "code": "DUPLICATE"}],
            },
        )

    def test_r04_rows_use_python_string_order(self):
        data = b"id,name,amount\n_,Last,5\na,Fourth,4\n2,Third,3\n10,Second,2\n-,First,1"
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "-", "name": "First", "amount": 1},
                    {"id": "10", "name": "Second", "amount": 2},
                    {"id": "2", "name": "Third", "amount": 3},
                    {"id": "A", "name": "Fourth", "amount": 4},
                    {"id": "_", "name": "Last", "amount": 5},
                ],
                "errors": [],
            },
        )

    def test_r05_first_error_per_record_in_physical_line_order(self):
        data = (
            b"id,name,amount\nA,Original,1\nb,Beta,\nA,Duplicate,2\n"
            b" \t\n!,,-1,extra\n!,,-1\na,,-1\na,Valid name,-1\n"
        )
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "A", "name": "Original", "amount": 1}],
                "errors": [
                    {"line": 3, "code": "AMOUNT"},
                    {"line": 4, "code": "DUPLICATE"},
                    {"line": 6, "code": "CSV"},
                    {"line": 7, "code": "ID"},
                    {"line": 8, "code": "NAME"},
                    {"line": 9, "code": "AMOUNT"},
                ],
            },
        )

    def test_r05_empty_result(self):
        for data in (b"id,name,amount", b"id,name,amount\n\n \t\n"):
            with self.subTest(data=data):
                self.assertEqual(clean_csv(data), {"rows": [], "errors": []})


if __name__ == "__main__":
    unittest.main()
