"""Corrections, exception overrides, approvals (separation of duties, two approvers), export, locking, no payments."""
import csv
import io

from conftest import clean_invoice_for, codes, upload


def approve(client, inv_id, who, decision="approved", comment=None, expect=200):
    r = client.post("/api/approvals", json={"invoice_id": inv_id, "decision": decision, "approver": who, "comment": comment})
    assert r.status_code == expect, r.text
    return r.json()


def test_uploader_cannot_approve(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001"), who="Dana Clerk")["invoice"]
    r = client.post("/api/approvals", json={"invoice_id": inv["id"], "decision": "approved", "approver": "Dana Clerk"})
    assert r.status_code == 403 and "Separation of duties" in r.json()["detail"]
    res = approve(client, inv["id"], "Omar Approver")
    assert res["invoice_status"] == "approved" and res["approvals_required"] == 1


def test_large_invoice_needs_two_distinct_approvers(client):
    inv = upload(client, clean_invoice_for(client, "PO-1004", number="KFC-T-1"))["invoice"]  # 8011.50 CAD > 5000
    assert inv["approvals_required"] == 2 and inv["status"] == "ready_for_approval", inv["exceptions"]
    r1 = approve(client, inv["id"], "Omar Approver")
    assert r1["invoice_status"] == "partially_approved" and r1["approval"]["level"] == 1
    again = approve(client, inv["id"], "Omar Approver")  # idempotent retry, not a second approval
    assert again["created"] is False and again["invoice_status"] == "partially_approved"
    approve(client, inv["id"], "Omar Approver", decision="rejected", comment="changed my mind", expect=409)
    r2 = approve(client, inv["id"], "Lee Controller")
    assert r2["invoice_status"] == "approved" and r2["approval"]["level"] == 2 and r2["approvals_count"] == 2


def test_cannot_approve_with_open_blocking_exception(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", total="2000.00"))["invoice"]
    r = client.post("/api/approvals", json={"invoice_id": inv["id"], "decision": "approved", "approver": "Omar Approver"})
    assert r.status_code == 409 and "total_mismatch" in r.json()["detail"]


def test_rejection_requires_reason(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001"))["invoice"]
    approve(client, inv["id"], "Omar Approver", decision="rejected", comment=None, expect=422)
    res = approve(client, inv["id"], "Omar Approver", decision="rejected", comment="Not our order")
    assert res["invoice_status"] == "rejected"
    approve(client, inv["id"], "Lee Controller", expect=409)


def test_override_rules(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", lines=(("Ergonomic chair", "3", "330.00", "990.00"),),
                                           subtotal="990.00", tax="128.70"))["invoice"]
    exc = next(e for e in inv["exceptions"] if e["code"] == "po_price_variance")
    assert exc["overridable"] is True
    r = client.post(f"/api/exceptions/{exc['id']}/resolve", json={"actor": "Dana Clerk", "note": "price agreed by phone"})
    assert r.status_code == 403  # uploader cannot override
    r = client.post(f"/api/exceptions/{exc['id']}/resolve", json={"actor": "Omar Approver", "note": "short"})
    assert r.status_code == 422
    r = client.post(f"/api/exceptions/{exc['id']}/resolve", json={"actor": "Omar Approver", "note": "Price increase agreed with buyer, email 2026-10-02"})
    assert r.status_code == 200 and r.json()["status"] == "overridden"
    assert client.post(f"/api/exceptions/{exc['id']}/resolve", json={"actor": "Omar Approver", "note": "again and again"}).status_code == 409
    after = client.get(f"/api/invoices/{inv['id']}").json()
    assert after["status"] == "ready_for_approval"
    # overridden exceptions survive re-matching
    client.post(f"/api/invoices/{inv['id']}/match", json={})
    assert client.get(f"/api/invoices/{inv['id']}").json()["status"] == "ready_for_approval"


def test_non_overridable_exceptions(client):
    body = clean_invoice_for(client, "PO-1001")
    upload(client, body)
    dup = upload(client, body, name="again.txt")["invoice"]
    exc = next(e for e in dup["exceptions"] if e["code"] == "duplicate_file")
    r = client.post(f"/api/exceptions/{exc['id']}/resolve", json={"actor": "Omar Approver", "note": "please let it through"})
    assert r.status_code == 422
    inv = upload(client, clean_invoice_for(client, "PO-1007", number="T-1", tax="1.00", total="530.70"))["invoice"]
    exc = next(e for e in inv["exceptions"] if e["code"] == "tax_mismatch")
    assert client.post(f"/api/exceptions/{exc['id']}/resolve", json={"actor": "Omar Approver", "note": "ignore the tax please"}).status_code == 422


def test_correction_revalidates_and_blocks_corrector_from_approving(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", number=None))["invoice"]
    assert "missing_invoice_number" in codes(inv)
    r = client.patch(f"/api/invoices/{inv['id']}", json={"actor": "Pat Corrector", "invoice_number": "QOS-FIXED-1"})
    assert r.status_code == 200
    after = r.json()
    assert after["status"] == "ready_for_approval" and after["corrected_by"] == ["Pat Corrector"]
    assert after["field_confidence"]["invoice_number"] == 1.0 and after["extracted"]["invoice_number"] is None
    approve(client, inv["id"], "Pat Corrector", expect=403)
    approve(client, inv["id"], "Omar Approver")


def test_correction_invalidates_prior_approvals(client):
    inv = upload(client, clean_invoice_for(client, "PO-1004", number="KFC-T-2"))["invoice"]
    approve(client, inv["id"], "Omar Approver")
    r = client.patch(f"/api/invoices/{inv['id']}", json={"actor": "Pat Corrector", "due_date": "2026-12-01"})
    assert r.json()["approvals"] == [] and r.json()["status"] == "ready_for_approval"
    actions = [e["action"] for e in client.get("/api/audit", params={"invoice_id": inv["id"]}).json()]
    assert "approval.invalidated" in actions


def test_unreadable_invoice_can_be_keyed_in_manually(client):
    inv = upload(client, "~~ ## ~~\n", name="smudged.txt")["invoice"]
    vendor = next(v for v in client.get("/api/vendors").json() if v["code"] == "V-QOS")
    r = client.patch(f"/api/invoices/{inv['id']}", json={
        "actor": "Pat Corrector", "vendor_id": vendor["id"], "invoice_number": "QOS-MAN-1", "invoice_date": "2026-10-02", "po_number": "PO-1001",
        "currency": "CAD", "subtotal": "936.00", "tax_amount": "121.68", "total": "1057.68",
        "lines": [{"description": "Ergonomic chair", "quantity": "3", "unit_price": "312.00", "amount": "936.00"}]})
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["status"] == "ready_for_approval" and after["match_status"] == "matched"
    assert next(e for e in after["exceptions"] if e["code"] == "unreadable")["status"] == "resolved"


def _approved_invoice(client, **kw):
    inv = upload(client, clean_invoice_for(client, **kw))["invoice"]
    approve(client, inv["id"], "Omar Approver")
    return inv


def test_export_is_balanced_unpaid_and_once_only(client):
    a = _approved_invoice(client, po_number="PO-1001", number="E-1")
    b = _approved_invoice(client, po_number="PO-1007", number="E-2")
    r = client.post("/api/exports", json={"actor": "Lee Controller", "idempotency_key": "batch-2026-10-31"})
    assert r.status_code == 201, r.text
    batch = r.json()["export"]
    assert batch["invoice_count"] == 2 and batch["totals"] == {"CAD": "2643.97"}
    again = client.post("/api/exports", json={"actor": "Lee Controller", "idempotency_key": "batch-2026-10-31"})
    assert again.json()["created"] is False and again.json()["export"]["id"] == batch["id"]
    assert client.post("/api/exports", json={"actor": "Lee Controller"}).status_code == 422  # nothing left to export
    csv_r = client.get(f"/api/exports/{batch['id']}/csv")
    assert csv_r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(csv_r.text)))
    from decimal import Decimal

    for inv_id in (a["id"], b["id"]):
        mine = [x for x in rows if int(x["invoice_id"]) == inv_id]
        assert sum(Decimal(x["debit"]) for x in mine) == sum(Decimal(x["credit"]) for x in mine)
        assert {x["account"] for x in mine} >= {"6100", "1350", "2000"}
    assert {x["payment_status"] for x in rows} == {"not_paid"}
    assert client.get(f"/api/invoices/{a['id']}").json()["status"] == "exported"
    assert client.patch(f"/api/invoices/{a['id']}", json={"actor": "Pat Corrector", "total": "1.00"}).status_code == 409
    assert [e["id"] for e in client.get("/api/exports").json()] == [batch["id"]]


def test_export_escapes_spreadsheet_formulas(client):
    from decimal import Decimal

    body = clean_invoice_for(client, "PO-1001", number="E-3").replace("Ergonomic chair | 3", "=HYPERLINK(\"x\") Ergonomic chair | 3")
    inv = upload(client, body)["invoice"]
    assert inv["lines"][0]["description"].startswith("=HYPERLINK")
    for exc in [e for e in inv["exceptions"] if e["status"] == "open"]:  # if the odd description trips PO matching, override it
        client.post(f"/api/exceptions/{exc['id']}/resolve", json={"actor": "Omar Approver", "note": "Description wording differs from PO"})
    approve(client, inv["id"], "Lee Controller")
    batch = client.post("/api/exports", json={"actor": "Lee Controller"}).json()["export"]
    text = client.get(f"/api/exports/{batch['id']}/csv").text
    assert "'=HYPERLINK" in text and ",=HYPERLINK" not in text
    assert Decimal(batch["totals"]["CAD"]) == Decimal("1057.68")


def test_no_payment_capability_exists(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert not [p for p in paths if "pay" in p.lower() and "payable" not in p.lower()]
    meta = client.get("/api/meta").json()
    assert "never pays" in meta["payments"]
    assert client.get("/api/metrics").json()["payments_made"] == 0
