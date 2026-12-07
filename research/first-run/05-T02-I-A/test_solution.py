import codecs
import unittest

from solution import clean_csv


HEADER = b"id,name,amount"


class CleanCsvTests(unittest.TestCase):
    def test_r01_invalid_input(self):
        for data in (None, 42, HEADER.decode("ascii"), bytearray(HEADER), memoryview(HEADER)):
            with self.subTest(input_type=type(data).__name__):
                with self.assertRaisesRegex(ValueError, r"\AINPUT\Z"):
                    clean_csv(data)

    def test_r01_invalid_utf8(self):
        for data in (b"\xff" + HEADER, HEADER + b"\nA,Bad\xff,1", HEADER + b"\nA,\xe4"):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AENCODING\Z"):
                    clean_csv(data)

    def test_r01_valid_bom_and_csv_header(self):
        for prefix in (b"", codecs.BOM_UTF8):
            with self.subTest(prefix=prefix):
                data = prefix + '"id","name","amount"\nA,张三,3'.encode("utf-8")
                self.assertEqual(
                    clean_csv(data),
                    {"rows": [{"id": "A", "name": "张三", "amount": 3}], "errors": []},
                )

    def test_r01_invalid_header(self):
        for data in (
            b"",
            codecs.BOM_UTF8,
            b"\n" + HEADER,
            b"ID,name,amount",
            b"name,id,amount",
            b"id,name",
            b"id,name,amount,extra",
            b"id,name,amount ",
            b'"id"x,name,amount',
            b'id,name,"amount',
            codecs.BOM_UTF8 * 2 + HEADER,
            b"id," + codecs.BOM_UTF8 + b"name,amount",
        ):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AHEADER\Z"):
                    clean_csv(data)

    def test_r02_newlines_blank_lines_and_csv_quoting(self):
        lines = (
            HEADER,
            b'A,"Doe, ""Jo""",1',
            b" \t ",
            b"",
            b"B,Invalid,no",
            b"C,too,many,columns",
            b'D,Al"ice,2',
        )
        for newline in (b"\n", b"\r\n", b"\r"):
            with self.subTest(newline=newline):
                self.assertEqual(
                    clean_csv(newline.join(lines)),
                    {
                        "rows": [
                            {"id": "A", "name": 'Doe, "Jo"', "amount": 1},
                            {"id": "D", "name": 'Al"ice', "amount": 2},
                        ],
                        "errors": [{"line": 5, "code": "AMOUNT"}, {"line": 6, "code": "CSV"}],
                    },
                )

    def test_r02_rejects_multiline_fields_and_malformed_records(self):
        data = (
            HEADER + b'\nA,"first\nsecond",1\nB,"quoted"x,2\n'
            b"C,missing\nD,Good,4\n"
        )
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "D", "name": "Good", "amount": 4}],
                "errors": [{"line": line, "code": "CSV"} for line in range(2, 6)],
            },
        )

    def test_r02_only_ascii_space_and_tab_make_blank_lines(self):
        data = "id,name,amount\n\u00a0\n\v\nA,One\u2028Two,1".encode("utf-8")
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "A", "name": "One\u2028Two", "amount": 1}],
                "errors": [{"line": 2, "code": "CSV"}, {"line": 3, "code": "CSV"}],
            },
        )

    def test_r03_trims_ascii_edges_and_preserves_name(self):
        data = (
            "id,name,amount\n"
            '" \tA1_B-23456789012\t "," \t\u00a0MiX  Name\tCase\u00a0\t ","\t000042 "\n'
            "9,\u00a0,0\n"
            "Z,Max,999999"
        ).encode("utf-8")
        result = clean_csv(data)
        self.assertEqual(
            result,
            {
                "rows": [
                    {"id": "9", "name": "\u00a0", "amount": 0},
                    {"id": "A1_B-23456789012", "name": "\u00a0MiX  Name\tCase\u00a0", "amount": 42},
                    {"id": "Z", "name": "Max", "amount": 999999},
                ],
                "errors": [],
            },
        )
        for row in result["rows"]:
            self.assertIs(type(row["amount"]), int)

    def test_r03_rejects_invalid_fields(self):
        cases = (
            (",Name,1", "ID"),
            ("ABCDEFGHIJKLMNOPQ,Name,1", "ID"),
            ("A.B,Name,1", "ID"),
            ("A B,Name,1", "ID"),
            ("é,Name,1", "ID"),
            ("A\u00a0,Name,1", "ID"),
            ("A,,1", "NAME"),
            ('A," \t ",1', "NAME"),
            ("A,Name,", "AMOUNT"),
            ("A,Name,0000001", "AMOUNT"),
            ("A,Name,+1", "AMOUNT"),
            ("A,Name,-1", "AMOUNT"),
            ("A,Name,1.0", "AMOUNT"),
            ("A,Name,1 2", "AMOUNT"),
            ("A,Name,١", "AMOUNT"),
            ("A,Name,1\u00a0", "AMOUNT"),
        )
        for record, code in cases:
            with self.subTest(record=record):
                self.assertEqual(
                    clean_csv(HEADER + b"\n" + record.encode("utf-8")),
                    {"rows": [], "errors": [{"line": 2, "code": code}]},
                )

    def test_r04_sorts_ids_in_python_string_order(self):
        data = HEADER + b"\n_Z,Underscore,1\nZ9,Last letter,2\nA-1,Letter,3\n9,Digit,4\n-Z,Hyphen,5"
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "-Z", "name": "Hyphen", "amount": 5},
                    {"id": "9", "name": "Digit", "amount": 4},
                    {"id": "A-1", "name": "Letter", "amount": 3},
                    {"id": "Z9", "name": "Last letter", "amount": 2},
                    {"id": "_Z", "name": "Underscore", "amount": 1},
                ],
                "errors": [],
            },
        )

    def test_r04_deduplicates_normalized_ids_and_keeps_first_valid(self):
        data = HEADER + b"\nZ9,Invalid,no\n \tz9\t ,First,2\nZ9,Second,6\nz9,Third,7"
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "Z9", "name": "First", "amount": 2}],
                "errors": [
                    {"line": 2, "code": "AMOUNT"},
                    {"line": 4, "code": "DUPLICATE"},
                    {"line": 5, "code": "DUPLICATE"},
                ],
            },
        )

    def test_r05_reports_only_first_error_in_physical_line_order(self):
        data = HEADER + b"\nA,First,7\nA,Second,8\n\t \nA,Name,no\nA,,no\n!,,no\n!,,no,extra"
        result = clean_csv(data)
        self.assertEqual(
            result,
            {
                "rows": [{"id": "A", "name": "First", "amount": 7}],
                "errors": [
                    {"line": 3, "code": "DUPLICATE"},
                    {"line": 5, "code": "AMOUNT"},
                    {"line": 6, "code": "NAME"},
                    {"line": 7, "code": "ID"},
                    {"line": 8, "code": "CSV"},
                ],
            },
        )
        for error in result["errors"]:
            self.assertIs(type(error["line"]), int)

    def test_r05_empty_result(self):
        for data in (HEADER, HEADER + b"\n\n \t \n"):
            with self.subTest(data=data):
                self.assertEqual(clean_csv(data), {"rows": [], "errors": []})


if __name__ == "__main__":
    unittest.main()
