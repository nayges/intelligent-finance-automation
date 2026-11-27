# Portfolio notes

**One-liner:** Accounts-payable automation (OCR → validation → PO match → exceptions → approvals → journal export) that is
conservative by design and never pays anything.

**Resume bullets (truthful):**
* Built (with an AI coding assistant) an accounts-payable automation app in FastAPI/React/PostgreSQL that OCRs invoices with Tesseract, validates tax and totals with exact decimals, and matches purchase orders — 99.6 % field accuracy and 100 % match precision on a 50-invoice synthetic test set.
* Designed controls for finance risk: duplicate detection (4/4 caught), non-overridable arithmetic/currency checks, separation of duties with two-approver thresholds, an append-only audit trail enforced by a database trigger, and an export path that can never pay.
* Shipped with 107 backend tests (96 % coverage), 5 Playwright end-to-end tests, n8n workflows verified against a live n8n, and GitHub Actions CI.

**Caveats to state when presenting:** synthetic data only; accuracy is on the corpus the rules were tuned on (variants
~97 %); Docker Compose not executed; no real ERP.
