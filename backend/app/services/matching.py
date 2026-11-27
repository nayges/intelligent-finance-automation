"""Two-way PO matching (invoice ↔ purchase order): vendor, currency, line description, unit price tolerance, remaining quantity.

There is no goods-receipt data in this demo, so three-way matching is out of scope (documented limitation).
"""
from __future__ import annotations

import re
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import Invoice, LineItem, PurchaseOrder
from .money import fmt
from .validation import Finding


def norm_po(po: str | None) -> str | None:
    if not po:
        return None
    m = re.search(r"(\d{3,8})", po.upper().replace("O", "0"))
    return f"PO-{m.group(1)}" if m else None


def _desc(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def consumed_quantity(db: Session, po_line_id: int, inv: Invoice) -> Decimal:
    """Quantity already claimed on a PO line by other live invoices (earlier pending ones, or any approved/exported)."""
    q = (select(func.coalesce(func.sum(LineItem.quantity), 0)).join(Invoice, LineItem.invoice_id == Invoice.id)
         .where(LineItem.po_line_id == po_line_id, Invoice.id != inv.id, Invoice.status != "rejected", Invoice.duplicate_of_id.is_(None),
                or_(Invoice.id < inv.id, Invoice.status.in_(("approved", "exported")))))
    return Decimal(db.scalar(q) or 0)


def match_invoice(db: Session, inv: Invoice, s: Settings) -> tuple[str, int | None, dict, list[Finding]]:
    findings: list[Finding] = []
    po_number = norm_po(inv.po_number)
    for ln in inv.lines:
        ln.po_line_id = None
    if not po_number:
        findings.append(Finding("po_not_found", "The invoice does not reference a PO number."))
        return "no_po", None, {"reason": "no PO number on invoice"}, findings
    po = db.scalars(select(PurchaseOrder).where(PurchaseOrder.po_number == po_number)).first()
    if not po:
        findings.append(Finding("po_not_found", f"{po_number} does not exist in the purchase-order master."))
        return "no_po", None, {"po_number": po_number, "reason": "PO not found"}, findings
    if inv.vendor_id != po.vendor_id:
        findings.append(Finding("po_vendor_mismatch", f"{po.po_number} was issued to {po.vendor.name}, not to this vendor."))
    if inv.currency and inv.currency != po.currency:
        findings.append(Finding("currency_mismatch", f"Invoice is in {inv.currency} but {po.po_number} is in {po.currency}."))

    pct = s.price_tolerance_pct / Decimal(100)
    used: set[int] = set()
    lines_out = []
    for ln in inv.lines:
        best, score = None, 0.0
        for pl in po.lines:
            if pl.id in used:
                continue
            r = SequenceMatcher(None, _desc(ln.description), _desc(pl.description)).ratio()
            if r > score:
                best, score = pl, r
        row = {"line_no": ln.line_no, "description": ln.description, "invoice_qty": str(ln.quantity), "invoice_price": fmt(ln.unit_price)}
        if not best or score < 0.6:
            findings.append(Finding("po_line_unmatched", f"Line {ln.line_no} '{ln.description[:60]}' has no matching line on {po.po_number}."))
            row.update(status="unmatched", similarity=round(score, 2))
            lines_out.append(row)
            continue
        used.add(best.id)
        ln.po_line_id = best.id
        tolerance = max(s.price_tolerance_abs, best.unit_price * pct)
        variance = ln.unit_price - best.unit_price
        remaining = best.quantity - consumed_quantity(db, best.id, inv)
        price_ok = abs(variance) <= tolerance
        qty_ok = ln.quantity <= remaining
        row.update(po_line_no=best.line_no, similarity=round(score, 2), po_price=fmt(best.unit_price), price_variance=fmt(variance),
                   price_variance_pct=f"{(variance / best.unit_price * 100) if best.unit_price else Decimal(0):.2f}",
                   tolerance=fmt(tolerance), po_qty=str(best.quantity), remaining_qty=str(remaining), price_ok=price_ok, qty_ok=qty_ok,
                   status="ok" if price_ok and qty_ok else "variance")
        if not price_ok:
            findings.append(Finding("po_price_variance", f"Line {ln.line_no}: unit price {fmt(ln.unit_price)} vs PO {fmt(best.unit_price)} (tolerance ±{fmt(tolerance)})."))
        if not qty_ok:
            findings.append(Finding("po_quantity_exceeded", f"Line {ln.line_no}: quantity {ln.quantity} exceeds the {remaining} remaining on {po.po_number} line {best.line_no}."))
        lines_out.append(row)
    status = "matched" if not findings else "mismatch"
    return status, po.id, {"po_number": po.po_number, "po_currency": po.currency, "lines": lines_out,
                           "tolerance": f"max({fmt(s.price_tolerance_abs)}, {s.price_tolerance_pct}%)"}, findings
