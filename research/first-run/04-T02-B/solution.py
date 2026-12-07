import csv
import io
import re


_HEADER = ["id", "name", "amount"]
_ID = re.compile(r"[A-Za-z0-9_-]{1,16}")
_AMOUNT = re.compile(r"[0-9]{1,6}")


def _read_record(line: str) -> list[str]:
    try:
        return next(csv.reader([line], strict=True))
    except csv.Error:
        return []


def clean_csv(data: bytes) -> dict:
    """Clean CSV bytes according to SPEC.md."""
    if not isinstance(data, bytes):
        raise ValueError("INPUT")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("ENCODING") from exc

    with io.StringIO(text, newline="") as lines:
        if _read_record(next(lines, "")) != _HEADER:
            raise ValueError("HEADER")

        rows_by_id = {}
        errors = []
        for line_number, line in enumerate(lines, start=2):
            if not line.strip(" \t\r\n"):
                continue

            fields = _read_record(line)
            if len(fields) != 3:
                errors.append({"line": line_number, "code": "CSV"})
                continue

            row_id, name, amount = (field.strip(" \t") for field in fields)
            normalized_id = row_id.upper()
            if not _ID.fullmatch(row_id):
                code = "ID"
            elif not name:
                code = "NAME"
            elif not _AMOUNT.fullmatch(amount):
                code = "AMOUNT"
            elif normalized_id in rows_by_id:
                code = "DUPLICATE"
            else:
                rows_by_id[normalized_id] = {
                    "id": normalized_id,
                    "name": name,
                    "amount": int(amount),
                }
                continue

            errors.append({"line": line_number, "code": code})

    return {"rows": [rows_by_id[row_id] for row_id in sorted(rows_by_id)], "errors": errors}
