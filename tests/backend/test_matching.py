"""PO matching: tolerance, remaining quantity across invoices, missing / foreign PO, unmatched lines, re-matching."""
from conftest import clean_invoice_for, codes, upload


def test_price_within_one_percent_tolerance_matches(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", lines=(("Ergonomic chair", "3", "315.00", "945.00"),),
                                           subtotal="945.00", tax="122.85"))["invoice"]  # +0.96 %
    assert inv["match_status"] == "matched" and inv["status"] == "ready_for_approval"


def test_price_above_tolerance_is_variance(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", lines=(("Ergonomic chair", "3", "316.00", "948.00"),),
                                           subtotal="948.00", tax="123.24"))["invoice"]  # +1.28 %
    assert inv["match_status"] == "mismatch" and "po_price_variance" in codes(inv)
    line = inv["match"]["details"]["lines"][0]
    assert line["po_price"] == "312.00" and line["price_variance"] == "4.00" and line["price_ok"] is False


def test_remaining_quantity_is_consumed_by_earlier_invoices(client):
    a = upload(client, clean_invoice_for(client, "PO-1001", number="A-1", lines=(("Ergonomic chair", "2", "312.00", "624.00"),),
                                         subtotal="624.00", tax="81.12"))["invoice"]
    assert a["match_status"] == "matched"
    b = upload(client, clean_invoice_for(client, "PO-1001", number="A-2", lines=(("Ergonomic chair", "2", "312.00", "624.00"),),
                                         subtotal="624.00", tax="81.12", date="2026-10-20"))["invoice"]
    assert "po_quantity_exceeded" in codes(b)
    assert b["match"]["details"]["lines"][0]["remaining_qty"] == "1.000"


def test_po_not_found_and_vendor_mismatch(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", po="PO-9999"))["invoice"]
    assert inv["match_status"] == "no_po" and "po_not_found" in codes(inv)
    inv = upload(client, clean_invoice_for(client, "PO-1001", number="X-2", po="PO-1002"))["invoice"]
    assert "po_vendor_mismatch" in codes(inv)


def test_unmatched_line(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", lines=(("Ergonomic chair", "3", "312.00", "936.00"), ("Espresso machine", "1", "100.00", "100.00")),
                                           subtotal="1036.00", tax="134.68"))["invoice"]
    assert "po_line_unmatched" in codes(inv)


def test_rematch_against_corrected_po_resolves_exception(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", po="PO-1O01"))["invoice"]  # OCR-style O for 0 is normalised
    assert inv["match_status"] == "matched"
    inv = upload(client, clean_invoice_for(client, "PO-1007", number="Q-77", po="PO-9998"))["invoice"]
    assert "po_not_found" in codes(inv)
    r = client.post(f"/api/invoices/{inv['id']}/match", json={"po_number": "PO-1007", "actor": "Dana Clerk"})
    assert r.status_code == 200 and r.json()["status"] == "matched"
    after = client.get(f"/api/invoices/{inv['id']}").json()
    assert after["status"] == "ready_for_approval"
    resolved = [e for e in after["exceptions"] if e["code"] == "po_not_found"][0]
    assert resolved["status"] == "resolved" and "re-validation" in resolved["resolved_by"]


def test_match_endpoint_is_idempotent(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001"))["invoice"]
    for _ in range(3):
        assert client.post(f"/api/invoices/{inv['id']}/match", json={}).json()["status"] == "matched"
    after = client.get(f"/api/invoices/{inv['id']}").json()
    assert after["exceptions"] == [] and after["status"] == "ready_for_approval"
