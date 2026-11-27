import os
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://finance:finance_local_dev@localhost:5433/finance_test")
os.environ["APP_MODE"] = "demo"
os.environ["SAMPLE_DATA_DIR"] = str(ROOT / "sample-data")
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="fin-test-uploads-")
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["API_KEYS"] = ""

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import db  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.seed import truncate_all  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database():
    get_settings.cache_clear()
    db.reset_engine()
    with db.get_engine().begin() as conn:  # start from an empty schema so the migrations are exercised
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    db.init_db()
    yield
    db.reset_engine()


def _truncate():
    with db.session_factory()() as s:
        truncate_all(s)
        s.commit()


@pytest.fixture(autouse=True)
def _clean_tables(request):
    if request.node.get_closest_marker("corpus"):
        yield
        return
    _truncate()
    with db.session_factory()() as s:
        from app.seed import load_master_data

        load_master_data(s, get_settings())
        s.commit()
    yield


@pytest.fixture
def client():
    get_settings.cache_clear()
    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c
    get_settings.cache_clear()


@pytest.fixture
def session():
    s = db.session_factory()()
    yield s
    s.close()


VENDOR = "Quillon Office Supply Inc."


def invoice_text(*, vendor=VENDOR, number="QOS-T-0001", date="2026-10-05", due="2026-11-04", po="PO-1001",
                 currency="CAD", lines=(("Ergonomic chair", "3", "312.00", "936.00"),), subtotal=None, tax=None, total=None,
                 tax_label="HST (13%)", extra="") -> str:
    """A plain-text invoice in the 'modern' layout (fast: no OCR)."""
    from decimal import Decimal

    from app.services.money import q2

    sub = Decimal(subtotal) if subtotal is not None else q2(sum(Decimal(l[3]) for l in lines))
    tx = Decimal(tax) if tax is not None else q2(sub * Decimal("0.13"))
    tot = Decimal(total) if total is not None else sub + tx
    out = [vendor, "INVOICE"]
    if number:
        out.append(f"Invoice No: {number}")
    out += [f"Invoice Date: {date}", f"Due Date: {due}"]
    if po:
        out.append(f"PO Number: {po}")
    out += ["Bill To: Northwind Flow Inc.", "", "Description | Qty | Unit Price | Amount"]
    out += [" | ".join(l) for l in lines]
    out += ["", f"Subtotal: {sub:.2f}", f"{tax_label}: {tx:.2f}", f"Total {currency}: {tot:.2f}"]
    if extra:
        out += ["", extra]
    return "\n".join(out) + "\n"


def upload(client, body: str | bytes, name="invoice.txt", who="Dana Clerk", headers=None, expect=201):
    data = body.encode() if isinstance(body, str) else body
    r = client.post("/api/invoices", files={"file": (name, data, "application/octet-stream")}, data={"uploaded_by": who}, headers=headers or {})
    assert r.status_code == expect, r.text
    return r.json()


def codes(inv: dict, status=("open",)) -> set[str]:
    return {e["code"] for e in inv["exceptions"] if e["status"] in status}


def po_lines(client, po_number):
    return next(p for p in client.get("/api/purchase-orders").json() if p["po_number"] == po_number)["lines"]


def clean_invoice_for(_client=None, po_number="PO-1001", number="QOS-T-0001", vendor=None, **kw) -> str:
    """Build an invoice text that exactly matches a PO from the fictional master data (sample-data/master_data.json)."""
    from decimal import Decimal

    import json

    master = json.loads((ROOT / "sample-data" / "master_data.json").read_text(encoding="utf-8"))
    po = next(p for p in master["purchase_orders"] if p["po_number"] == po_number)
    v = next(x for x in master["vendors"] if x["code"] == po["vendor_code"])
    rates = {"ON": ("HST (13%)", "0.13"), "BC": ("GST (5%)", "0.05"), "AB": ("GST (5%)", "0.05"), "WA": ("Sales tax (0%)", "0"),
             "BE": ("MwSt (19%)", "0.19"), "LND": ("VAT (20%)", "0.20")}
    label, rate = rates[v["region"]]
    lines = []
    for l in po["lines"]:
        q = Decimal(l["quantity"]).normalize()
        p = Decimal(l["unit_price"])
        lines.append((l["description"], format(q, "f"), f"{p:.2f}", f"{q * p:.2f}"))
    from app.services.money import q2

    sub = q2(sum(Decimal(l[3]) for l in lines))
    tax = q2(sub * Decimal(rate))
    args = dict(vendor=vendor or v["name"], number=number, po=po_number, currency=v["currency"], lines=lines, subtotal=str(sub),
                tax=str(tax), tax_label=label)
    args.update(kw)
    return invoice_text(**args)
