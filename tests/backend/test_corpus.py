"""End-to-end over the 50-document synthetic corpus (real OCR). Shares one database for the module."""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from conftest import _truncate

pytestmark = pytest.mark.corpus
TRUTH = json.loads((Path(__file__).resolve().parents[2] / "sample-data" / "invoices" / "ground_truth.json").read_text())["invoices"]


@pytest.fixture(scope="module")
def loaded():
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app

    _truncate()
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        r = c.post("/api/demo/load", json={"actor": "Dana Clerk"})
        assert r.status_code == 200 and r.json()["ingested"] == 50
        yield c
    _truncate()


def test_corpus_composition():
    assert len(TRUTH) == 50
    layouts = {t["layout"].split("/")[0] for t in TRUTH}
    assert {"modern", "classic", "email", "eu"} <= layouts
    assert sum(t["expected"]["duplicate"] for t in TRUTH) == 4
    assert sum(not t["expected"]["readable"] for t in TRUTH) == 2
    assert sum(1 for t in TRUTH if "scanned" in t["layout"]) >= 10


def test_demo_load_is_idempotent(loaded):
    assert loaded.post("/api/demo/load").json() == {"ingested": 0, "invoices": 50}


def test_evaluation_meets_floor(loaded):
    ev = loaded.get("/api/evaluation").json()
    assert ev["evaluated"] == 50 and ev["sample_size"] == 50
    # Floors, not the measured values (see BENCHMARKS.md): OCR output varies slightly between Tesseract builds.
    assert ev["field_accuracy_overall"] >= 0.93
    assert ev["duplicates"] == {"true_positive": 4, "false_positive": 0, "false_negative": 0}
    assert ev["unreadable"] == {"true_positive": 2, "false_positive": 0, "false_negative": 0}
    assert ev["match"]["precision"] >= 0.9
    recall = ev["expected_exception_recall"]
    assert sum(recall.values()) / len(recall) >= 0.9, recall
    for code in ("duplicate_file", "duplicate_invoice", "tax_mismatch", "total_mismatch", "currency_invalid", "unreadable"):
        assert recall[code] == 1.0, (code, recall)


def test_metrics_are_derived_from_records(loaded):
    m = loaded.get("/api/metrics").json()
    items = loaded.get("/api/invoices", params={"limit": 500}).json()["items"]
    assert m["invoices"] == len(items) == 50
    assert sum(m["by_status"].values()) == 50
    awaiting = {}
    for i in items:
        if i["status"] in ("ready_for_approval", "partially_approved"):
            awaiting[i["currency"]] = awaiting.get(i["currency"], Decimal(0)) + Decimal(i["total"])
    assert m["amounts"]["awaiting_approval"] == {k: f"{v:.2f}" for k, v in sorted(awaiting.items())}
    blocking = {i["id"] for i in items if i["blocking_open"]}
    assert m["exception_rate"] == round(m["invoices_with_blocking_exceptions"] / 50, 4)
    assert len(blocking) <= m["invoices_with_blocking_exceptions"]
    cap = m["labor_capacity"]
    expected_h = (50 * 8.0 - m["invoices_with_blocking_exceptions"] * 4.0 - 50 * 1.0) / 60
    assert cap["hours"] == round(expected_h, 2) and cap["cash_savings"] is None and "not cash savings" in cap["kind"]


def test_happy_path_on_corpus(loaded):
    items = loaded.get("/api/invoices", params={"status": "ready_for_approval", "limit": 500}).json()["items"]
    small = next(i for i in items if Decimal(i["total"]) <= 5000)
    r = loaded.post("/api/approvals", json={"invoice_id": small["id"], "decision": "approved", "approver": "Omar Approver"})
    assert r.json()["invoice_status"] == "approved"
    batch = loaded.post("/api/exports", json={"actor": "Lee Controller"}).json()["export"]
    assert batch["invoice_count"] == 1 and batch["totals"] == {small["currency"]: small["total"]}
