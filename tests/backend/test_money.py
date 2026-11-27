"""Decimal arithmetic: parsing, rounding and exact sums (no floating-point drift)."""
from decimal import Decimal

import pytest

from app.services.money import fmt, parse_amount, q2


@pytest.mark.parametrize("raw,expected", [
    ("1,234.56", "1234.56"), ("1.234,56", "1234.56"), ("1 234,56", "1234.56"), ("1234", "1234"), ("12.5", "12.5"),
    ("0,99", "0.99"), ("1,680", "1680"), ("1.680", "1680"), ("-45.10", "-45.10"), ("CAD 3,810.00", "3810.00"),
    ("5.336,15 EUR", "5336.15"), ("1'234.50", "1234.50"), ("12,345,678.90", "12345678.90"),
])
def test_parse_amount_formats(raw, expected):
    assert parse_amount(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", ["", "n/a", None, "abc"])
def test_parse_amount_rejects_non_numbers(raw):
    assert parse_amount(raw) is None


def test_round_half_up_not_bankers_or_float():
    assert q2("0.125") == Decimal("0.13")
    assert q2("2.675") == Decimal("2.68")  # float round(2.675, 2) gives 2.67
    assert q2("2.665") == Decimal("2.67")
    assert q2(Decimal("-0.005")) == Decimal("-0.01")


def test_cent_sums_are_exact():
    total = sum((Decimal("0.10") for _ in range(1000)), Decimal(0))
    assert total == Decimal("100.00")
    acc = 0.0
    for _ in range(1000):
        acc += 0.10
    assert acc != 100.0  # what naive float accumulation does


def test_tax_calculations():
    assert q2(Decimal("936.00") * Decimal("0.13")) == Decimal("121.68")
    assert q2(Decimal("2657.50") * Decimal("0.05")) == Decimal("132.88")  # 132.875 rounds up
    assert q2(Decimal("5182.50") * Decimal("0.19")) == Decimal("984.68")  # 984.675 rounds up


def test_fmt():
    assert fmt(Decimal("5")) == "5.00"
    assert fmt(None) is None
