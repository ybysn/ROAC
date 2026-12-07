import unittest

from solution import clean_csv


HEADER = b"id,name,amount"


class CleanCsvTests(unittest.TestCase):
    def test_r01_invalid_input(self):
        for data in (None, "id,name,amount", bytearray(HEADER), memoryview(HEADER), 42):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AINPUT\Z"):
                    clean_csv(data)

    def test_r01_invalid_utf8(self):
        for data in (b"\xff" + HEADER, HEADER + b"\na,\xc3,1"):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AENCODING\Z"):
                    clean_csv(data)

    def test_r01_bom_and_quoted_header(self):
        data = '\ufeff"id","name","amount"\nA,李雷,12'.encode("utf-8")

        self.assertEqual(
            clean_csv(data),
            {"rows": [{"id": "A", "name": "李雷", "amount": 12}], "errors": []},
        )

    def test_r01_invalid_header(self):
        for data in (
            b"",
            b"\xef\xbb\xbf",
            b"\n" + HEADER,
            b" \t\n" + HEADER,
            b"Id,name,amount",
            b"name,id,amount",
            b"id,name, amount",
            b"id,name",
            b"id,name,amount,extra",
            b'id,name,"amount" ',
            b'"id\n",name,amount',
            b"\xef\xbb\xbf\xef\xbb\xbf" + HEADER,
        ):
            with self.subTest(data=data):
                with self.assertRaisesRegex(ValueError, r"\AHEADER\Z"):
                    clean_csv(data)

    def test_r02_newlines_and_physical_line_numbers(self):
        for separator in (b"\n", b"\r\n", b"\r"):
            with self.subTest(separator=separator):
                data = separator.join((HEADER, b"", b" \t ", b"bad,row", b"a,A,2"))

                self.assertEqual(
                    clean_csv(data),
                    {
                        "rows": [{"id": "A", "name": "A", "amount": 2}],
                        "errors": [{"line": 4, "code": "CSV"}],
                    },
                )

    def test_r02_mixed_newlines(self):
        data = HEADER + b"\r\na,A,2\rb,B\n\t\rc,C,3\r\n"

        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "A", "name": "A", "amount": 2},
                    {"id": "C", "name": "C", "amount": 3},
                ],
                "errors": [{"line": 3, "code": "CSV"}],
            },
        )

    def test_r02_quoted_fields(self):
        data = HEADER + b'\n"a","Doe, ""Jane""","000023"\nb,Jo"hn,3\n'

        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "A", "name": 'Doe, "Jane"', "amount": 23},
                    {"id": "B", "name": 'Jo"hn', "amount": 3},
                ],
                "errors": [],
            },
        )

    def test_r02_rejects_malformed_and_multiline_records(self):
        data = b"\n".join(
            (
                HEADER,
                b'a,"First',
                b'Last",2',
                b'b,"Bob"x,3',
                b"c,Carol,4,extra",
                b"d,Dee",
                b"e,Eve,5",
            )
        )

        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "E", "name": "Eve", "amount": 5}],
                "errors": [
                    {"line": 2, "code": "CSV"},
                    {"line": 3, "code": "CSV"},
                    {"line": 4, "code": "CSV"},
                    {"line": 5, "code": "CSV"},
                    {"line": 6, "code": "CSV"},
                ],
            },
        )

    def test_r02_only_ascii_space_and_tab_make_blank_rows(self):
        data = HEADER + "\n \t \n\u00a0\n\v\na,Left\u0085Middle\u2028Right,1".encode("utf-8")

        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "A", "name": "Left\u0085Middle\u2028Right", "amount": 1}],
                "errors": [{"line": 3, "code": "CSV"}, {"line": 4, "code": "CSV"}],
            },
        )

    def test_r03_normalizes_fields_and_preserves_name(self):
        data = HEADER + (
            '\n" \tabcdefghijklm1_-\t ","\t MiXeD  Name\tJr. \t"," \t999999\t "'
            "\nz,\u00a0Élodie\u00a0,000000"
            "\n_, One ,1"
        ).encode("utf-8")

        result = clean_csv(data)

        self.assertEqual(
            result,
            {
                "rows": [
                    {"id": "ABCDEFGHIJKLM1_-", "name": "MiXeD  Name\tJr.", "amount": 999999},
                    {"id": "Z", "name": "\u00a0Élodie\u00a0", "amount": 0},
                    {"id": "_", "name": "One", "amount": 1},
                ],
                "errors": [],
            },
        )
        self.assertIs(type(result["rows"][1]["amount"]), int)
        self.assertIs(type(result["rows"][2]["amount"]), int)

    def test_r03_invalid_field_values(self):
        for row, code in (
            (" \t,Alice,1", "ID"),
            ("abcdefghijklmnopq,Alice,1", "ID"),
            ("ab cd,Alice,1", "ID"),
            ("a.b,Alice,1", "ID"),
            ("ſ,Alice,1", "ID"),
            ("\u00a0a,Alice,1", "ID"),
            ('a," \t ",1', "NAME"),
            ("a,Alice,", "AMOUNT"),
            ("a,Alice,+1", "AMOUNT"),
            ("a,Alice,-1", "AMOUNT"),
            ("a,Alice,1.0", "AMOUNT"),
            ("a,Alice,1e2", "AMOUNT"),
            ("a,Alice,1_2", "AMOUNT"),
            ("a,Alice,1 2", "AMOUNT"),
            ("a,Alice,0000001", "AMOUNT"),
            ("a,Alice,١٢", "AMOUNT"),
            ("a,Alice,1\u00a0", "AMOUNT"),
        ):
            with self.subTest(row=row, code=code):
                self.assertEqual(
                    clean_csv(HEADER + b"\n" + row.encode("utf-8")),
                    {"rows": [], "errors": [{"line": 2, "code": code}]},
                )

    def test_r04_keeps_first_valid_normalized_id_and_sorts_rows(self):
        data = b"\n".join(
            (
                HEADER,
                b"b,Before,bad",
                b"a2,Two,2",
                b" \tB\t ,First,3",
                b"_a,Underscore,4",
                b"b,Later,5",
                b"a10,Ten,10",
                b"-x,Hyphen,6",
                b"9,Digit,7",
            )
        )

        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "-X", "name": "Hyphen", "amount": 6},
                    {"id": "9", "name": "Digit", "amount": 7},
                    {"id": "A10", "name": "Ten", "amount": 10},
                    {"id": "A2", "name": "Two", "amount": 2},
                    {"id": "B", "name": "First", "amount": 3},
                    {"id": "_A", "name": "Underscore", "amount": 4},
                ],
                "errors": [{"line": 2, "code": "AMOUNT"}, {"line": 6, "code": "DUPLICATE"}],
            },
        )

    def test_r05_reports_one_error_per_line_in_priority_order(self):
        data = b"\n".join(
            (
                HEADER,
                b"x,First,8",
                b"X,,bad",
                b"?,,bad,extra",
                b" \t",
                b"x,Name,bad",
                b"?,,bad",
                b" X ,Later,9",
            )
        )

        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "X", "name": "First", "amount": 8}],
                "errors": [
                    {"line": 3, "code": "NAME"},
                    {"line": 4, "code": "CSV"},
                    {"line": 6, "code": "AMOUNT"},
                    {"line": 7, "code": "ID"},
                    {"line": 8, "code": "DUPLICATE"},
                ],
            },
        )

    def test_r05_empty_results_are_lists(self):
        for data in (HEADER, HEADER + b"\n", HEADER + b"\r\n\t \r\n\r\n"):
            with self.subTest(data=data):
                self.assertEqual(clean_csv(data), {"rows": [], "errors": []})


if __name__ == "__main__":
    unittest.main()
