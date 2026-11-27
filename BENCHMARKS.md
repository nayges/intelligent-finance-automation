# Benchmarks

All numbers were produced on the build machine (Linux, 8 CPUs, Python 3.13.5, PostgreSQL 17, Tesseract 5.5.0) on
2026-11-27 with `python backend/scripts/benchmark.py --api`. Raw output: [docs/benchmark-results.json](docs/benchmark-results.json).
Data is **synthetic** (see README → Data provenance).

## 1. Extraction accuracy (offline, text → fields)
Method: for each generated document, run the same OCR + extraction code as the API and compare 9 fields
(invoice number, invoice date, due date, PO number, currency, subtotal, tax, total, line count) with `ground_truth.json`.
The 2 deliberately unreadable documents are excluded (n = 48 documents, 432 fields).

| Corpus | Accuracy | Notes |
| --- | --- | --- |
| Main corpus (seed 20261127) — **rules were tuned on it** | **99.54 %** | 2 errors: an OCR'd due date missed (INV024), a line dropped by OCR (INV027) |
| Variant seed 1 | 97.22 % | 12 errors, all on scanned documents |
| Variant seed 2 | 97.92 % | 9 errors |
| Variant seed 3 | 97.22 % | |

The variants use the same four layouts with different values, noise and rotation, so they measure robustness to OCR
noise, **not** generalisation to new layouts. Typical failures: invoice number not found on a noisy scan, a line item lost,
and two cases where OCR read a total as "8.00". Validation flags the latter (`total_mismatch`), so a wrong total is not
approved silently — but it does cost a human correction.

## 2. End-to-end evaluation via the API (n = 50)
`GET /api/evaluation` after `python -m app.seed`; compares the immutable first-pass extraction (`invoices.extracted`) and the
first set of findings in the audit trail with ground truth.

| Metric | Value |
| --- | --- |
| Field accuracy (10 fields × 48 readable docs = 480) | **99.58 %** |
| PO match precision / recall | **1.00 / 1.00** (TP 35, FP 0, FN 0) |
| Duplicates caught | 4 / 4, 0 false positives |
| Unreadable documents flagged | 2 / 2 |
| Seeded exception recall (each code) | 1.00 |
| Exception rate | 0.46 observed vs 0.44 by design |

## 3. Processing time (median per document, inside the API)
| Extraction method | Median |
| --- | --- |
| Text PDF (pypdf) | 10.1 ms |
| E-mail / plain text | 8.2 ms |
| Scanned image (Tesseract) | 228.5 ms |
| Image-only PDF (pdftoppm + Tesseract) | 908.8 ms |

Whole demo load (50 invoices incl. OCR, validation, matching, audit): **5.65 s**.

## 4. API latency (FastAPI + PostgreSQL on localhost, 20 sequential requests)
| Request | Median |
| --- | --- |
| `GET /api/invoices` (50 rows) | 11.0 ms |
| `GET /api/metrics` | 5.4 ms |
| `POST /api/approvals` | 6.1 ms |
| `POST /api/exports` (10 invoices) | 27.2 ms |

## Limitations of these numbers
* Single machine, single user, warm caches; no concurrency test.
* Synthetic documents from one generator; real invoices have far more layouts, logos, stamps and handwriting.
* Tesseract versions differ: CI (Ubuntu's packaged Tesseract) asserts floors (≥ 93 % accuracy, mean seeded-exception recall
  ≥ 0.9, exact recall for non-OCR checks), not the exact values above.

## Bugs found while benchmarking (fixed)
* Number regex split `1057.68` into `105` and `7.68` on OCR text → lookarounds and separator rules.
* Tesseract's default page segmentation split table columns → `--psm 6`.
* Noise cleanup removed leading `=`/`-` and would have hidden CSV-injection payloads → now preserved and escaped at export.
* Reportlab PDFs were not byte-reproducible (timestamps) → `invariant=1`.
* A vendor added after an "unknown vendor" invoice was not picked up on re-validation → re-resolution in `evaluate`.
