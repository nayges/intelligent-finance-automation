"""The Alembic migrations create exactly the schema the models describe."""
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app import db


def test_schema_matches_models():
    with db.get_engine().connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), db.Base.metadata)
    assert diff == []


def test_required_entities_exist():
    tables = set(inspect(db.get_engine()).get_table_names())
    assert {"invoices", "line_items", "vendors", "purchase_orders", "po_lines", "matches", "invoice_exceptions", "approvals", "audit_events", "export_batches"} <= tables


def test_upgrade_is_idempotent():
    command.upgrade(db.alembic_config(), "head")


def test_audit_trigger_installed():
    from sqlalchemy import text

    with db.get_engine().connect() as conn:
        assert conn.scalar(text("select count(*) from pg_trigger where tgname = 'audit_events_no_update_delete'")) == 1


def test_money_columns_are_numeric():
    cols = {c["name"]: c for c in inspect(db.get_engine()).get_columns("invoices")}
    for name in ("subtotal", "tax_amount", "total"):
        assert str(cols[name]["type"]).startswith("NUMERIC(14, 2)")
