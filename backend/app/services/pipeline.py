"""Ingestion pipeline: document → text (PDF text / OCR) → structured fields → validation → duplicates → PO match → exceptions.

Never approves, exports or pays anything. A re-run (`evaluate`) is idempotent: the exception set is reconciled, not appended.
"""
from __future__ import annotations

import hashlib
import logging
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import BACKEND_DIR
from ..models import Invoice, InvoiceException, LineItem, Match
from .audit import audit
from .extraction import extract
from .matching import match_invoice
from .money import fmt
from .ocr import alnum_count, extract_text, sniff
from .rules import EXCEPTIONS
from .validation import Finding, find_duplicates, validate_fields
from .vendors import resolve_vendor

log = logging.getLogger("finance.ingest")
SUPPORTED = ("application/pdf", "image/png", "image/jpeg", "image/tiff", "text/plain")
LOCKED = ("approved", "exported", "rejected")
KEY_FIELDS = ("invoice_number", "invoice_date", "total", "subtotal", "currency", "po_number")


def upload_dir(s: Settings) -> Path:
    p = Path(s.upload_dir) if s.upload_dir else BACKEND_DIR / "var" / "uploads"
    p.mkdir(parents=True, exist_ok=True)
    return p


def ingest(db: Session, data: bytes, filename: str, *, uploaded_by: str, channel: str, s: Settings,
           idempotency_key: str | None = None) -> tuple[Invoice, bool]:
    """Returns (invoice, created). A repeated Idempotency-Key returns the original invoice without reprocessing."""
    if idempotency_key:
        existing = db.scalars(select(Invoice).where(Invoice.idempotency_key == idempotency_key)).first()
        if existing:
            return existing, False
    if not data:
        raise HTTPException(422, "Empty file")
    if len(data) > s.max_upload_bytes:
        raise HTTPException(413, "File too large")
    ctype = sniff(data, filename)
    if ctype not in SUPPORTED:
        raise HTTPException(415, "Unsupported file type: upload PDF, PNG, JPEG, TIFF or UTF-8 text")
    t0 = time.perf_counter()
    sha = hashlib.sha256(data).hexdigest()
    safe_name = Path(filename or "upload").name[:200]
    stored = upload_dir(s) / f"{sha}{Path(safe_name).suffix.lower()[:6]}"
    if not stored.exists():
        stored.write_bytes(data)

    et = extract_text(data, ctype, s)
    ex = extract(et.text, et.confidence) if et.text else None
    found = sum(1 for k in KEY_FIELDS if ex and getattr(ex, k) is not None)
    unreadable = et.method == "failed" or alnum_count(et.text) < s.min_text_chars or (found < 2)

    inv = Invoice(source_filename=safe_name, source_channel=channel, content_type=ctype, file_sha256=sha, storage_path=stored.name,
                  idempotency_key=idempotency_key, extraction_method=et.method, ocr_confidence=et.confidence, page_count=et.pages,
                  raw_text=et.text[:20000], uploaded_by=uploaded_by, corrected_by=[], status="received",
                  field_confidence={"_unreadable": unreadable, "_error": et.error}, extracted={})
    if ex and not unreadable:
        vendor, how = resolve_vendor(db, ex.vendor_name, ex.vendor_email, ex.tax_ids)
        inv.vendor_name_raw = ex.vendor_name
        inv.vendor = vendor
        inv.invoice_number = ex.invoice_number
        inv.invoice_date, inv.due_date = ex.invoice_date, ex.due_date
        inv.po_number = ex.po_number
        inv.currency = ex.currency
        inv.subtotal, inv.tax_amount, inv.total = ex.subtotal, ex.tax_amount, ex.total
        inv.tax_label, inv.tax_rate = ex.tax_label, ex.tax_rate
        inv.field_confidence = {**inv.field_confidence, **ex.confidence, "_vendor_match": how, "_currency_source": ex.currency_source}
        inv.extracted = {"vendor_name": ex.vendor_name, "vendor": vendor.name if vendor else None, "invoice_number": ex.invoice_number,
                         "invoice_date": str(ex.invoice_date) if ex.invoice_date else None, "due_date": str(ex.due_date) if ex.due_date else None,
                         "po_number": ex.po_number, "currency": ex.currency, "subtotal": fmt(ex.subtotal), "tax_amount": fmt(ex.tax_amount),
                         "total": fmt(ex.total), "line_count": len(ex.lines)}
        inv.lines = [LineItem(line_no=i, description=ln.description, quantity=ln.quantity, unit_price=ln.unit_price, amount=ln.amount)
                     for i, ln in enumerate(ex.lines, 1)]
    elif ex:
        inv.vendor_name_raw = ex.vendor_name
    db.add(inv)
    db.flush()
    audit(db, uploaded_by, "invoice.received", "invoice", inv.id, inv.id, filename=safe_name, sha256=sha, channel=channel,
          method=et.method, ocr_confidence=round(et.confidence, 1) if et.confidence is not None else None)
    evaluate(db, inv, actor="system", s=s)
    inv.processing_ms = round((time.perf_counter() - t0) * 1000, 1)
    log.info("invoice processed", extra={"invoice_id": inv.id, "method": et.method, "status": inv.status, "processing_ms": inv.processing_ms,
                                         "open_exceptions": sum(1 for e in inv.exceptions if e.status == "open")})
    return inv, True


def evaluate(db: Session, inv: Invoice, *, actor: str, s: Settings) -> Match | None:
    """(Re)run validation, duplicate detection and PO matching; reconcile exceptions; set status."""
    if inv.status in LOCKED:
        raise HTTPException(409, f"Invoice is {inv.status}; it can no longer be re-evaluated")
    findings: list[Finding] = []
    manual = bool(inv.corrected_by)
    match: Match | None = None
    if inv.field_confidence.get("_unreadable") and not manual:
        findings.append(Finding("unreadable", inv.field_confidence.get("_error") or
                                f"Too little legible text ({inv.extraction_method}, confidence {inv.ocr_confidence or 0:.0f})."))
        match = Match(invoice=inv, po_id=None, status="skipped", details={"reason": "document unreadable"}, triggered_by=actor)
    else:
        if inv.vendor_id is None and inv.raw_text:  # vendor master may have been extended since ingestion
            hint = extract(inv.raw_text)
            vendor, how = resolve_vendor(db, inv.vendor_name_raw or hint.vendor_name, hint.vendor_email, hint.tax_ids)
            if vendor:
                inv.vendor, inv.vendor_id = vendor, vendor.id
                inv.field_confidence = {**inv.field_confidence, "_vendor_match": how}
                audit(db, actor, "invoice.vendor_resolved", "invoice", inv.id, inv.id, vendor=vendor.code, how=how)
        findings += validate_fields(inv, s)
        dups, dup_of = find_duplicates(db, inv, s)
        findings += dups
        inv.duplicate_of_id = dup_of
        if dup_of:
            match = Match(invoice=inv, po_id=None, status="skipped", details={"reason": f"duplicate of invoice #{dup_of}"}, triggered_by=actor)
            for ln in inv.lines:
                ln.po_line_id = None
        else:
            status, po_id, details, mf = match_invoice(db, inv, s)
            codes = {f.code for f in findings}
            findings += [f for f in mf if f.code not in codes]
            match = Match(invoice=inv, po_id=po_id, status=status, details=details, triggered_by=actor)
    db.add(match)
    reconcile_exceptions(db, inv, findings, actor)
    refresh_status(inv, s)
    db.flush()
    audit(db, actor, "invoice.evaluated", "invoice", inv.id, inv.id, status=inv.status, match=match.status if match else None,
          findings=sorted({f.code for f in findings}))
    return match


def reconcile_exceptions(db: Session, inv: Invoice, findings: list[Finding], actor: str) -> None:
    now = datetime.now(timezone.utc)
    by_code: dict[str, Finding] = {}
    for f in findings:
        by_code.setdefault(f.code, f)
    for exc in inv.exceptions:
        if exc.status == "open" and exc.code not in by_code:
            exc.status, exc.resolved_by, exc.resolved_at = "resolved", f"{actor} (re-validation)", now
            exc.resolution_note = "Condition no longer present after re-validation"
            audit(db, actor, "exception.auto_resolved", "exception", exc.id, inv.id, code=exc.code)
    active = {e.code: e for e in inv.exceptions if e.status in ("open", "overridden")}
    for code, f in by_code.items():
        if code in active:
            active[code].message = f.message[:500]
            continue
        severity = EXCEPTIONS[code][0]
        e = InvoiceException(code=code, severity=severity, message=f.message[:500], status="open")
        inv.exceptions.append(e)
        db.flush()
        audit(db, actor, "exception.opened", "exception", e.id, inv.id, code=code, severity=severity)


def refresh_status(inv: Invoice, s: Settings) -> None:
    if inv.status in LOCKED:
        return
    blocking = any(e.status == "open" and e.severity == "blocking" for e in inv.exceptions)
    if blocking:
        inv.status = "needs_review"
        return
    approvals = [a for a in inv.approvals if a.decision == "approved"]
    needed = required_approvals(inv, s)
    if len(approvals) >= needed:
        inv.status = "approved"
    elif approvals:
        inv.status = "partially_approved"
    else:
        inv.status = "ready_for_approval"


def required_approvals(inv: Invoice, s: Settings) -> int:
    return 2 if (inv.total or Decimal(0)) > s.second_approval_threshold else 1
