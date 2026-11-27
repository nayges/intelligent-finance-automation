"""Vendor/PO master data, exception queue filters, demo reset, seed command."""
import subprocess
import sys
from pathlib import Path

from conftest import ROOT, clean_invoice_for, codes, invoice_text, upload


def test_vendor_and_po_listing(client):
    vendors = client.get("/api/vendors").json()
    assert len(vendors) == 6 and all(v["gl_account"] for v in vendors)
    pos = client.get("/api/purchase-orders").json()
    assert len(pos) == 48 and pos[0]["lines"]


def test_adding_missing_vendor_resolves_unknown_vendor(client):
    inv = upload(client, invoice_text(vendor="Zephyra Catering Co.", po=None, number="ZC-1",
                                      lines=(("Team lunch catering", "1", "480.00", "480.00"),)))["invoice"]
    assert "unknown_vendor" in codes(inv)
    r = client.post("/api/vendors", json={"code": "V-ZCC", "name": "Zephyra Catering Co.", "country": "CA", "region": "ON",
                                          "currency": "CAD", "gl_account": "6700", "actor": "Lee Controller"})
    assert r.status_code == 201
    assert client.post("/api/vendors", json={"code": "V-ZCC", "name": "Dup", "country": "CA", "currency": "CAD", "gl_account": "6700",
                                             "actor": "Lee Controller"}).status_code == 409
    client.post(f"/api/invoices/{inv['id']}/match", json={"actor": "Dana Clerk"})
    after = client.get(f"/api/invoices/{inv['id']}").json()
    assert "unknown_vendor" not in codes(after) and "po_not_found" in codes(after)


def test_exception_queue_filters(client):
    upload(client, clean_invoice_for(client, "PO-1001", total="1.00"))
    upload(client, clean_invoice_for(client, "PO-1007", number="Z-2", po="PO-9999"))
    q = client.get("/api/exceptions").json()
    assert {e["code"] for e in q} == {"total_mismatch", "po_not_found"} and all(e["title"] for e in q)
    assert len(client.get("/api/exceptions", params={"code": "po_not_found"}).json()) == 1
    assert client.get("/api/exceptions", params={"status": "resolved"}).json() == []
    assert client.post("/api/exceptions/9999/resolve", json={"actor": "Omar Approver", "note": "nothing here"}).status_code == 404


def test_approvals_listing(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001"))["invoice"]
    client.post("/api/approvals", json={"invoice_id": inv["id"], "decision": "approved", "approver": "Omar Approver"})
    rows = client.get("/api/approvals", params={"invoice_id": inv["id"]}).json()
    assert len(rows) == 1 and rows[0]["amount_snapshot"] == "1057.68"


def test_demo_reset_and_meta(client):
    upload(client, clean_invoice_for(client, "PO-1001"))
    meta = client.get("/api/meta").json()
    assert meta["demo"] is True and "CAD" in meta["policy"]["currencies"] and meta["exception_catalogue"]["duplicate_file"]["overridable"] is False
    assert client.post("/api/demo/reset").json() == {"status": "reset"}
    assert client.get("/api/invoices").json()["total"] == 0
    assert client.get("/api/audit").json() == []


def test_seed_command_master_only():
    import os

    r = subprocess.run([sys.executable, "-m", "app.seed", "--master-only"], cwd=ROOT / "backend", capture_output=True, text=True,
                       env={**os.environ}, timeout=120)
    assert r.returncode == 0, r.stderr
    assert "master data loaded" in r.stdout
