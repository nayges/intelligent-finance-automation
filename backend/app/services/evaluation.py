"""Accuracy evaluation of the stored demo run against sample-data/invoices/ground_truth.json.

Uses the immutable extraction snapshot (Invoice.extracted) and the exceptions of the first system evaluation
(audit trail), so later human corrections do not inflate the numbers.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Invoice, Match
from .metrics import first_findings
from .rules import EXCEPTIONS
from .validation import norm_invoice_number

FIELDS = ["vendor", "invoice_number", "invoice_date", "due_date", "po_number", "currency", "subtotal", "tax_amount", "total", "line_count"]


def load_truth(sample_dir: Path) -> list[dict]:
    p = sample_dir / "invoices" / "ground_truth.json"
    return json.loads(p.read_text(encoding="utf-8"))["invoices"] if p.exists() else []


def evaluate_run(db: Session, sample_dir: Path, master_vendor_names: set[str]) -> dict:
    truth = load_truth(sample_dir)
    if not truth:
        return {"available": False, "reason": "ground truth not found"}
    by_file = {}
    for inv in db.scalars(select(Invoice).where(Invoice.source_channel == "demo").order_by(Invoice.id)):
        by_file.setdefault(inv.source_filename, inv)
    findings = first_findings(db)
    first_match = {}
    for m in db.scalars(select(Match).order_by(Match.id)):
        first_match.setdefault(m.invoice_id, m.status)

    field_hits, field_n = Counter(), Counter()
    field_errors: list[dict] = []
    tp = fp = fn = 0
    exp_hits, exp_n = Counter(), Counter()
    clean_flagged: list[dict] = []
    dup_tp = dup_fp = dup_fn = 0
    unread_tp = unread_fp = unread_fn = 0
    times = defaultdict(list)
    missing = []
    for t in truth:
        inv = by_file.get(t["file"])
        if inv is None:
            missing.append(t["file"])
            continue
        exp = t["expected"]
        f = t["fields"]
        raised = set(findings.get(inv.id, []))
        times[inv.extraction_method].append(inv.processing_ms or 0)
        if exp["readable"]:
            x = inv.extracted or {}
            want = {"vendor": f["vendor_name"] if f["vendor_name"] in master_vendor_names else None,
                    "invoice_number": norm_invoice_number(f["invoice_number"]) or None, "invoice_date": f["invoice_date"],
                    "due_date": f["due_date"], "po_number": f["po_number"], "currency": f["currency"], "subtotal": f["subtotal"],
                    "tax_amount": f["tax_amount"], "total": f["total"], "line_count": len(f["lines"])}
            got = dict(x)
            got["invoice_number"] = norm_invoice_number(x.get("invoice_number")) or None
            for k in FIELDS:
                field_n[k] += 1
                if got.get(k) == want[k]:
                    field_hits[k] += 1
                else:
                    field_errors.append({"file": t["file"], "field": k, "expected": want[k], "extracted": got.get(k)})
        if "unreadable" in raised:
            unread_tp += (not exp["readable"])
            unread_fp += exp["readable"]
        elif not exp["readable"]:
            unread_fn += 1
        is_dup = bool(raised & {"duplicate_file", "duplicate_invoice"})
        dup_tp += is_dup and exp["duplicate"]
        dup_fp += is_dup and not exp["duplicate"]
        dup_fn += (not is_dup) and exp["duplicate"]
        if exp["match_status"] is not None:
            pred = first_match.get(inv.id)
            if pred == "matched" and exp["match_status"] == "matched":
                tp += 1
            elif pred == "matched":
                fp += 1
            elif exp["match_status"] == "matched":
                fn += 1
        for code in exp["exceptions"]:
            exp_n[code] += 1
            exp_hits[code] += code in raised
        if not exp["exceptions"]:
            blocking = sorted(c for c in raised if EXCEPTIONS[c][0] == "blocking")
            if blocking:
                clean_flagged.append({"file": t["file"], "raised": blocking})
    total_fields = sum(field_n.values())
    n_expected_exc = sum(1 for t in truth if t["expected"]["exceptions"])
    n_flagged = sum(1 for t in truth if t["file"] in by_file and any(
        EXCEPTIONS[c][0] == "blocking" for c in findings.get(by_file[t["file"]].id, [])))
    return {
        "available": True,
        "sample_size": len(truth),
        "evaluated": len(truth) - len(missing),
        "missing_from_run": missing,
        "method": "Each synthetic document was ingested once through POST /api/demo/load (same code path as uploads). Extracted fields are "
                  "compared exactly (amounts as 2-dp strings, invoice numbers ignoring punctuation) with the values printed on the document. "
                  "Exceptions are those raised by the first system evaluation.",
        "field_accuracy": {k: round(field_hits[k] / field_n[k], 4) for k in FIELDS if field_n[k]},
        "field_accuracy_overall": round(sum(field_hits.values()) / total_fields, 4) if total_fields else None,
        "fields_evaluated": total_fields,
        "field_errors": field_errors[:100],
        "match": {"true_positive": tp, "false_positive": fp, "false_negative": fn,
                  "precision": round(tp / (tp + fp), 4) if tp + fp else None, "recall": round(tp / (tp + fn), 4) if tp + fn else None},
        "expected_exception_recall": {k: round(exp_hits[k] / exp_n[k], 4) for k in sorted(exp_n)},
        "clean_invoices_flagged": clean_flagged,
        "duplicates": {"true_positive": dup_tp, "false_positive": dup_fp, "false_negative": dup_fn},
        "unreadable": {"true_positive": unread_tp, "false_positive": unread_fp, "false_negative": unread_fn},
        "exception_rate": {"observed": round(n_flagged / len(truth), 4), "expected_by_design": round(n_expected_exc / len(truth), 4)},
        "processing_ms_median_by_method": {k: round(statistics.median(v), 1) for k, v in sorted(times.items())},
        "limitations": [
            "50 synthetic documents in five generated layouts; real supplier invoices are far more varied.",
            "The extraction rules were developed against this same corpus, so accuracy is optimistic (no held-out set of real invoices).",
            "Scanned pages are clean renders with synthetic noise and slight rotation, not phone photos or faxes.",
            "Processing time is measured on one developer machine; OCR time depends heavily on CPU and page count.",
        ],
    }
