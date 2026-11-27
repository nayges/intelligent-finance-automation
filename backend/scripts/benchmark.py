"""Reproducible measurements for BENCHMARKS.md.

    python backend/scripts/benchmark.py                       # extraction accuracy on the corpus + 3 regenerated variants
    python backend/scripts/benchmark.py --api http://127.0.0.1:8120   # also time the HTTP API (demo mode; RESETS the demo DB)

Variants are regenerated with different seeds (different POs, quantities, noise and rotation) to show how much of the
accuracy depends on this exact corpus. They use the same five layouts, so they are NOT a substitute for real invoices.
"""
from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app.config import Settings  # noqa: E402
from app.services.extraction import extract  # noqa: E402
from app.services.ocr import extract_text, sniff  # noqa: E402
from app.services.validation import norm_invoice_number  # noqa: E402

FIELDS = ["invoice_number", "invoice_date", "due_date", "po_number", "currency", "subtotal", "tax_amount", "total", "line_count"]


def accuracy(folder: Path) -> dict:
    s = Settings()
    truth = json.loads((folder / "ground_truth.json").read_text())["invoices"]
    hits = total = 0
    per_field = {f: [0, 0] for f in FIELDS}
    times: dict[str, list[float]] = {}
    errors = []
    for t in truth:
        if not t["expected"]["readable"]:
            continue
        data = (folder / t["file"]).read_bytes()
        t0 = time.perf_counter()
        et = extract_text(data, sniff(data, t["file"]), s)
        ex = extract(et.text, et.confidence)
        times.setdefault(et.method, []).append((time.perf_counter() - t0) * 1000)
        f = t["fields"]
        got = {"invoice_number": norm_invoice_number(ex.invoice_number) or None, "invoice_date": str(ex.invoice_date) if ex.invoice_date else None,
               "due_date": str(ex.due_date) if ex.due_date else None, "po_number": ex.po_number, "currency": ex.currency,
               "subtotal": f"{ex.subtotal:.2f}" if ex.subtotal is not None else None, "tax_amount": f"{ex.tax_amount:.2f}" if ex.tax_amount is not None else None,
               "total": f"{ex.total:.2f}" if ex.total is not None else None, "line_count": len(ex.lines)}
        want = {"invoice_number": norm_invoice_number(f["invoice_number"]) or None, "invoice_date": f["invoice_date"], "due_date": f["due_date"],
                "po_number": f["po_number"], "currency": f["currency"], "subtotal": f["subtotal"], "tax_amount": f["tax_amount"], "total": f["total"],
                "line_count": len(f["lines"])}
        for k in FIELDS:
            per_field[k][1] += 1
            total += 1
            if got[k] == want[k]:
                per_field[k][0] += 1
                hits += 1
            else:
                errors.append(f"{t['file']}:{k} expected {want[k]} got {got[k]}")
    return {"documents": sum(1 for t in truth if t["expected"]["readable"]), "fields": total, "accuracy": round(hits / total, 4),
            "per_field": {k: round(a / b, 4) for k, (a, b) in per_field.items()},
            "median_ms_by_method": {k: round(statistics.median(v), 1) for k, v in sorted(times.items())}, "errors": errors}


def api_timings(base: str) -> dict:
    import httpx

    out = {}
    with httpx.Client(base_url=base, timeout=300) as c:
        c.post("/api/demo/reset").raise_for_status()
        t0 = time.perf_counter()
        r = c.post("/api/demo/load", json={"actor": "Dana Clerk"})
        r.raise_for_status()
        out["demo_load_50_invoices_s"] = round(time.perf_counter() - t0, 2)
        lat = []
        for _ in range(20):
            t0 = time.perf_counter()
            c.get("/api/invoices", params={"limit": 500}).raise_for_status()
            lat.append((time.perf_counter() - t0) * 1000)
        out["get_invoices_50_median_ms"] = round(statistics.median(lat), 1)
        lat = []
        for _ in range(20):
            t0 = time.perf_counter()
            c.get("/api/metrics").raise_for_status()
            lat.append((time.perf_counter() - t0) * 1000)
        out["get_metrics_median_ms"] = round(statistics.median(lat), 1)
        ready = [i for i in c.get("/api/invoices", params={"status": "ready_for_approval", "limit": 500}).json()["items"] if float(i["total"]) <= 5000]
        lat = []
        for i in ready[:10]:
            t0 = time.perf_counter()
            c.post("/api/approvals", json={"invoice_id": i["id"], "decision": "approved", "approver": "Omar Approver"}).raise_for_status()
            lat.append((time.perf_counter() - t0) * 1000)
        out["approve_median_ms"] = round(statistics.median(lat), 1)
        t0 = time.perf_counter()
        c.post("/api/exports", json={"actor": "Lee Controller"}).raise_for_status()
        out["export_10_invoices_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        ev = c.get("/api/evaluation").json()
        out["evaluation"] = {k: ev[k] for k in ("field_accuracy_overall", "match", "duplicates", "unreadable", "exception_rate", "processing_ms_median_by_method")}
        c.post("/api/demo/reset").raise_for_status()
        c.post("/api/demo/load", json={"actor": "Dana Clerk"}).raise_for_status()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default=None)
    ap.add_argument("--variants", type=int, default=3)
    args = ap.parse_args()
    res = {"machine": {"python": platform.python_version(), "platform": platform.platform(), "cpu_count": __import__("os").cpu_count()},
           "tesseract": subprocess.run(["tesseract", "--version"], capture_output=True, text=True).stdout.splitlines()[0] if subprocess.run(["which", "tesseract"], capture_output=True).returncode == 0 else None}
    res["corpus"] = accuracy(HERE.parents[1] / "sample-data" / "invoices")
    res["variants"] = {}
    for seed in range(1, args.variants + 1):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(HERE / "generate_invoices.py"), "--seed", str(seed), "--out", tmp], check=True, capture_output=True)
            res["variants"][f"seed_{seed}"] = accuracy(Path(tmp) / "invoices")
    if args.api:
        res["api"] = api_timings(args.api)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
