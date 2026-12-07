import csv
import io
import re


def parse_line(line):
    return next(csv.reader([line], strict=True), [])


def clean_csv(data):
    if not isinstance(data, bytes):
        raise ValueError("INPUT")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("ENCODING") from None
    lines = io.StringIO(text, newline="")
    try:
        header = parse_line(next(lines, ""))
    except csv.Error:
        raise ValueError("HEADER") from None
    if header != ["id", "name", "amount"]:
        raise ValueError("HEADER")
    rows = {}
    errors = []
    for line_no, line in enumerate(lines, 2):
        if not line.strip(" \t\r\n"):
            continue
        code = None
        try:
            fields = parse_line(line)
        except csv.Error:
            fields = []
        if len(fields) != 3:
            code = "CSV"
        else:
            raw_id, name, amount = [field.strip(" \t") for field in fields]
            record_id = raw_id.upper()
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,16}", raw_id):
                code = "ID"
            elif not name:
                code = "NAME"
            elif not re.fullmatch(r"[0-9]{1,6}", amount):
                code = "AMOUNT"
            elif record_id in rows:
                code = "DUPLICATE"
                rows[record_id] = {"id": record_id, "name": name, "amount": int(amount)}
            else:
                rows[record_id] = {"id": record_id, "name": name, "amount": int(amount)}
        if code:
            errors.append({"line": line_no, "code": code})
    return {"rows": [rows[key] for key in sorted(rows)], "errors": errors}
