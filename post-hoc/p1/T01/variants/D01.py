import re
from decimal import Decimal, ROUND_HALF_UP, localcontext


FORMAT = re.compile(r"[0-9]{1,8}(\.[0-9]{1,2})?")
CENT = Decimal("0.01")


def money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def parse(value, field):
    if not isinstance(value, str) or not FORMAT.fullmatch(value):
        raise ValueError(field)
    return Decimal(value)


def quote(subtotal, discount_percent, delivery):
    subtotal = parse(subtotal, "subtotal")
    rate = parse(discount_percent, "discount_percent")
    if rate > Decimal("100"):
        raise ValueError("discount_percent")
    if not isinstance(delivery, str) or delivery not in ("pickup", "ship"):
        raise ValueError("delivery")
    with localcontext() as context:
        context.prec = 28
        discount = (subtotal * rate / 100).quantize(CENT, rounding='ROUND_HALF_EVEN')
        net = subtotal - discount
        shipping = Decimal("5") if delivery == "ship" and net < 50 else Decimal("0")
        fee = money(net * Decimal("0.025"))
        return {
            "subtotal": f"{subtotal:.2f}",
            "discount": f"{discount:.2f}",
            "net": f"{net:.2f}",
            "shipping": f"{shipping:.2f}",
            "service_fee": f"{fee:.2f}",
            "total": f"{net + shipping + fee:.2f}",
        }
