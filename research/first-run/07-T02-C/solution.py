import csv
import io
import re


_ID = re.compile(r"[A-Za-z0-9_-]{1,16}")
_AMOUNT = re.compile(r"[0-9]{1,6}")
_FIELD_PADDING = " \t"


def _parse_line(line):
    try:
        return next(csv.reader((line,), strict=True))
    except csv.Error:
        return None


def clean_csv(data: bytes) -> dict:
    """Clean CSV bytes according to SPEC.md."""
    if not isinstance(data, bytes):
        raise ValueError("INPUT")

    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("ENCODING") from None

    lines = io.StringIO(decoded, newline="")
    if _parse_line(lines.readline()) != ["id", "name", "amount"]:
        raise ValueError("HEADER")

    rows_by_id = {}
    errors = []
    for line_number, line in enumerate(lines, start=2):
        if not line.strip(_FIELD_PADDING + "\r\n"):
            continue

        fields = _parse_line(line)
        if fields is None or len(fields) != 3:
            errors.append({"line": line_number, "code": "CSV"})
            continue

        raw_id, name, amount = (field.strip(_FIELD_PADDING) for field in fields)
        if not _ID.fullmatch(raw_id):
            code = "ID"
        elif not name:
            code = "NAME"
        elif not _AMOUNT.fullmatch(amount):
            code = "AMOUNT"
        else:
            normalized_id = raw_id.upper()
            if normalized_id not in rows_by_id:
                rows_by_id[normalized_id] = {
                    "id": normalized_id,
                    "name": name,
                    "amount": int(amount),
                }
                continue
            code = "DUPLICATE"
        errors.append({"line": line_number, "code": code})

    return {
        "rows": [rows_by_id[row_id] for row_id in sorted(rows_by_id)],
        "errors": errors,
    }
