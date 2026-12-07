import re


_AMOUNT_PATTERN = re.compile(r"([0-9]{1,8})(?:\.([0-9]{1,2}))?")


def _parse_hundredths(value: str, field: str) -> int:
    match = _AMOUNT_PATTERN.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError(field)
    whole, fraction = match.groups()
    return int(whole) * 100 + int((fraction or "").ljust(2, "0"))


def _format_cents(cents: int) -> str:
    whole, fraction = divmod(cents, 100)
    return f"{whole}.{fraction:02d}"


def quote(subtotal: str, discount_percent: str, delivery: str) -> dict[str, str]:
    """Calculate an order quote according to SPEC.md."""
    subtotal_cents = _parse_hundredths(subtotal, "subtotal")
    percent_hundredths = _parse_hundredths(discount_percent, "discount_percent")
    if percent_hundredths > 10_000:
        raise ValueError("discount_percent")
    if not isinstance(delivery, str) or delivery not in ("pickup", "ship"):
        raise ValueError("delivery")

    # Add half the divisor before integer division to round half a cent up.
    discount_cents = (subtotal_cents * percent_hundredths + 5_000) // 10_000
    net_cents = subtotal_cents - discount_cents
    shipping_cents = 500 if delivery == "ship" and net_cents < 5_000 else 0
    service_fee_cents = (net_cents + 20) // 40  # 2.5% is one fortieth.
    total_cents = net_cents + shipping_cents + service_fee_cents

    return {
        "subtotal": _format_cents(subtotal_cents),
        "discount": _format_cents(discount_cents),
        "net": _format_cents(net_cents),
        "shipping": _format_cents(shipping_cents),
        "service_fee": _format_cents(service_fee_cents),
        "total": _format_cents(total_cents),
    }
