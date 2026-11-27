"""Duplicate detection and idempotent ingestion."""
from conftest import clean_invoice_for, codes, upload


def test_identical_file_is_duplicate_file(client):
    body = clean_invoice_for(client, "PO-1001")
    a = upload(client, body)["invoice"]
    b = upload(client, body, name="resent.txt")["invoice"]
    assert codes(a) == set()
    assert codes(b) == {"duplicate_file"} and b["duplicate_of_id"] == a["id"] and b["match_status"] == "skipped"


def test_same_vendor_and_number_in_other_layout_is_duplicate_invoice(client):
    a = upload(client, clean_invoice_for(client, "PO-1001", number="QOS-555"))["invoice"]
    b = upload(client, clean_invoice_for(client, "PO-1001", number="qos/555", extra="Thank you!"))["invoice"]
    assert "duplicate_invoice" in codes(b) and b["duplicate_of_id"] == a["id"]


def test_same_total_within_window_is_only_a_warning(client):
    upload(client, clean_invoice_for(client, "PO-1001", number="A-1", lines=(("Ergonomic chair", "1", "312.00", "312.00"),),
                                     subtotal="312.00", tax="40.56"))
    b = upload(client, clean_invoice_for(client, "PO-1001", number="A-2", date="2026-10-09", lines=(("Ergonomic chair", "1", "312.00", "312.00"),),
                                         subtotal="312.00", tax="40.56"))["invoice"]
    w = [e for e in b["exceptions"] if e["code"] == "possible_duplicate"]
    assert w and w[0]["severity"] == "warning" and b["status"] == "ready_for_approval"


def test_idempotency_key_returns_original(client):
    body = clean_invoice_for(client, "PO-1001")
    a = upload(client, body, headers={"Idempotency-Key": "mail-123"})
    b = upload(client, body, headers={"Idempotency-Key": "mail-123"})
    assert a["created"] is True and b["created"] is False and a["invoice"]["id"] == b["invoice"]["id"]
    assert client.get("/api/invoices").json()["total"] == 1


def test_rejected_original_allows_corrected_resend(client):
    a = upload(client, clean_invoice_for(client, "PO-1001", number="R-1", total="1.00"))["invoice"]
    r = client.post("/api/approvals", json={"invoice_id": a["id"], "decision": "rejected", "comment": "Wrong total, asked for credit note",
                                            "approver": "Omar Approver"})
    assert r.status_code == 200 and r.json()["invoice_status"] == "rejected"
    b = upload(client, clean_invoice_for(client, "PO-1001", number="R-1"))["invoice"]
    assert "duplicate_invoice" not in codes(b) and b["status"] == "ready_for_approval"
