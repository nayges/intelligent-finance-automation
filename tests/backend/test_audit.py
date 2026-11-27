"""Audit trail: every step recorded; the database rejects UPDATE/DELETE on audit rows."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import db
from conftest import clean_invoice_for, upload


def test_lifecycle_is_audited(client):
    inv = upload(client, clean_invoice_for(client, "PO-1001"))["invoice"]
    client.post("/api/approvals", json={"invoice_id": inv["id"], "decision": "approved", "approver": "Omar Approver"})
    client.post("/api/exports", json={"actor": "Lee Controller"})
    events = client.get("/api/audit", params={"invoice_id": inv["id"]}).json()
    actions = [e["action"] for e in reversed(events)]
    assert actions[:2] == ["invoice.received", "invoice.evaluated"]
    assert "invoice.approved" in actions and "invoice.exported" in actions
    approved = next(e for e in events if e["action"] == "invoice.approved")
    assert approved["actor"] == "Omar Approver" and approved["details"]["amount"] == "1057.68"
    assert "raw_text" not in str(events)


@pytest.mark.parametrize("stmt", ["UPDATE audit_events SET actor = 'mallory'", "DELETE FROM audit_events"])
def test_audit_rows_are_append_only(client, stmt):
    upload(client, clean_invoice_for(client, "PO-1001"))
    with pytest.raises(DBAPIError, match="append-only"):
        with db.get_engine().begin() as conn:
            conn.execute(text(stmt))
    with db.get_engine().connect() as conn:
        assert conn.scalar(text("select count(*) from audit_events where actor = 'mallory'")) == 0
