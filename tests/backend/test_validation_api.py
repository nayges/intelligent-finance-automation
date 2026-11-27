"""Ingestion API + validation rules (currency, tax, arithmetic, vendor, missing fields)."""
from conftest import clean_invoice_for, codes, invoice_text, upload


def test_clean_invoice_is_ready_for_approval(client):
    r = upload(client, clean_invoice_for(client, "PO-1001"))
    inv = r["invoice"]
    assert r["created"] is True
    assert inv["status"] == "ready_for_approval", inv["exceptions"]
    assert inv["vendor_name"] == "Quillon Office Supply Inc." and inv["match_status"] == "matched"
    assert inv["total"] == "1057.68" and inv["subtotal"] == "936.00" and inv["tax_amount"] == "121.68"
    assert inv["extraction_method"] == "plain_text" and inv["uploaded_by"] == "Dana Clerk"
    assert inv["approvals_required"] == 1


def test_tax_mismatch(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", tax="128.00", total="1064.00"))["invoice"]
    assert "tax_mismatch" in codes(inv) and inv["status"] == "needs_review"
    assert "121.68" in next(e["message"] for e in inv["exceptions"] if e["code"] == "tax_mismatch")


def test_total_mismatch(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", total="1157.68"))["invoice"]
    assert codes(inv) == {"total_mismatch"}


def test_line_sum_and_line_arithmetic(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", lines=(("Ergonomic chair", "3", "312.00", "946.00"),), subtotal="946.00",
                                           tax="122.98"))["invoice"]
    assert "line_sum_mismatch" in codes(inv)
    inv = upload(client, clean_invoice_for(client, "PO-1001", number="QOS-T-2", subtotal="900.00", tax="117.00"))["invoice"]
    assert "line_sum_mismatch" in codes(inv)


def test_invalid_and_mismatched_currency(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", currency="XAU"))["invoice"]
    assert {"currency_invalid", "currency_mismatch"} & codes(inv) and "currency_invalid" in codes(inv)
    inv = upload(client, clean_invoice_for(client, "PO-1001", number="QOS-T-9", currency="USD"))["invoice"]
    assert "currency_mismatch" in codes(inv)


def test_unknown_vendor_and_missing_fields(client):
    inv = upload(client, invoice_text(vendor="Zephyra Catering Co.", number=None, po=None))["invoice"]
    c = codes(inv)
    assert {"unknown_vendor", "missing_invoice_number", "po_not_found"} <= c
    assert inv["status"] == "needs_review"


def test_vendor_resolved_by_tax_id_even_if_name_is_garbled(client):
    text = clean_invoice_for(client, "PO-1001", vendor="QU1LL0N 0FFICE SUPPLY").replace("INVOICE", "GST/HST No. 812345671RT0001")
    inv = upload(client, text)["invoice"]
    assert inv["vendor_name"] == "Quillon Office Supply Inc." and inv["field_confidence"]["_vendor_match"] == "tax_id"


def test_unreadable_upload_creates_blocking_exception(client):
    inv = upload(client, "~~ ## .. ~~\n", name="blank.txt")["invoice"]
    assert codes(inv) == {"unreadable"} and inv["status"] == "needs_review" and inv["match_status"] == "skipped"


def test_unsupported_and_empty_files_rejected(client):
    upload(client, b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00", name="x.exe", expect=415)
    upload(client, b"", name="empty.pdf", expect=422)


def test_due_before_invoice_date_is_a_warning_only(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001", due="2026-09-01"))["invoice"]
    w = [e for e in inv["exceptions"] if e["code"] == "due_before_invoice_date"]
    assert w and w[0]["severity"] == "warning" and inv["status"] == "ready_for_approval"


def test_list_filter_and_search(client):
    upload(client, clean_invoice_for(client, "PO-1001"))
    upload(client, clean_invoice_for(client, "PO-1007", number="QOS-T-7", total="1.00"))
    page = client.get("/api/invoices", params={"status": "needs_review"}).json()
    assert page["total"] == 1
    assert client.get("/api/invoices", params={"q": "QOS-T-7"}).json()["total"] == 1
    assert client.get("/api/invoices", params={"q": "quillon"}).json()["total"] == 2
    assert client.get("/api/invoices/99999").status_code == 404


def test_document_download_is_attachment(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001"))["invoice"]
    r = client.get(f"/api/invoices/{inv['id']}/document")
    assert r.status_code == 200 and r.headers["content-disposition"].startswith("attachment")
    assert b"Ergonomic chair" in r.content
