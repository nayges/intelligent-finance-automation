"""Human steps: corrections, exception resolution, approvals (separation of duties), accounting export.

There is deliberately no payment function anywhere in this code base: export produces a journal CSV for a person to
import into the accounting system; every row carries payment_status=not_paid.
"""
from __future__ import annotations

import csv
import hashlib
import io
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import Approval, ExportBatch, Invoice, InvoiceException, LineItem
from .audit import audit
from .money import fmt, q2
from .pipeline import evaluate, refresh_status, required_approvals
from .rules import EXCEPTIONS

EDITABLE = ("vendor_id", "invoice_number", "invoice_date", "due_date", "po_number", "currency", "subtotal", "tax_amount", "total")
AP_ACCOUNT = "2000"
TAX_ACCOUNT = "1350"
CSV_COLUMNS = ["batch_id", "journal_ref", "invoice_id", "vendor_code", "vendor_name", "vendor_invoice_number", "invoice_date", "due_date",
               "currency", "account", "description", "debit", "credit", "po_number", "approved_by", "payment_status"]


def correct_invoice(db: Session, inv: Invoice, changes: dict, actor: str, s: Settings) -> Invoice:
    if inv.status in ("approved", "exported", "rejected"):
        raise HTTPException(409, f"Invoice is {inv.status}; corrections are not allowed")
    changed = {}
    for k in EDITABLE:
        if k in changes:
            old = getattr(inv, k)
            new = changes[k]
            if k in ("subtotal", "tax_amount", "total") and new is not None:
                new = q2(new)
            if k == "currency" and new:
                new = new.upper()
            if old != new:
                setattr(inv, k, new)
                changed[k] = {"from": fmt(old) if isinstance(old, Decimal) else (str(old) if old is not None else None),
                              "to": fmt(new) if isinstance(new, Decimal) else (str(new) if new is not None else None)}
    if "vendor_id" in changed:
        from ..models import Vendor

        inv.vendor = db.get(Vendor, inv.vendor_id) if inv.vendor_id else None
        if inv.vendor_id and inv.vendor is None:
            raise HTTPException(422, "Unknown vendor_id")
    if changes.get("lines") is not None:
        inv.lines.clear()
        db.flush()
        for i, ln in enumerate(changes["lines"], 1):
            inv.lines.append(LineItem(line_no=i, description=ln["description"], quantity=Decimal(ln["quantity"]),
                                      unit_price=Decimal(ln["unit_price"]), amount=q2(ln["amount"])))
        changed["lines"] = {"to": len(changes["lines"])}
    if not changed:
        return inv
    if actor not in inv.corrected_by:
        inv.corrected_by = [*inv.corrected_by, actor]
    fc = dict(inv.field_confidence)
    for k in changed:
        fc[k if k != "vendor_id" else "vendor"] = 1.0
    fc["_manual_fields"] = sorted(set(fc.get("_manual_fields", [])) | set(changed))
    inv.field_confidence = fc
    for a in list(inv.approvals):
        audit(db, actor, "approval.invalidated", "approval", a.id, inv.id, approver=a.approver, reason="invoice corrected")
        inv.approvals.remove(a)
    audit(db, actor, "invoice.corrected", "invoice", inv.id, inv.id, changes=changed)
    db.flush()
    evaluate(db, inv, actor=actor, s=s)
    return inv


def resolve_exception(db: Session, exc: InvoiceException, actor: str, note: str, s: Settings) -> InvoiceException:
    inv = exc.invoice
    if exc.status != "open":
        raise HTTPException(409, f"Exception is already {exc.status}")
    if inv.status in ("approved", "exported", "rejected"):
        raise HTTPException(409, f"Invoice is {inv.status}")
    severity, overridable, _ = EXCEPTIONS[exc.code]
    if not overridable:
        raise HTTPException(422, f"'{exc.code}' cannot be overridden: correct the invoice fields or reject the invoice")
    if severity == "blocking" and actor == inv.uploaded_by:
        raise HTTPException(403, "The person who uploaded the invoice cannot override its blocking exceptions")
    if len(note.strip()) < 10:
        raise HTTPException(422, "A justification of at least 10 characters is required")
    exc.status = "overridden"
    exc.resolved_by, exc.resolution_note, exc.resolved_at = actor, note.strip()[:500], datetime.now(timezone.utc)
    audit(db, actor, "exception.overridden", "exception", exc.id, inv.id, code=exc.code, note=exc.resolution_note)
    refresh_status(inv, s)
    db.flush()
    return exc


def decide(db: Session, inv: Invoice, approver: str, decision: str, comment: str | None, s: Settings) -> tuple[Approval, bool]:
    existing = next((a for a in inv.approvals if a.approver == approver), None)
    if existing:
        if existing.decision == decision:
            return existing, False  # idempotent retry
        raise HTTPException(409, f"{approver} already recorded '{existing.decision}' on this invoice")
    if approver == inv.uploaded_by or approver in (inv.corrected_by or []):
        raise HTTPException(403, "Separation of duties: the uploader or a person who corrected this invoice cannot approve or reject it")
    if decision == "rejected":
        if inv.status in ("approved", "exported", "rejected"):
            raise HTTPException(409, f"Invoice is already {inv.status}")
        if not comment or len(comment.strip()) < 5:
            raise HTTPException(422, "A reason is required to reject an invoice")
    elif inv.status not in ("ready_for_approval", "partially_approved"):
        open_codes = sorted({e.code for e in inv.exceptions if e.status == "open" and e.severity == "blocking"})
        why = f"open blocking exceptions: {', '.join(open_codes)}" if open_codes else f"status is {inv.status}"
        raise HTTPException(409, f"Invoice cannot be approved ({why})")
    level = sum(1 for a in inv.approvals if a.decision == "approved") + 1
    a = Approval(approver=approver, decision=decision, level=level, comment=(comment or None), amount_snapshot=inv.total)
    inv.approvals.append(a)
    if decision == "rejected":
        inv.status = "rejected"
    else:
        refresh_status(inv, s)
    db.flush()
    audit(db, approver, f"invoice.{decision}", "approval", a.id, inv.id, level=level, required=required_approvals(inv, s),
          amount=fmt(inv.total), currency=inv.currency, status_after=inv.status)
    return a, True


def _cell(v: str | None) -> str:
    """Neutralise spreadsheet formula injection in text cells (OWASP CSV injection)."""
    v = "" if v is None else str(v)
    return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def create_export(db: Session, actor: str, idempotency_key: str | None, s: Settings) -> tuple[ExportBatch, bool]:
    if idempotency_key:
        prior = db.scalars(select(ExportBatch).where(ExportBatch.idempotency_key == idempotency_key)).first()
        if prior:
            return prior, False
    invoices = db.scalars(select(Invoice).where(Invoice.status == "approved", Invoice.export_batch_id.is_(None)).order_by(Invoice.id).with_for_update()).all()
    if not invoices:
        raise HTTPException(422, "No approved invoices are waiting for export")
    batch = ExportBatch(idempotency_key=idempotency_key, created_by=actor, invoice_count=0, row_count=0, totals={}, csv_text="", csv_sha256="")
    db.add(batch)
    db.flush()
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    totals: dict[str, Decimal] = {}
    rows = 0
    for inv in invoices:
        v = inv.vendor
        approved_by = ";".join(a.approver for a in inv.approvals if a.decision == "approved")
        base = [batch.id, f"AP-{batch.id}-{inv.id}", inv.id, _cell(v.code), _cell(v.name), _cell(inv.invoice_number), inv.invoice_date.isoformat(),
                inv.due_date.isoformat() if inv.due_date else "", inv.currency]
        tail = [_cell(inv.po_number), _cell(approved_by), "not_paid"]
        debit_sum = Decimal(0)
        for ln in inv.lines:
            w.writerow(base + [v.gl_account, _cell(ln.description), fmt(ln.amount), "0.00"] + tail)
            debit_sum += ln.amount
            rows += 1
        tax = inv.tax_amount or Decimal(0)
        if tax:
            w.writerow(base + [TAX_ACCOUNT, _cell(f"{inv.tax_label or 'Tax'} recoverable"), fmt(tax), "0.00"] + tail)
            debit_sum += tax
            rows += 1
        if q2(debit_sum) != q2(inv.total):
            raise HTTPException(409, f"Invoice #{inv.id} journal does not balance ({fmt(debit_sum)} vs {fmt(inv.total)}); export aborted")
        w.writerow(base + [AP_ACCOUNT, _cell(f"AP {v.name}"), "0.00", fmt(inv.total)] + tail)
        rows += 1
        totals[inv.currency] = totals.get(inv.currency, Decimal(0)) + inv.total
        inv.status = "exported"
        inv.export_batch_id = batch.id
        audit(db, actor, "invoice.exported", "invoice", inv.id, inv.id, batch_id=batch.id)
    text = buf.getvalue()
    batch.csv_text, batch.csv_sha256 = text, hashlib.sha256(text.encode()).hexdigest()
    batch.invoice_count, batch.row_count = len(invoices), rows
    batch.totals = {k: fmt(v) for k, v in sorted(totals.items())}
    audit(db, actor, "export.created", "export", batch.id, None, invoices=len(invoices), rows=rows, sha256=batch.csv_sha256, totals=batch.totals)
    db.flush()
    return batch, True
