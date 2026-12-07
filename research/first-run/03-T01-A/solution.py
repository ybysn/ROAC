import re


_NUMBER = re.compile(r"[0-9]{1,8}(\.[0-9]{1,2})?")


def _parse_hundredths(value: str, name: str) -> int:
    if not isinstance(value, str) or _NUMBER.fullmatch(value) is None:
        raise ValueError(name)

    whole, _, fraction = value.partition(".")
    return int(whole) * 100 + int(fraction.ljust(2, "0"))


def _format_cents(amount: int) -> str:
    whole, cents = divmod(amount, 100)
    return f"{whole}.{cents:02d}"


def quote(subtotal: str, discount_percent: str, delivery: str) -> dict[str, str]:
    """Calculate an order quote according to SPEC.md."""
    subtotal_cents = _parse_hundredths(subtotal, "subtotal")
    discount_hundredths = _parse_hundredths(discount_percent, "discount_percent")
    if discount_hundredths > 10_000:
        raise ValueError("discount_percent")
    if not isinstance(delivery, str) or delivery not in ("pickup", "ship"):
        raise ValueError("delivery")

    # Add half the divisor before flooring to round up at half a cent.
    discount = (subtotal_cents * discount_hundredths + 5_000) // 10_000
    net = subtotal_cents - discount
    shipping = 500 if delivery == "ship" and net < 5_000 else 0
    # The 2.5% service fee is one fortieth of the net amount.
    service_fee = (net + 20) // 40
    total = net + shipping + service_fee

    return {
        "subtotal": _format_cents(subtotal_cents),
        "discount": _format_cents(discount),
        "net": _format_cents(net),
        "shipping": _format_cents(shipping),
        "service_fee": _format_cents(service_fee),
        "total": _format_cents(total),
    }
