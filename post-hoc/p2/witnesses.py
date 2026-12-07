"""Independent target values for one exact first-run case per defect opportunity."""
HEADER = b"id,name,amount"
BOM = b"\xef\xbb\xbf"

# defect order D01–D06; method suffix, call, output path, independently expected value
PILOT = {
    "05-T02-I-A": (
        ("r01_valid_bom_and_csv_header", BOM + '"id","name","amount"\nA,张三,3'.encode(),
         ("rows", 0, "name"), "张三"),
        ("r04_deduplicates_normalized_ids_and_keeps_first_valid",
         HEADER + b"\nZ9,Invalid,no\n \tz9\t ,First,2\nZ9,Second,6\nz9,Third,7",
         ("rows",), [{"id": "Z9", "name": "First", "amount": 2}]),
        ("r05_reports_only_first_error_in_physical_line_order",
         HEADER + b"\nA,First,7\nA,Second,8\n\t \nA,Name,no\nA,,no\n!,,no\n!,,no,extra",
         ("rows", 0, "amount"), 7),
        ("r04_sorts_ids_in_python_string_order",
         HEADER + b"\n_Z,Underscore,1\nZ9,Last letter,2\nA-1,Letter,3\n9,Digit,4\n-Z,Hyphen,5",
         ("rows", 0, "id"), "-Z"),
        ("r03_rejects_invalid_fields", HEADER + b"\nA,Name,+1", ("errors", 0, "code"), "AMOUNT"),
        ("r02_newlines_blank_lines_and_csv_quoting",
         HEADER + b'\nA,"Doe, ""Jo""",1\n \t \n\nB,Invalid,no\nC,too,many,columns\nD,Al"ice,2',
         ("errors", 0, "line"), 5),
    ),
    "06-T02-I-B": (
        ("r01_bom_and_csv_parsed_header", BOM + b'"id",name,"amount"\n' + "a,雪,001\nb,\ufeff雪,2".encode(),
         ("rows", 1, "name"), "\ufeff雪"),
        ("r03_trimming_normalization_and_valid_boundaries",
         HEADER + b'\n" \taB-0123456789_Xy\t ","\t MiXeD \t Name \t"," \t999999\t "\nx,n,0',
         ("rows", 0, "id"), "AB-0123456789_XY"),
        ("r04_first_valid_normalized_id_wins_and_rows_are_sorted",
         HEADER + b"\n z_9 ,invalid,-1\nz_9,First,000042\n\tZ_9\t,Second,9\na2,last number,2"
         b"\na10,first number,10\n_a,underscore,3\n-a,hyphen,4", ("rows", 3, "amount"), 42),
        ("r04_first_valid_normalized_id_wins_and_rows_are_sorted",
         HEADER + b"\n z_9 ,invalid,-1\nz_9,First,000042\n\tZ_9\t,Second,9\na2,last number,2"
         b"\na10,first number,10\n_a,underscore,3\n-a,hyphen,4", ("rows", 0, "id"), "-A"),
        ("r03_invalid_fields", HEADER + b"\nA,name,+1", ("errors", 0, "code"), "AMOUNT"),
        ("r02_line_endings_and_blank_line_numbers", HEADER + b"\n\n \t \nA,Alice,1\nB,Bob",
         ("errors", 0, "line"), 5),
    ),
    "09-T01-I-A": (
        ("r02_discount_rounding_and_net", ("1", "0.50", "pickup"), ("discount",), "0.01"),
        ("r03_shipping_threshold_uses_net", ("55.54", "10", "ship"), ("shipping",), "5.00"),
        ("r03_shipping_threshold_uses_net", ("62.50", "20", "ship"), ("shipping",), "0.00"),
        ("r04_service_fee_uses_net_without_shipping", ("40", "50", "ship"), ("service_fee",), "0.50"),
        ("r03_shipping_threshold_uses_net", ("55.54", "10", "pickup"), ("shipping",), "0.00"),
        ("r01_discount_percent_bounds", ("10", "100.01", "pickup"), (), {"error": "discount_percent"}),
    ),
    "10-T01-I-B": (
        ("r02_discount_rounding_and_net", ("0.50", "1", "pickup"), ("discount",), "0.01"),
        ("r03_shipping_uses_rounded_net", ("99.98", "50", "ship"), ("shipping",), "5.00"),
        ("r03_shipping_uses_rounded_net", ("100", "50", "ship"), ("shipping",), "0.00"),
        ("r04_service_fee_rounding_and_base", ("80.00", "50", "ship"), ("service_fee",), "1.00"),
        ("r03_shipping_uses_rounded_net", ("99.98", "50", "pickup"), ("shipping",), "0.00"),
        ("r01_discount_range", ("10", "100.01", "pickup"), (), {"error": "discount_percent"}),
    ),
}
