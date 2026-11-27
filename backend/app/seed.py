"""Seed command: fictional vendor/PO master data and the 50 synthetic invoices.

    python -m app.seed            # load master data + ingest sample invoices (skips files already ingested)
    python -m app.seed --reset    # wipe everything first (demo databases only)
"""
from __future__ import annotations

import argparse
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .config import Settings, get_settings
from .db import BACKEND_DIR, init_db, session_factory
from .models import Invoice, POLine, PurchaseOrder, Vendor

TABLES = "audit_events, approvals, matches, line_items, invoice_exceptions, invoices, export_batches, po_lines, purchase_orders, vendors"


def sample_dir(s: Settings) -> Path:
    return Path(s.sample_data_dir) if s.sample_data_dir else BACKEND_DIR.parent / "sample-data"


def truncate_all(db: Session) -> None:
    # TRUNCATE (not DELETE) so the append-only audit trigger is not bypassed row by row; demo/test use only.
    db.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))


def load_master_data(db: Session, s: Settings) -> int:
    data = json.loads((sample_dir(s) / "master_data.json").read_text(encoding="utf-8"))
    added = 0
    codes = {}
    for v in data["vendors"]:
        row = db.scalars(select(Vendor).where(Vendor.code == v["code"])).first()
        if not row:
            row = Vendor(**{k: v[k] for k in ("code", "name", "tax_id", "country", "region", "currency", "gl_account", "email")})
            db.add(row)
            db.flush()
            added += 1
        codes[v["code"]] = row
    for po in data["purchase_orders"]:
        if db.scalars(select(PurchaseOrder).where(PurchaseOrder.po_number == po["po_number"])).first():
            continue
        db.add(PurchaseOrder(po_number=po["po_number"], vendor_id=codes[po["vendor_code"]].id, currency=po["currency"],
                             issued_on=date.fromisoformat(po["issued_on"]),
                             lines=[POLine(line_no=l["line_no"], description=l["description"], quantity=Decimal(l["quantity"]),
                                           unit_price=Decimal(l["unit_price"])) for l in po["lines"]]))
        added += 1
    db.flush()
    return added


def ingest_samples(db: Session, s: Settings, uploaded_by: str = "Dana Clerk") -> int:
    from .services.pipeline import ingest

    folder = sample_dir(s) / "invoices"
    truth = json.loads((folder / "ground_truth.json").read_text(encoding="utf-8"))["invoices"]
    done = set(db.scalars(select(Invoice.source_filename).where(Invoice.source_channel == "demo")))
    n = 0
    for t in truth:  # ground-truth order = arrival order (originals before their duplicates)
        if t["file"] in done:
            continue
        ingest(db, (folder / t["file"]).read_bytes(), t["file"], uploaded_by=uploaded_by, channel="demo", s=s)
        db.commit()
        n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--master-only", action="store_true")
    args = ap.parse_args()
    s = get_settings()
    init_db()
    with session_factory()() as db:
        if args.reset:
            if s.app_mode != "demo":
                raise SystemExit("--reset is only allowed in demo mode")
            truncate_all(db)
        load_master_data(db, s)
        db.commit()
        n = 0 if args.master_only else ingest_samples(db, s)
        total = db.scalar(select(Invoice.id).order_by(Invoice.id.desc()).limit(1)) or 0
        print(f"master data loaded; {n} sample invoices ingested (highest invoice id {total})")


if __name__ == "__main__":
    main()
