"""SQLAlchemy models. Money is NUMERIC(14,2) in the database and Decimal in Python; floats are never used for amounts."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

MONEY = Numeric(14, 2)
QTY = Numeric(14, 3)
PRICE = Numeric(14, 4)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Vendor(Base):
    __tablename__ = "vendors"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    tax_id: Mapped[str | None] = mapped_column(String(40))
    country: Mapped[str] = mapped_column(String(2))
    region: Mapped[str | None] = mapped_column(String(10))
    currency: Mapped[str] = mapped_column(String(3))
    gl_account: Mapped[str] = mapped_column(String(10))
    email: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    po_number: Mapped[str] = mapped_column(String(30), unique=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendors.id"))
    currency: Mapped[str] = mapped_column(String(3))
    issued_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="open")
    vendor: Mapped[Vendor] = relationship()
    lines: Mapped[list[POLine]] = relationship(back_populates="po", order_by="POLine.line_no", cascade="all, delete-orphan")


class POLine(Base):
    __tablename__ = "po_lines"
    __table_args__ = (UniqueConstraint("po_id", "line_no"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id", ondelete="CASCADE"))
    line_no: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[Decimal] = mapped_column(QTY)
    unit_price: Mapped[Decimal] = mapped_column(PRICE)
    po: Mapped[PurchaseOrder] = relationship(back_populates="lines")


class Invoice(Base):
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_filename: Mapped[str] = mapped_column(String(255))
    source_channel: Mapped[str] = mapped_column(String(20), default="upload")  # upload | webhook | demo
    content_type: Mapped[str] = mapped_column(String(60))
    file_sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_path: Mapped[str | None] = mapped_column(String(500))
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    extraction_method: Mapped[str] = mapped_column(String(20))  # pdf_text | pdf_ocr | image_ocr | plain_text | failed
    ocr_confidence: Mapped[float | None] = mapped_column()
    page_count: Mapped[int] = mapped_column(Integer, default=1)
    raw_text: Mapped[str] = mapped_column(Text, default="")
    vendor_name_raw: Mapped[str | None] = mapped_column(String(300))
    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("vendors.id"))
    invoice_number: Mapped[str | None] = mapped_column(String(60), index=True)
    invoice_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    po_number: Mapped[str | None] = mapped_column(String(30))
    currency: Mapped[str | None] = mapped_column(String(3))
    subtotal: Mapped[Decimal | None] = mapped_column(MONEY)
    tax_label: Mapped[str | None] = mapped_column(String(30))
    tax_rate: Mapped[Decimal | None] = mapped_column(Numeric(6, 4))
    tax_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    total: Mapped[Decimal | None] = mapped_column(MONEY)
    field_confidence: Mapped[dict] = mapped_column(JSON, default=dict)
    extracted: Mapped[dict] = mapped_column(JSON, default=dict)  # immutable snapshot of what extraction produced (for evaluation)
    status: Mapped[str] = mapped_column(String(30), default="received", index=True)
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"))
    uploaded_by: Mapped[str] = mapped_column(String(120))
    corrected_by: Mapped[list] = mapped_column(JSON, default=list)  # names that edited fields (cannot approve)
    processing_ms: Mapped[float | None] = mapped_column()
    export_batch_id: Mapped[int | None] = mapped_column(ForeignKey("export_batches.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    vendor: Mapped[Vendor | None] = relationship()
    lines: Mapped[list[LineItem]] = relationship(back_populates="invoice", order_by="LineItem.line_no", cascade="all, delete-orphan")
    exceptions: Mapped[list[InvoiceException]] = relationship(back_populates="invoice", order_by="InvoiceException.id", cascade="all, delete-orphan")
    approvals: Mapped[list[Approval]] = relationship(back_populates="invoice", order_by="Approval.id", cascade="all, delete-orphan")
    matches: Mapped[list[Match]] = relationship(back_populates="invoice", order_by="Match.id", cascade="all, delete-orphan")


class LineItem(Base):
    __tablename__ = "line_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[Decimal] = mapped_column(QTY)
    unit_price: Mapped[Decimal] = mapped_column(PRICE)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    po_line_id: Mapped[int | None] = mapped_column(ForeignKey("po_lines.id"))
    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class Match(Base):
    __tablename__ = "matches"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    po_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_orders.id"))
    status: Mapped[str] = mapped_column(String(20))  # matched | mismatch | no_po | skipped
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    triggered_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    invoice: Mapped[Invoice] = relationship(back_populates="matches")
    po: Mapped[PurchaseOrder | None] = relationship()


class InvoiceException(Base):
    __tablename__ = "invoice_exceptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(10))  # blocking | warning
    message: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(15), default="open", index=True)  # open | resolved | overridden
    resolved_by: Mapped[str | None] = mapped_column(String(120))
    resolution_note: Mapped[str | None] = mapped_column(String(500))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    invoice: Mapped[Invoice] = relationship(back_populates="exceptions")


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (UniqueConstraint("invoice_id", "approver"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    approver: Mapped[str] = mapped_column(String(120))
    decision: Mapped[str] = mapped_column(String(10))  # approved | rejected
    level: Mapped[int] = mapped_column(Integer, default=1)
    comment: Mapped[str | None] = mapped_column(String(500))
    amount_snapshot: Mapped[Decimal | None] = mapped_column(MONEY)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    invoice: Mapped[Invoice] = relationship(back_populates="approvals")


class ExportBatch(Base):
    __tablename__ = "export_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    created_by: Mapped[str] = mapped_column(String(120))
    invoice_count: Mapped[int] = mapped_column(Integer)
    row_count: Mapped[int] = mapped_column(Integer)
    totals: Mapped[dict] = mapped_column(JSON, default=dict)  # currency -> total string
    csv_text: Mapped[str] = mapped_column(Text)
    csv_sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    """Append-only: a database trigger (migration 0001) rejects UPDATE and DELETE on this table."""

    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    actor: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    invoice_id: Mapped[int | None] = mapped_column(Integer, index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
