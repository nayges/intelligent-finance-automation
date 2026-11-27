# Metric definitions

All dashboard numbers are computed from database rows on each request (`backend/app/services/metrics.py`); evaluation
numbers compare against `sample-data/invoices/ground_truth.json` (`services/evaluation.py`).

| Metric | Definition | Sample | Limitations |
| --- | --- | --- | --- |
| Field accuracy | correct fields ÷ compared fields, using the immutable first-pass extraction (`invoices.extracted`); 10 fields per readable invoice; amounts compared as decimals, dates as ISO | 48 readable synthetic invoices (480 fields) | tuned corpus; variants ~97 % (BENCHMARKS.md) |
| Match precision / recall | an invoice counts as a true positive if its first match points to the expected PO; precision = TP ÷ (TP + FP) | 35 invoices with a valid PO | two-way match only |
| Exception rate | invoices with ≥ 1 blocking exception on first evaluation ÷ invoices | 50 | depends on how many problems were seeded (44 %) |
| Touchless rate | invoices approved/ready without any correction or override ÷ invoices | 50 | — |
| Processing time | wall-clock ms for text extraction + parsing + validation + matching, per invoice; median, nearest-rank p95 | per extraction method | single machine, sequential |
| Labour capacity (estimate) | (invoices × 8 min − blocking-exception invoices × 4 min − invoices × 1 min review) ÷ 60, configurable | current data | **capacity, not cash savings**; minutes are assumptions, not measurements |
| Cash savings | not computed (`null`) | — | only real if paid hours change |
| Payments made | always 0 | — | the system has no payment function |
