"""Field, currency, tax and arithmetic validation plus duplicate detection. Pure Decimal arithmetic."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import Invoice
from .money import fmt, q2
from .rules import TAX_RULES

ISO_CCY = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True)
class Finding:
    code: str
    message: str


def norm_invoice_number(n: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (n or "").upper())


def validate_fields(inv: Invoice, s: Settings) -> list[Finding]:
    out: list[Finding] = []
    tol = s.amount_tolerance
    if not inv.invoice_number:
        out.append(Finding("missing_invoice_number", "No invoice number was found on the document."))
    if not inv.invoice_date:
        out.append(Finding("missing_invoice_date", "No invoice date was found."))
    if inv.total is None:
        out.append(Finding("missing_total", "No total was found."))
    if inv.subtotal is None:
        out.append(Finding("missing_subtotal", "No subtotal was found."))
    if not inv.lines:
        out.append(Finding("missing_lines", "No line items were found."))
    if inv.vendor_id is None:
        out.append(Finding("unknown_vendor", f"'{(inv.vendor_name_raw or '')[:80]}' does not match any vendor in the master data."))

    if not inv.currency:
        out.append(Finding("missing_currency", "No currency was found."))
    elif not ISO_CCY.match(inv.currency) or inv.currency not in s.currency_set:
        out.append(Finding("currency_invalid", f"Currency '{inv.currency}' is not one of the accepted currencies ({', '.join(sorted(s.currency_set))})."))
    elif inv.vendor is not None and inv.currency != inv.vendor.currency:
        out.append(Finding("currency_mismatch", f"Invoice is in {inv.currency} but vendor {inv.vendor.code} bills in {inv.vendor.currency}."))

    # Line arithmetic
    bad_lines = [ln.line_no for ln in inv.lines if abs(q2(ln.quantity * ln.unit_price) - ln.amount) > tol]
    if bad_lines:
        out.append(Finding("line_sum_mismatch", f"Quantity × unit price ≠ amount on line(s) {', '.join(map(str, bad_lines))}."))
    elif inv.lines and inv.subtotal is not None:
        line_sum = q2(sum((ln.amount for ln in inv.lines), Decimal(0)))
        if abs(line_sum - inv.subtotal) > tol:
            out.append(Finding("line_sum_mismatch", f"Line amounts add up to {fmt(line_sum)} but the subtotal is {fmt(inv.subtotal)}."))

    # Tax
    if inv.subtotal is not None:
        rule = TAX_RULES.get((inv.vendor.country, inv.vendor.region or "")) if inv.vendor else None
        tax = inv.tax_amount if inv.tax_amount is not None else Decimal(0)
        if rule:
            label, rate = rule
            expected = q2(inv.subtotal * rate)
            if abs(expected - tax) > tol:
                out.append(Finding("tax_mismatch", f"{label} at {rate * 100:.0f}% of {fmt(inv.subtotal)} is {fmt(expected)}, invoice shows {fmt(tax)}."))
        elif inv.tax_rate is not None:
            expected = q2(inv.subtotal * inv.tax_rate)
            if abs(expected - tax) > tol:
                out.append(Finding("tax_mismatch", f"Printed rate {inv.tax_rate * 100:.2f}% gives {fmt(expected)}, invoice shows {fmt(tax)}."))
            out.append(Finding("tax_rate_unverified", "No tax rule for this vendor's jurisdiction; only the printed rate was checked."))
        else:
            out.append(Finding("tax_rate_unverified", "No tax rule for this vendor's jurisdiction and no printed rate."))
        if inv.total is not None:
            expected_total = q2(inv.subtotal + tax)
            if abs(expected_total - inv.total) > tol:
                out.append(Finding("total_mismatch", f"Subtotal {fmt(inv.subtotal)} + tax {fmt(tax)} = {fmt(expected_total)}, invoice total is {fmt(inv.total)}."))

    if inv.invoice_date and inv.due_date and inv.due_date < inv.invoice_date:
        out.append(Finding("due_before_invoice_date", "Due date is before the invoice date."))
    if inv.ocr_confidence is not None and inv.ocr_confidence < s.min_ocr_confidence:
        out.append(Finding("low_ocr_confidence", f"Mean OCR confidence {inv.ocr_confidence:.0f} is below {s.min_ocr_confidence:.0f}."))
    return out


def find_duplicates(db: Session, inv: Invoice, s: Settings) -> tuple[list[Finding], int | None]:
    """Only earlier invoices count, so the original of a pair is never flagged by its own duplicate."""
    out: list[Finding] = []
    same_file = db.scalars(select(Invoice).where(Invoice.file_sha256 == inv.file_sha256, Invoice.id < inv.id).order_by(Invoice.id)).first()
    if same_file:
        out.append(Finding("duplicate_file", f"Identical file already received as invoice #{same_file.id} ({same_file.source_filename})."))
        return out, same_file.id
    if inv.vendor_id and inv.invoice_number:
        n = norm_invoice_number(inv.invoice_number)
        for other in db.scalars(select(Invoice).where(Invoice.vendor_id == inv.vendor_id, Invoice.id < inv.id, Invoice.status != "rejected")):
            if norm_invoice_number(other.invoice_number) == n:
                out.append(Finding("duplicate_invoice", f"Vendor invoice number {inv.invoice_number} already received as invoice #{other.id}."))
                return out, other.id
    if inv.vendor_id and inv.total is not None and inv.invoice_date:
        lo, hi = inv.invoice_date - timedelta(days=s.duplicate_window_days), inv.invoice_date + timedelta(days=s.duplicate_window_days)
        other = db.scalars(select(Invoice).where(Invoice.vendor_id == inv.vendor_id, Invoice.id < inv.id, Invoice.status != "rejected",
                                                 Invoice.total == inv.total, Invoice.invoice_date.between(lo, hi))).first()
        if other:
            out.append(Finding("possible_duplicate", f"Invoice #{other.id} from the same vendor has the same total {fmt(inv.total)} within {s.duplicate_window_days} days."))
    return out, None
