import unittest

from solution import clean_csv


HEADER = b"id,name,amount"
BOM = b"\xef\xbb\xbf"


class CleanCsvTests(unittest.TestCase):
    def test_r01_invalid_input(self):
        for data in ("id,name,amount", bytearray(HEADER), memoryview(HEADER), None, 42):
            with self.subTest(input_type=type(data).__name__):
                with self.assertRaises(ValueError) as caught:
                    clean_csv(data)
                self.assertEqual(str(caught.exception), "INPUT")

    def test_r01_invalid_utf8(self):
        for data in (
            b"\xff" + HEADER,
            HEADER + b"\nA,Alice,1\nB,\xc3,2",
            b"wrong header\n\xc0\xaf",
        ):
            with self.subTest(data=data):
                with self.assertRaises(ValueError) as caught:
                    clean_csv(data)
                self.assertEqual(str(caught.exception), "ENCODING")

    def test_r01_bom_and_csv_parsed_header(self):
        data = BOM + b'"id",name,"amount"\n' + "a,雪,001\nb,\ufeff雪,2".encode("utf-8")
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "A", "name": "雪", "amount": 1},
                    {"id": "B", "name": "\ufeff雪", "amount": 2},
                ],
                "errors": [],
            },
        )

    def test_r01_invalid_header(self):
        for data in (
            b"",
            BOM,
            BOM + BOM + HEADER,
            b"\n" + HEADER,
            b"ID,name,amount",
            b"name,id,amount",
            b"id,name, amount",
            b"id,name,amount,extra",
            b"id,name",
            b'id,"name"x,amount',
            b'id,"name\n",amount',
        ):
            with self.subTest(data=data):
                with self.assertRaises(ValueError) as caught:
                    clean_csv(data)
                self.assertEqual(str(caught.exception), "HEADER")

    def test_r02_line_endings_and_blank_line_numbers(self):
        for newline in (b"\n", b"\r\n", b"\r"):
            with self.subTest(newline=newline):
                data = newline.join((HEADER, b"", b" \t ", b"A,Alice,1", b"B,Bob"))
                self.assertEqual(
                    clean_csv(data),
                    {
                        "rows": [{"id": "A", "name": "Alice", "amount": 1}],
                        "errors": [{"line": 5, "code": "CSV"}],
                    },
                )

    def test_r02_csv_quoting(self):
        data = HEADER + b'\na,"Last, First",1\nb,"He said ""Hi""",2\nc,a"b,3\n'
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "A", "name": "Last, First", "amount": 1},
                    {"id": "B", "name": 'He said "Hi"', "amount": 2},
                    {"id": "C", "name": 'a"b', "amount": 3},
                ],
                "errors": [],
            },
        )

    def test_r02_malformed_records_and_wrong_column_counts(self):
        data = b"\n".join((
            HEADER,
            b'A,"Alice"extra,1',
            b'B,"Bob" ,2',
            b"C,Carol,3,",
            b"D,Dan",
            "\u00a0".encode("utf-8"),
            b"E,Eve,5",
        ))
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "E", "name": "Eve", "amount": 5}],
                "errors": [{"line": line, "code": "CSV"} for line in range(2, 7)],
            },
        )

    def test_r02_quoted_fields_cannot_span_physical_lines(self):
        for newline in (b"\n", b"\r\n", b"\r"):
            with self.subTest(newline=newline):
                data = newline.join((HEADER, b'A,"first', b'last",1', b"B,Bob,2"))
                self.assertEqual(
                    clean_csv(data),
                    {
                        "rows": [{"id": "B", "name": "Bob", "amount": 2}],
                        "errors": [{"line": 2, "code": "CSV"}, {"line": 3, "code": "CSV"}],
                    },
                )

    def test_r03_trimming_normalization_and_valid_boundaries(self):
        data = (
            HEADER
            + b'\n" \taB-0123456789_Xy\t ","\t MiXeD \t Name \t"," \t999999\t "'
            + b"\nx,n,0"
        )
        result = clean_csv(data)
        self.assertEqual(
            result,
            {
                "rows": [
                    {"id": "AB-0123456789_XY", "name": "MiXeD \t Name", "amount": 999999},
                    {"id": "X", "name": "n", "amount": 0},
                ],
                "errors": [],
            },
        )
        for row in result["rows"]:
            self.assertIs(type(row["amount"]), int)

    def test_r03_only_ascii_space_and_tab_are_trimmed(self):
        preserved_name = "\u00a0A\vB\fC\x85D\u2028E\u2029F\u00a0"
        records = (
            f"A, \t{preserved_name}\t ,1",
            "B,\u00a0,2",
            "\u00a0C,n,1",
            "D,n,1\u00a0",
        )
        self.assertEqual(
            clean_csv(HEADER + b"\n" + "\n".join(records).encode("utf-8")),
            {
                "rows": [
                    {"id": "A", "name": preserved_name, "amount": 1},
                    {"id": "B", "name": "\u00a0", "amount": 2},
                ],
                "errors": [{"line": 4, "code": "ID"}, {"line": 5, "code": "AMOUNT"}],
            },
        )

    def test_r03_invalid_fields(self):
        cases = (
            (",name,1", "ID"),
            ("abcdefghijklmnopq,name,1", "ID"),
            ("a b,name,1", "ID"),
            ("a.b,name,1", "ID"),
            ("é,name,1", "ID"),
            ("K,name,1", "ID"),
            ("A,,1", "NAME"),
            ('A," \t ",1', "NAME"),
            ("A,name,", "AMOUNT"),
            ("A,name,0000000", "AMOUNT"),
            ("A,name,+1", "AMOUNT"),
            ("A,name,-1", "AMOUNT"),
            ("A,name,1.0", "AMOUNT"),
            ("A,name,1_0", "AMOUNT"),
            ("A,name,1 0", "AMOUNT"),
            ("A,name,١", "AMOUNT"),
        )
        for record, code in cases:
            with self.subTest(record=record):
                self.assertEqual(
                    clean_csv(HEADER + b"\n" + record.encode("utf-8")),
                    {"rows": [], "errors": [{"line": 2, "code": code}]},
                )

    def test_r04_first_valid_normalized_id_wins_and_rows_are_sorted(self):
        data = b"\n".join((
            HEADER,
            b" z_9 ,invalid,-1",
            b"z_9,First,000042",
            b"\tZ_9\t,Second,9",
            b"a2,last number,2",
            b"a10,first number,10",
            b"_a,underscore,3",
            b"-a,hyphen,4",
        ))
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [
                    {"id": "-A", "name": "hyphen", "amount": 4},
                    {"id": "A10", "name": "first number", "amount": 10},
                    {"id": "A2", "name": "last number", "amount": 2},
                    {"id": "Z_9", "name": "First", "amount": 42},
                    {"id": "_A", "name": "underscore", "amount": 3},
                ],
                "errors": [{"line": 2, "code": "AMOUNT"}, {"line": 4, "code": "DUPLICATE"}],
            },
        )

    def test_r05_first_error_per_line_in_physical_order(self):
        data = b"\n".join((
            HEADER,
            b"A,First,1",
            b"a,name,no",
            b"!, ,no,extra",
            b"\t ",
            b"a, ,no",
            b"!, ,no",
            b" a ,Other,2",
            b"a, ,3",
            b'B,"unfinished',
        ))
        self.assertEqual(
            clean_csv(data),
            {
                "rows": [{"id": "A", "name": "First", "amount": 1}],
                "errors": [
                    {"line": 3, "code": "AMOUNT"},
                    {"line": 4, "code": "CSV"},
                    {"line": 6, "code": "NAME"},
                    {"line": 7, "code": "ID"},
                    {"line": 8, "code": "DUPLICATE"},
                    {"line": 9, "code": "NAME"},
                    {"line": 10, "code": "CSV"},
                ],
            },
        )

    def test_r05_empty_result_lists(self):
        for data in (HEADER, HEADER + b"\n\t \n\n"):
            with self.subTest(data=data):
                self.assertEqual(clean_csv(data), {"rows": [], "errors": []})


if __name__ == "__main__":
    unittest.main()
