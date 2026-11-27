"""Decimal helpers. All money arithmetic uses Decimal with ROUND_HALF_UP to the cent; floats are never used."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
_NUM = re.compile(r"-?\d[\d.,' ]*\d|-?\d")


def q2(x: Decimal | int | str) -> Decimal:
    return Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP)


def parse_amount(text: str | None) -> Decimal | None:
    """Parse '1,234.56', '1.234,56', '1 234,56', '1234', "1'234.50" into Decimal. Returns None when not a number.

    Rule: when both separators appear, the right-most one is the decimal separator. When only one kind appears,
    it is a decimal separator only if exactly one or two digits follow its last occurrence.
    """
    if text is None:
        return None
    s = text.strip().replace("\u00a0", " ")
    m = _NUM.search(s)
    if not m:
        return None
    s = m.group(0).replace(" ", "").replace("'", "")
    neg = s.startswith("-")
    s = s.lstrip("-")
    last_dot, last_comma = s.rfind("."), s.rfind(",")
    if last_dot >= 0 and last_comma >= 0:
        dec = "." if last_dot > last_comma else ","
        thou = "," if dec == "." else "."
        s = s.replace(thou, "").replace(dec, ".")
    elif last_comma >= 0 or last_dot >= 0:
        sep = "," if last_comma >= 0 else "."
        tail = s[s.rfind(sep) + 1:]
        if len(tail) in (1, 2) and s.count(sep) == 1:
            s = s.replace(sep, ".")
        elif len(tail) == 3:
            s = s.replace(sep, "")
        else:
            s = s.replace(",", "") if sep == "," else s
    try:
        val = Decimal(s)
    except InvalidOperation:
        return None
    return -val if neg else val


def fmt(x: Decimal | None) -> str | None:
    return None if x is None else f"{q2(x):.2f}"
