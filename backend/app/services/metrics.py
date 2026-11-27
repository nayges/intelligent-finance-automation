"""Dashboard metrics, derived only from stored records with deterministic arithmetic.

Labour capacity is time that could be redirected, not cash savings; cash savings are never claimed here.
"""
from __future__ import annotations

import math
import statistics
from collections import Counter
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..models import AuditEvent, Invoice, InvoiceException
from .money import fmt


def _pct(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def first_findings(db: Session) -> dict[int, list[str]]:
    """Exception codes raised by the first (system) evaluation of each invoice, from the audit trail."""
    out: dict[int, list[str]] = {}
    for ev in db.scalars(select(AuditEvent).where(AuditEvent.action == "invoice.evaluated").order_by(AuditEvent.id)):
        if ev.invoice_id not in out:
            out[ev.invoice_id] = ev.details.get("findings", [])
    return out


def compute(db: Session, s: Settings) -> dict:
    invoices = db.scalars(select(Invoice).order_by(Invoice.id)).all()
    n = len(invoices)
    excs = db.scalars(select(InvoiceException)).all()
    status = Counter(i.status for i in invoices)
    methods = Counter(i.extraction_method for i in invoices)
    with_blocking = {e.invoice_id for e in excs if e.severity == "blocking"}
    open_by_code = Counter(e.code for e in excs if e.status == "open")
    overridden = Counter(e.code for e in excs if e.status == "overridden")
    touchless = [i for i in invoices if i.id not in with_blocking and not i.corrected_by]
    times = sorted(i.processing_ms for i in invoices if i.processing_ms is not None)

    def sums(rows):
        out: dict[str, Decimal] = {}
        for i in rows:
            if i.currency and i.total is not None:
                out[i.currency] = out.get(i.currency, Decimal(0)) + i.total
        return {k: fmt(v) for k, v in sorted(out.items())}

    dup = [i for i in invoices if i.duplicate_of_id]
    manual_min = n * s.manual_minutes_per_invoice
    review_min = len(with_blocking) * s.review_minutes_per_exception + n * 1.0  # 1 min/invoice for approval review
    capacity_h = max(0.0, (manual_min - review_min) / 60)
    approved_at = {}
    for ev in db.scalars(select(AuditEvent).where(AuditEvent.action == "invoice.approved").order_by(AuditEvent.id)):
        if ev.details.get("status_after") == "approved":
            approved_at[ev.invoice_id] = ev.at
    cycle = [(approved_at[i.id] - i.created_at).total_seconds() / 3600 for i in invoices if i.id in approved_at]
    return {
        "invoices": n,
        "by_status": dict(status),
        "by_extraction_method": dict(methods),
        "exception_rate": _pct(len(with_blocking), n),
        "invoices_with_blocking_exceptions": len(with_blocking),
        "open_exceptions": sum(open_by_code.values()),
        "open_exceptions_by_code": dict(open_by_code.most_common()),
        "overridden_exceptions_by_code": dict(overridden),
        "touchless_rate": _pct(len(touchless), n),
        "processing_ms": {"median": round(statistics.median(times), 1) if times else None,
                          "p95": round(times[max(0, math.ceil(len(times) * 0.95) - 1)], 1) if times else None,
                          "max": round(times[-1], 1) if times else None, "n": len(times)},
        "amounts": {"awaiting_approval": sums(i for i in invoices if i.status in ("ready_for_approval", "partially_approved")),
                    "approved_not_exported": sums(i for i in invoices if i.status == "approved"),
                    "exported": sums(i for i in invoices if i.status == "exported"),
                    "in_review": sums(i for i in invoices if i.status == "needs_review"),
                    "duplicates_flagged": sums(dup)},
        "duplicates_flagged": len(dup),
        "approval_cycle_hours_median": round(statistics.median(cycle), 3) if cycle else None,
        "labor_capacity": {
            "kind": "estimate: capacity, not cash savings",
            "hours": round(capacity_h, 2),
            "value_at_hourly_cost": f"{capacity_h * s.clerk_hourly_cost:.2f}",
            "formula": "(invoices × manual_minutes_per_invoice − invoices_with_blocking_exceptions × review_minutes_per_exception − invoices × 1 min approval review) / 60",
            "assumptions": {"manual_minutes_per_invoice": s.manual_minutes_per_invoice,
                            "review_minutes_per_exception": s.review_minutes_per_exception, "clerk_hourly_cost": s.clerk_hourly_cost},
            "cash_savings": None,
            "note": "Cash savings are not claimed: they only exist if paid hours or overtime actually change.",
        },
        "payments_made": 0,
    }
