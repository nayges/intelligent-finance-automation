"""HTTP API. Every write is audited; consequential steps (override, approve, export) need a named human."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from .. import __version__
from ..config import Settings, get_settings
from ..db import get_session
from ..models import (Approval, AuditEvent, ExportBatch, Invoice, InvoiceException, Match, PurchaseOrder, Vendor)
from ..schemas import (ApprovalIn, ApprovalOut, ApprovalResult, AuditOut, DemoLoadIn, ExceptionOut, ExportIn, ExportOut, ExportResult,
                       IngestResult, InvoiceDetail, InvoicePage, InvoicePatch, InvoiceSummary, MatchIn, MatchOut, POOut, ResolveIn,
                       VendorIn, VendorOut)
from ..security import Actor, current_actor, require_roles, require_webhook, resolve_actor_name
from ..services import metrics as metrics_svc
from ..services.audit import audit
from ..services.evaluation import evaluate_run
from ..services.pipeline import evaluate, ingest, required_approvals
from ..services.rules import EXCEPTIONS
from ..services.workflow import correct_invoice, create_export, decide, resolve_exception
from ..seed import load_master_data, sample_dir

router = APIRouter(prefix="/api")
CLERK = require_roles("clerk", "controller")
APPROVER = require_roles("approver", "controller")
CONTROLLER = require_roles("controller")


def exc_out(e: InvoiceException) -> ExceptionOut:
    out = ExceptionOut.model_validate(e)
    sev, overridable, title = EXCEPTIONS.get(e.code, ("blocking", False, e.code))
    out.overridable, out.title = overridable, title
    return out


def summary(inv: Invoice, s: Settings, cls=InvoiceSummary, **extra):
    approved = sum(1 for a in inv.approvals if a.decision == "approved")
    match = inv.matches[-1] if inv.matches else None
    return cls.model_validate(inv).model_copy(update={
        "vendor_name": inv.vendor.name if inv.vendor else None,
        "open_exceptions": sum(1 for e in inv.exceptions if e.status == "open"),
        "blocking_open": sum(1 for e in inv.exceptions if e.status == "open" and e.severity == "blocking"),
        "match_status": match.status if match else None,
        "approvals_required": required_approvals(inv, s), "approvals_count": approved, **extra})


def detail(inv: Invoice, s: Settings) -> InvoiceDetail:
    match = inv.matches[-1] if inv.matches else None
    return summary(inv, s, InvoiceDetail, exceptions=[exc_out(e) for e in inv.exceptions],
                   match=MatchOut.model_validate(match) if match else None)


def get_invoice(db: Session, invoice_id: int) -> Invoice:
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(404, "Invoice not found")
    return inv


@router.get("/health", tags=["meta"])
def health(db: Session = Depends(get_session)):
    db.execute(text("select 1"))
    return {"status": "ok"}


@router.get("/meta", tags=["meta"])
def meta(s: Settings = Depends(get_settings)):
    return {"app": s.app_name, "version": __version__, "mode": s.app_mode, "demo": s.app_mode == "demo",
            "ocr": {"tesseract": bool(shutil.which(s.tesseract_cmd)), "pdftoppm": bool(shutil.which(s.pdftoppm_cmd)),
                    "min_confidence": s.min_ocr_confidence},
            "policy": {"currencies": sorted(s.currency_set), "price_tolerance": f"max({s.price_tolerance_abs}, {s.price_tolerance_pct}%)",
                       "second_approval_threshold": str(s.second_approval_threshold), "duplicate_window_days": s.duplicate_window_days},
            "payments": "not implemented: this system never pays; exports are journal CSVs with payment_status=not_paid",
            "exception_catalogue": {k: {"severity": v[0], "overridable": v[1], "title": v[2]} for k, v in EXCEPTIONS.items()}}


# ---------------------------------------------------------------- invoices
async def _read_upload(file: UploadFile, s: Settings) -> bytes:
    data = await file.read(s.max_upload_bytes + 1)
    if len(data) > s.max_upload_bytes:
        raise HTTPException(413, "File too large")
    return data


@router.post("/invoices", response_model=IngestResult, status_code=201, tags=["invoices"],
             summary="Upload an invoice document (PDF, image or text); runs OCR, extraction, validation and PO matching")
async def upload_invoice(file: UploadFile = File(...), uploaded_by: str | None = Form(default=None),
                         idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=100),
                         actor: Actor = Depends(CLERK), s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    data = await _read_upload(file, s)
    who = resolve_actor_name(actor, uploaded_by or "Dana Clerk")
    inv, created = ingest(db, data, file.filename or "upload", uploaded_by=who, channel="upload", s=s, idempotency_key=idempotency_key)
    db.commit()
    return IngestResult(created=created, invoice=detail(inv, s))


@router.post("/webhooks/invoices", response_model=IngestResult, status_code=201, tags=["invoices"],
             summary="Ingestion webhook for n8n (e-mail attachments); needs X-Webhook-Secret outside demo mode")
async def webhook_invoice(file: UploadFile = File(...), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=100),
                          _: str = Depends(require_webhook), s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    data = await _read_upload(file, s)
    inv, created = ingest(db, data, file.filename or "attachment", uploaded_by="n8n-intake", channel="webhook", s=s, idempotency_key=idempotency_key)
    db.commit()
    return IngestResult(created=created, invoice=detail(inv, s))


@router.get("/invoices", response_model=InvoicePage, tags=["invoices"])
def list_invoices(status: str | None = None, q: str | None = Query(default=None, max_length=100), limit: int = Query(100, ge=1, le=500),
                  offset: int = Query(0, ge=0), _: Actor = Depends(current_actor), s: Settings = Depends(get_settings),
                  db: Session = Depends(get_session)):
    stmt = select(Invoice)
    if status:
        stmt = stmt.where(Invoice.status.in_(status.split(",")))
    if q:
        like = f"%{q}%"
        stmt = stmt.outerjoin(Vendor).where(or_(Invoice.invoice_number.ilike(like), Invoice.source_filename.ilike(like),
                                                 Invoice.po_number.ilike(like), Vendor.name.ilike(like), Invoice.vendor_name_raw.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.options(selectinload(Invoice.exceptions), selectinload(Invoice.approvals), selectinload(Invoice.matches),
                                   selectinload(Invoice.vendor)).order_by(Invoice.id).limit(limit).offset(offset)).all()
    return InvoicePage(items=[summary(i, s) for i in rows], total=total or 0)


@router.get("/invoices/{invoice_id}", response_model=InvoiceDetail, tags=["invoices"])
def read_invoice(invoice_id: int, _: Actor = Depends(current_actor), s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    return detail(get_invoice(db, invoice_id), s)


@router.get("/invoices/{invoice_id}/document", tags=["invoices"], summary="Download the original document (as an attachment)")
def invoice_document(invoice_id: int, _: Actor = Depends(current_actor), s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    from ..services.pipeline import upload_dir

    inv = get_invoice(db, invoice_id)
    path = upload_dir(s) / (inv.storage_path or "")
    if not inv.storage_path or not path.is_file():
        raise HTTPException(404, "Original document is not stored on this server")
    return Response(path.read_bytes(), media_type=inv.content_type,
                    headers={"Content-Disposition": f'attachment; filename="invoice-{inv.id}{Path(inv.storage_path).suffix}"'})


@router.patch("/invoices/{invoice_id}", response_model=InvoiceDetail, tags=["invoices"],
              summary="Human correction of extracted fields; re-runs validation and matching, invalidates prior approvals")
def patch_invoice(invoice_id: int, body: InvoicePatch, actor: Actor = Depends(CLERK), s: Settings = Depends(get_settings),
                  db: Session = Depends(get_session)):
    inv = get_invoice(db, invoice_id)
    who = resolve_actor_name(actor, body.actor)
    changes = body.model_dump(exclude_unset=True, exclude={"actor"})
    if "lines" in changes and changes["lines"] is not None:
        changes["lines"] = [ln for ln in changes["lines"]]
    correct_invoice(db, inv, changes, who, s)
    db.commit()
    return detail(inv, s)


@router.post("/invoices/{invoice_id}/match", response_model=MatchOut, tags=["invoices"],
             summary="(Re)run PO matching and validation for an invoice")
def match(invoice_id: int, body: MatchIn | None = None, actor: Actor = Depends(CLERK), s: Settings = Depends(get_settings),
          db: Session = Depends(get_session)):
    inv = get_invoice(db, invoice_id)
    body = body or MatchIn()
    who = resolve_actor_name(actor, body.actor or "Dana Clerk")
    if body.po_number and body.po_number != inv.po_number:
        correct_invoice(db, inv, {"po_number": body.po_number}, who, s)
    else:
        evaluate(db, inv, actor=who, s=s)
    db.commit()
    return MatchOut.model_validate(inv.matches[-1])


# ---------------------------------------------------------------- exceptions
@router.get("/exceptions", response_model=list[ExceptionOut], tags=["exceptions"])
def list_exceptions(status: str | None = "open", code: str | None = None, invoice_id: int | None = None, _: Actor = Depends(current_actor),
                    db: Session = Depends(get_session)):
    stmt = select(InvoiceException).order_by(InvoiceException.id)
    if status:
        stmt = stmt.where(InvoiceException.status.in_(status.split(",")))
    if code:
        stmt = stmt.where(InvoiceException.code == code)
    if invoice_id:
        stmt = stmt.where(InvoiceException.invoice_id == invoice_id)
    return [exc_out(e) for e in db.scalars(stmt.limit(1000))]


@router.post("/exceptions/{exception_id}/resolve", response_model=ExceptionOut, tags=["exceptions"],
             summary="Override an overridable exception with a written justification (audited)")
def resolve(exception_id: int, body: ResolveIn, actor: Actor = Depends(APPROVER), s: Settings = Depends(get_settings),
            db: Session = Depends(get_session)):
    exc = db.get(InvoiceException, exception_id)
    if not exc:
        raise HTTPException(404, "Exception not found")
    resolve_exception(db, exc, resolve_actor_name(actor, body.actor), body.note, s)
    db.commit()
    return exc_out(exc)


# ---------------------------------------------------------------- approvals
@router.post("/approvals", response_model=ApprovalResult, tags=["approvals"],
             summary="Approve or reject an invoice (separation of duties; two approvers above the threshold)")
def approve(body: ApprovalIn, actor: Actor = Depends(APPROVER), s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    inv = get_invoice(db, body.invoice_id)
    a, created = decide(db, inv, resolve_actor_name(actor, body.approver), body.decision, body.comment, s)
    db.commit()
    return ApprovalResult(created=created, approval=ApprovalOut.model_validate(a), invoice_status=inv.status,
                          approvals_required=required_approvals(inv, s), approvals_count=sum(1 for x in inv.approvals if x.decision == "approved"))


@router.get("/approvals", response_model=list[ApprovalOut], tags=["approvals"])
def list_approvals(invoice_id: int | None = None, _: Actor = Depends(current_actor), db: Session = Depends(get_session)):
    stmt = select(Approval).order_by(Approval.id.desc())
    if invoice_id:
        stmt = stmt.where(Approval.invoice_id == invoice_id)
    return db.scalars(stmt.limit(500)).all()


# ---------------------------------------------------------------- exports
@router.post("/exports", response_model=ExportResult, status_code=201, tags=["exports"],
             summary="Export all approved, not-yet-exported invoices as a balanced journal CSV (no payment is made)")
def export(body: ExportIn, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=100),
           actor: Actor = Depends(CONTROLLER), s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    batch, created = create_export(db, resolve_actor_name(actor, body.actor), body.idempotency_key or idempotency_key, s)
    db.commit()
    return ExportResult(created=created, export=ExportOut.model_validate(batch))


@router.get("/exports", response_model=list[ExportOut], tags=["exports"])
def list_exports(_: Actor = Depends(current_actor), db: Session = Depends(get_session)):
    return db.scalars(select(ExportBatch).order_by(ExportBatch.id.desc())).all()


@router.get("/exports/{export_id}/csv", tags=["exports"], summary="Download an export batch as CSV")
def export_csv(export_id: int, actor: Actor = Depends(current_actor), db: Session = Depends(get_session)):
    b = db.get(ExportBatch, export_id)
    if not b:
        raise HTTPException(404, "Export not found")
    audit(db, actor.name or "demo user", "export.downloaded", "export", b.id, None)
    db.commit()
    return Response(b.csv_text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="ap-journal-batch-{b.id}.csv"', "X-Content-SHA256": b.csv_sha256})


# ---------------------------------------------------------------- master data
@router.get("/vendors", response_model=list[VendorOut], tags=["master data"])
def vendors(_: Actor = Depends(current_actor), db: Session = Depends(get_session)):
    return db.scalars(select(Vendor).order_by(Vendor.code)).all()


@router.post("/vendors", response_model=VendorOut, status_code=201, tags=["master data"])
def create_vendor(body: VendorIn, actor: Actor = Depends(CONTROLLER), db: Session = Depends(get_session)):
    if db.scalars(select(Vendor).where(Vendor.code == body.code)).first():
        raise HTTPException(409, "Vendor code already exists")
    v = Vendor(**body.model_dump(exclude={"actor"}))
    db.add(v)
    db.flush()
    audit(db, resolve_actor_name(actor, body.actor), "vendor.created", "vendor", v.id, None, code=v.code, name=v.name)
    db.commit()
    return v


@router.get("/purchase-orders", response_model=list[POOut], tags=["master data"])
def purchase_orders(_: Actor = Depends(current_actor), db: Session = Depends(get_session)):
    return db.scalars(select(PurchaseOrder).options(selectinload(PurchaseOrder.lines)).order_by(PurchaseOrder.po_number)).all()


# ---------------------------------------------------------------- audit, metrics, evaluation
@router.get("/audit", response_model=list[AuditOut], tags=["audit"])
def audit_log(invoice_id: int | None = None, action: str | None = None, limit: int = Query(200, ge=1, le=2000),
              _: Actor = Depends(current_actor), db: Session = Depends(get_session)):
    stmt = select(AuditEvent).order_by(AuditEvent.id.desc())
    if invoice_id:
        stmt = stmt.where(AuditEvent.invoice_id == invoice_id)
    if action:
        stmt = stmt.where(AuditEvent.action.startswith(action))
    return db.scalars(stmt.limit(limit)).all()


@router.get("/metrics", tags=["metrics"])
def metrics(_: Actor = Depends(current_actor), s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    return metrics_svc.compute(db, s)


@router.get("/evaluation", tags=["metrics"], summary="Accuracy of the demo run against the synthetic ground truth")
def evaluation(_: Actor = Depends(current_actor), s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    names = {v["name"] for v in json.loads((sample_dir(s) / "master_data.json").read_text(encoding="utf-8"))["vendors"]}
    return evaluate_run(db, sample_dir(s), names)


# ---------------------------------------------------------------- demo
def _demo_only(s: Settings):
    if s.app_mode != "demo":
        raise HTTPException(404, "Not found")


@router.post("/demo/load", tags=["demo"], summary="Demo only: load fictional master data and ingest the 50 synthetic invoices")
def demo_load(body: DemoLoadIn | None = None, s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    _demo_only(s)
    from ..seed import ingest_samples

    who = (body.actor if body and body.actor else "Dana Clerk")
    load_master_data(db, s)
    created = ingest_samples(db, s, uploaded_by=who) if (body is None or body.include_invoices) else 0
    db.commit()
    return {"ingested": created, "invoices": db.scalar(select(func.count(Invoice.id)))}


@router.post("/demo/reset", tags=["demo"], summary="Demo only: delete all data (TRUNCATE, including the audit trail)")
def demo_reset(s: Settings = Depends(get_settings), db: Session = Depends(get_session)):
    _demo_only(s)
    from ..seed import truncate_all

    truncate_all(db)
    db.commit()
    return {"status": "reset"}
