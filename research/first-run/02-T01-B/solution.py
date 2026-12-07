import re


_NUMBER = re.compile(r"([0-9]{1,8})(?:\.([0-9]{1,2}))?")


def _parse_hundredths(value: str, field: str) -> int:
    match = _NUMBER.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError(field)

    whole, fraction = match.groups(default="")
    return int(whole) * 100 + int(fraction.ljust(2, "0"))


def _percentage_in_cents(amount_cents: int, basis_points: int) -> int:
    # Add half the divisor before integer division to round half a cent up.
    return (amount_cents * basis_points + 5_000) // 10_000


def _format_cents(amount_cents: int) -> str:
    whole, cents = divmod(amount_cents, 100)
    return f"{whole}.{cents:02d}"


def quote(subtotal: str, discount_percent: str, delivery: str) -> dict[str, str]:
    """Calculate an order quote according to SPEC.md."""
    subtotal_cents = _parse_hundredths(subtotal, "subtotal")
    discount_basis_points = _parse_hundredths(discount_percent, "discount_percent")
    if discount_basis_points > 10_000:
        raise ValueError("discount_percent")
    if not isinstance(delivery, str) or delivery not in ("pickup", "ship"):
        raise ValueError("delivery")

    discount_cents = _percentage_in_cents(subtotal_cents, discount_basis_points)
    net_cents = subtotal_cents - discount_cents
    shipping_cents = 500 if delivery == "ship" and net_cents < 5_000 else 0
    service_fee_cents = _percentage_in_cents(net_cents, 250)  # 2.5%
    total_cents = net_cents + shipping_cents + service_fee_cents

    return {
        "subtotal": _format_cents(subtotal_cents),
        "discount": _format_cents(discount_cents),
        "net": _format_cents(net_cents),
        "shipping": _format_cents(shipping_cents),
        "service_fee": _format_cents(service_fee_cents),
        "total": _format_cents(total_cents),
    }
