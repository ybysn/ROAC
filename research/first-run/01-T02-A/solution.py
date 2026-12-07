import csv
import io
import re


def _parse_record(line: str) -> list[str] | None:
    try:
        fields = next(csv.reader([line], strict=True))
    except csv.Error:
        return None
    return fields if len(fields) == 3 else None


def clean_csv(data: bytes) -> dict:
    """Clean CSV bytes according to SPEC.md."""
    if not isinstance(data, bytes):
        raise ValueError("INPUT")
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("ENCODING") from exc

    lines = io.StringIO(content, newline="")
    if _parse_record(next(lines, "")) != ["id", "name", "amount"]:
        raise ValueError("HEADER")

    rows_by_id = {}
    errors = []
    for line_number, line in enumerate(lines, start=2):
        if not line.strip(" \t\r\n"):
            continue

        fields = _parse_record(line)
        if fields is None:
            errors.append({"line": line_number, "code": "CSV"})
            continue

        raw_id, name, amount = (field.strip(" \t") for field in fields)
        normalized_id = raw_id.upper()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,16}", raw_id):
            code = "ID"
        elif not name:
            code = "NAME"
        elif not re.fullmatch(r"[0-9]{1,6}", amount):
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

    return {
        "rows": [rows_by_id[row_id] for row_id in sorted(rows_by_id)],
        "errors": errors,
    }
