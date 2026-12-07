import codecs
import unittest

from solution import clean_csv


HEADER = b"id,name,amount"


class CleanCsvTests(unittest.TestCase):
    def test_r01_invalid_input(self):
        for data in (None, 42, HEADER.decode(), bytearray(HEADER), memoryview(HEADER)):
            with self.subTest(input_type=type(data).__name__):
                with self.assertRaisesRegex(ValueError, r"\AINPUT\Z"):
                    clean_csv(data)

    def test_r01_invalid_utf8(self):
        for data in (b"\xff", HEADER + b"\na,\xc3,1", HEADER + b"\na,name,\xff"):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AENCODING\Z"):
                    clean_csv(data)

    def test_r01_bom_and_quoted_header(self):
        data = codecs.BOM_UTF8 + b'"id","name","amount"\n'
        data += "a,小林,7".encode("utf-8")
        self.assertEqual(
            clean_csv(data),
            {"rows": [{"id": "A", "name": "小林", "amount": 7}], "errors": []},
        )

    def test_r01_invalid_header(self):
        for data in (
            b"",
            b"\n" + HEADER,
            b"ID,name,amount",
            b"name,id,amount",
            b"id,name",
            b"id,name,amount,extra",
            b"id, name,amount",
            b'id,"name,amount',
            b'id,"name\n",amount',
            codecs.BOM_UTF8 * 2 + HEADER,
        ):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AHEADER\Z"):
                    clean_csv(data)

    def test_r02_line_endings_and_blank_line_numbers(self):
        for newline in (b"\n", b"\r\n", b"\r"):
            with self.subTest(newline=newline):
                data = newline.join((HEADER, b" \t ", b"", b"bad,row", b"x,Name,1"))
                self.assertEqual(
                    clean_csv(data),
                    {
                        "rows": [{"id": "X", "name": "Name", "amount": 1}],
                        "errors": [{"line": 4, "code": "CSV"}],
                    },
                )

    def test_r02_csv_quoting(self):
        data = HEADER + b'\na,"Last, ""First""",3\nb,O"Neil,4'
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "A", "name": 'Last, "First"', "amount": 3},
                    {"id": "B", "name": 'O"Neil', "amount": 4},
                ],
                "errors": [],
            },
        )

    def test_r02_reject_multiline_fields_and_resume_at_next_line(self):
        data = HEADER + b'\na,"first\nsecond",1\nb,Next,2'
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "B", "name": "Next", "amount": 2}],
                "errors": [{"line": 2, "code": "CSV"}, {"line": 3, "code": "CSV"}],
            },
        )

    def test_r02_invalid_csv_structure(self):
        for row in (
            b"a,Name",
            b"a,Name,1,extra",
            b'a,"Name"suffix,1',
            b"\v",
            "\u00a0".encode(),
        ):
            with self.subTest(row=row):
                self.assertEqual(
                    clean_csv(HEADER + b"\n" + row),
                    {"rows": [], "errors": [{"line": 2, "code": "CSV"}]},
                )

    def test_r03_normalizes_fields_and_preserves_name(self):
        row = '\t aZ_9- \t," \tÉva\t  Li\u2028Q\u00a0\t ",\t000007 \t'
        data = HEADER + b"\n" + row.encode("utf-8")
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "AZ_9-", "name": "Éva\t  Li\u2028Q\u00a0", "amount": 7}],
                "errors": [],
            },
        )

    def test_r03_valid_length_boundaries(self):
        data = HEADER + b"\nA,Zero,0\n0123456789abcdef,Maximum,999999"
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "0123456789ABCDEF", "name": "Maximum", "amount": 999999},
                    {"id": "A", "name": "Zero", "amount": 0},
                ],
                "errors": [],
            },
        )

    def test_r03_invalid_fields(self):
        cases = {
            "ID": (
                ",Name,1",
                "a b,Name,1",
                "a.b,Name,1",
                "é,Name,1",
                "ı,Name,1",
                "a\u00a0,Name,1",
                "0123456789abcdefg,Name,1",
            ),
            "NAME": ("a,,1", 'a," \t ",1'),
            "AMOUNT": (
                "a,Name,",
                "a,Name,+1",
                "a,Name,-1",
                "a,Name,1.0",
                "a,Name,1 0",
                "a,Name,0000000",
                "a,Name,١",
                "a,Name,1\u00a0",
            ),
        }
        for code, rows in cases.items():
            for row in rows:
                with self.subTest(code=code, row=row):
                    self.assertEqual(
                        clean_csv(HEADER + b"\n" + row.encode()),
                        {"rows": [], "errors": [{"line": 2, "code": code}]},
                    )

    def test_r04_first_valid_id_wins_and_rows_sort_lexically(self):
        data = HEADER + (
            b"\nb2,Invalid,+1\nZ,Last,9\n b2\t,First valid,2\nB2,Repeated,3"
            b"\n_,Underscore,4\nB10,Ten,5\n0,Digit,6\n-,Hyphen,7"
        )
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "-", "name": "Hyphen", "amount": 7},
                    {"id": "0", "name": "Digit", "amount": 6},
                    {"id": "B10", "name": "Ten", "amount": 5},
                    {"id": "B2", "name": "First valid", "amount": 2},
                    {"id": "Z", "name": "Last", "amount": 9},
                    {"id": "_", "name": "Underscore", "amount": 4},
                ],
                "errors": [
                    {"line": 2, "code": "AMOUNT"},
                    {"line": 5, "code": "DUPLICATE"},
                ],
            },
        )

    def test_r05_first_error_only_in_physical_line_order(self):
        data = HEADER + (
            b"\na,Accepted,1\nA,,x\n\t\n!,,x,extra\n!,,x"
            b"\nA,Name,x\nA,Name,2\nZ,Also accepted,3\nA,,x,extra"
        )
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "A", "name": "Accepted", "amount": 1},
                    {"id": "Z", "name": "Also accepted", "amount": 3},
                ],
                "errors": [
                    {"line": 3, "code": "NAME"},
                    {"line": 5, "code": "CSV"},
                    {"line": 6, "code": "ID"},
                    {"line": 7, "code": "AMOUNT"},
                    {"line": 8, "code": "DUPLICATE"},
                    {"line": 10, "code": "CSV"},
                ],
            },
        )

    def test_r05_empty_result_uses_lists(self):
        for data in (HEADER, HEADER + b"\n\t \n\n"):
            with self.subTest(data=data):
                self.assertEqual(clean_csv(data), {"rows": [], "errors": []})


if __name__ == "__main__":
    unittest.main()
