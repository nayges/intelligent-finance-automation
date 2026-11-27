"""Structured extraction across layouts, number formats and OCR noise."""
from datetime import date
from decimal import Decimal

from app.services.extraction import clean_line, extract, parse_date

MODERN = """Quillon Office Supply Inc.
GST/HST No. 812345671RT0001
INVOICE
Invoice No: QOS-20260100
Invoice Date: 2026-10-01
Due Date: 2026-10-31
PO Number: PO-1001
Description | Qty | Unit Price | Amount
Ergonomic chair | 3 | 312.00 | 936.00
Subtotal: 936.00
HST (13%): 121.68
Total CAD: 1,057.68
"""

CLASSIC = """BRISKLANE LOGISTICS LTD.
Tax registration: 823456782RT0001
Invoice # BLL-20260119
Date: October 20, 2026
Payment due: November 19, 2026
Purchase Order: PO-1020
Currency: CAD
10 x Freight Vancouver-Toronto pallet @ 640.00 = 6,400.00
Sub-total 6,400.00
GST 5% 320.00
Amount Due (CAD) 6,720.00
"""

EMAIL = """From: Tidewell Software LLC <invoices@tidewell-software.example>
Subject: Invoice TWS-20260116
Invoice number: TWS-20260116
Invoice date: 17 October 2026
Due: 16 November 2026
Your PO: PO-1017
- Premium support, monthly: qty 2, unit 350.00, total 700.00
Subtotal: USD 700.00
Sales tax (0%): USD 0.00
Total due: USD 700.00
"""

EU = """Marlowe Print & Design GmbH
USt-IdNr. DE123456789
Rechnung / Invoice Nr.: MPD-20260104
Datum / Date: 05.10.2026
Fällig / Due: 04.11.2026
Bestellung / PO: PO-1005
Währung / Currency: EUR
1 | Trade show banner 3x2m | 4 | 420,00 | 1.680,00
2 | Brochures A4, 1000 pcs | 5 | 615,50 | 3.077,50
Zwischensumme / Subtotal: 4.757,50 EUR
MwSt 19%: 903,93 EUR
Gesamtbetrag / Total: 5.661,43 EUR
"""


def test_modern_layout():
    x = extract(MODERN)
    assert (x.vendor_name, x.invoice_number, x.invoice_date, x.due_date, x.po_number) == (
        "Quillon Office Supply Inc.", "QOS-20260100", date(2026, 10, 1), date(2026, 10, 31), "PO-1001")
    assert (x.currency, x.subtotal, x.tax_amount, x.total, x.tax_rate) == ("CAD", Decimal("936.00"), Decimal("121.68"), Decimal("1057.68"), Decimal("0.13"))
    assert "812345671RT0001" in x.tax_ids
    assert len(x.lines) == 1 and x.lines[0].quantity == 3 and x.lines[0].amount == Decimal("936.00")


def test_classic_layout_long_dates_and_qty_x_lines():
    x = extract(CLASSIC)
    assert x.invoice_number == "BLL-20260119" and x.invoice_date == date(2026, 10, 20) and x.due_date == date(2026, 11, 19)
    assert x.po_number == "PO-1020" and x.currency == "CAD" and x.currency_source == "label"
    assert x.lines[0].quantity == 10 and x.lines[0].unit_price == Decimal("640.00")
    assert x.total == Decimal("6720.00") and x.tax_amount == Decimal("320.00")


def test_email_layout():
    x = extract(EMAIL)
    assert x.vendor_name == "Tidewell Software LLC" and x.vendor_email == "invoices@tidewell-software.example"
    assert x.invoice_date == date(2026, 10, 17) and x.po_number == "PO-1017" and x.currency == "USD"
    assert x.total == Decimal("700.00") and x.tax_amount == Decimal("0.00") and len(x.lines) == 1


def test_eu_number_format_and_german_labels():
    x = extract(EU)
    assert x.invoice_number == "MPD-20260104" and x.invoice_date == date(2026, 10, 5) and x.due_date == date(2026, 11, 4)
    assert x.subtotal == Decimal("4757.50") and x.tax_amount == Decimal("903.93") and x.total == Decimal("5661.43")
    assert [l.amount for l in x.lines] == [Decimal("1680.00"), Decimal("3077.50")]
    assert x.currency == "EUR"


def test_missing_fields_are_none_not_guessed():
    x = extract("Some Vendor\nThank you for your business\nTotal: 100.00\n")
    assert x.invoice_number is None and x.invoice_date is None and x.po_number is None and x.currency is None
    assert x.confidence.get("invoice_number") is None


def test_currency_symbol_fallback():
    x = extract("Vendor\nInvoice No: A-100\nTotal: €1.200,00\n")
    assert x.currency == "EUR" and x.currency_source == "symbol"


def test_ocr_noise_cleanup_and_ocr_confusions():
    assert clean_line("Invoice # FCL-20260117 s") == "Invoice # FCL-20260117"
    assert clean_line("“Sub-total 5,400.00 : . a") == "Sub-total 5,400.00"
    assert clean_line("- Item: qty 1, unit 2.00, total 2.00") == "- Item: qty 1, unit 2.00, total 2.00"
    x = extract("FENNICK CONSULTING LTD\nInvoice # FCL~20260105\nPurchase Order: BO-1021\nDate: October: 12, 2026\n", ocr_confidence=80)
    assert x.invoice_number == "FCL-20260105" and x.po_number == "PO-1021" and x.invoice_date == date(2026, 10, 12)
    assert x.confidence["invoice_number"] == 0.8


def test_parse_date_variants():
    assert parse_date("2026-10-01") == date(2026, 10, 1)
    assert parse_date("05.10.2026") == date(2026, 10, 5)
    assert parse_date("October 6, 2026") == date(2026, 10, 6)
    assert parse_date("06 October 2026") == date(2026, 10, 6)
    assert parse_date("31.02.2026") is None
    assert parse_date("soon") is None


def test_tax_registration_line_is_not_a_tax_amount():
    x = extract("V\nTax registration: 823456782RT0001\nSubtotal: 10.00\nTotal: 10.00\n")
    assert x.tax_amount is None
