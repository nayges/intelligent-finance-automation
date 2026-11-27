"""Typed API schemas (pydantic v2). Money is serialised as decimal strings, never floats."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ActorName = Field(default=None, max_length=120, pattern=r"^[A-Za-z][A-Za-z .'\-]{1,119}$",
                  description="Demo mode only: who is acting. Ignored in production, where the API key determines the actor.")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class VendorOut(ORM):
    id: int
    code: str
    name: str
    tax_id: str | None
    country: str
    region: str | None
    currency: str
    gl_account: str
    email: str | None


class VendorIn(BaseModel):
    code: str = Field(pattern=r"^[A-Z0-9\-]{2,20}$")
    name: str = Field(min_length=2, max_length=200)
    tax_id: str | None = Field(default=None, max_length=40)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    region: str | None = Field(default=None, max_length=10)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    gl_account: str = Field(pattern=r"^\d{4,10}$")
    email: str | None = Field(default=None, max_length=200)
    actor: str | None = ActorName


class POLineOut(ORM):
    id: int
    line_no: int
    description: str
    quantity: Decimal
    unit_price: Decimal


class POOut(ORM):
    id: int
    po_number: str
    vendor_id: int
    currency: str
    issued_on: date | None
    status: str
    lines: list[POLineOut]


class LineItemOut(ORM):
    id: int
    line_no: int
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    po_line_id: int | None


class ExceptionOut(ORM):
    id: int
    invoice_id: int
    code: str
    severity: str
    message: str
    status: str
    resolved_by: str | None
    resolution_note: str | None
    resolved_at: datetime | None
    created_at: datetime
    overridable: bool = False
    title: str = ""


class ApprovalOut(ORM):
    id: int
    invoice_id: int
    approver: str
    decision: str
    level: int
    comment: str | None
    amount_snapshot: Decimal | None
    created_at: datetime


class MatchOut(ORM):
    id: int
    invoice_id: int
    po_id: int | None
    status: str
    details: dict
    triggered_by: str
    created_at: datetime


class InvoiceSummary(ORM):
    id: int
    source_filename: str
    source_channel: str
    extraction_method: str
    ocr_confidence: float | None
    vendor_id: int | None
    vendor_name: str | None = None
    vendor_name_raw: str | None
    invoice_number: str | None
    invoice_date: date | None
    due_date: date | None
    po_number: str | None
    currency: str | None
    total: Decimal | None
    status: str
    duplicate_of_id: int | None
    open_exceptions: int = 0
    blocking_open: int = 0
    match_status: str | None = None
    approvals_required: int = 1
    approvals_count: int = 0
    created_at: datetime


class InvoiceDetail(InvoiceSummary):
    content_type: str
    file_sha256: str
    page_count: int
    raw_text: str
    subtotal: Decimal | None
    tax_label: str | None
    tax_rate: Decimal | None
    tax_amount: Decimal | None
    field_confidence: dict
    extracted: dict
    uploaded_by: str
    corrected_by: list
    processing_ms: float | None
    export_batch_id: int | None
    lines: list[LineItemOut]
    exceptions: list[ExceptionOut]
    approvals: list[ApprovalOut]
    match: MatchOut | None = None


class InvoicePage(BaseModel):
    items: list[InvoiceSummary]
    total: int


class IngestResult(BaseModel):
    created: bool
    invoice: InvoiceDetail


class LineIn(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    quantity: Decimal = Field(ge=0, max_digits=14, decimal_places=3)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    amount: Decimal = Field(max_digits=14, decimal_places=2)


class InvoicePatch(BaseModel):
    actor: str | None = ActorName
    vendor_id: int | None = None
    invoice_number: str | None = Field(default=None, max_length=60)
    invoice_date: date | None = None
    due_date: date | None = None
    po_number: str | None = Field(default=None, max_length=30)
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    subtotal: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    tax_amount: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    total: Decimal | None = Field(default=None, max_digits=14, decimal_places=2)
    lines: list[LineIn] | None = Field(default=None, max_length=200)


class MatchIn(BaseModel):
    actor: str | None = ActorName
    po_number: str | None = Field(default=None, max_length=30, description="Optionally re-point the invoice to another PO before matching")


class ResolveIn(BaseModel):
    actor: str | None = ActorName
    note: str = Field(min_length=1, max_length=500)


class ApprovalIn(BaseModel):
    invoice_id: int
    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, max_length=500)
    approver: str | None = ActorName


class ApprovalResult(BaseModel):
    created: bool
    approval: ApprovalOut
    invoice_status: str
    approvals_required: int
    approvals_count: int


class ExportIn(BaseModel):
    actor: str | None = ActorName
    idempotency_key: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9_\-:.]{4,100}$")


class ExportOut(ORM):
    id: int
    created_by: str
    invoice_count: int
    row_count: int
    totals: dict
    csv_sha256: str
    created_at: datetime


class ExportResult(BaseModel):
    created: bool
    export: ExportOut


class AuditOut(ORM):
    id: int
    at: datetime
    actor: str
    action: str
    entity_type: str
    entity_id: int | None
    invoice_id: int | None
    details: dict


class DemoLoadIn(BaseModel):
    actor: str | None = Field(default="Dana Clerk", max_length=120)
    include_invoices: bool = Field(default=True, description="False loads only the vendor/PO master data")

    @field_validator("actor")
    @classmethod
    def _strip(cls, v):
        return v.strip() if v else v
