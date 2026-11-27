# Architecture

```mermaid
flowchart LR
  subgraph Untrusted["Untrusted input"]
    U[Clerk upload]:::u
    M[E-mail / n8n intake]:::u
  end
  subgraph App["FastAPI (127.0.0.1:8120)"]
    I[Ingest: size limit, magic-byte sniff, sha256, Idempotency-Key]
    O[OCR: pypdf text → pdftoppm + Tesseract TSV<br/>subprocess, timeout, page cap]
    X[Rule-based extraction + confidences]
    V[Vendor resolution<br/>tax ID → e-mail domain → fuzzy name]
    C[Validation: Decimal, currency, tax by region, arithmetic]
    D[Duplicate detection]
    P[PO matching: two-way, tolerance, remaining qty]
    E[(Exception queue)]
    A[Approvals: separation of duties,<br/>2 approvers > 5 000]
    J[Journal CSV export<br/>balanced, not_paid]
  end
  DB[(PostgreSQL<br/>audit_events append-only trigger)]
  UI[React UI] --> App
  U --> I
  M -->|X-Webhook-Secret| I
  I --> O --> X --> V --> C --> D --> P --> E
  E -->|correct / override with reason / reject| A --> J
  App --- DB
  J -->|CSV, human imports into ERP| ERP[Accounting system — out of scope]
  classDef u fill:#fde68a
```

## Components
| Layer | Files | Notes |
| --- | --- | --- |
| HTTP | `app/main.py`, `app/routers/api.py`, `app/security.py` | request log, security headers, rate limit, body limit, CORS, API-key roles |
| Text | `services/ocr.py` | `pypdf` layout text if ≥ 40 chars, else render ≤ 5 pages at 200 dpi and run `tesseract --psm 6 tsv`; mean word confidence |
| Extraction | `services/extraction.py` | label regexes, EU/US number parsing, line-item table parser, OCR noise cleanup; returns `None` rather than guessing |
| Rules | `services/rules.py`, `validation.py`, `matching.py`, `vendors.py` | 24 exception codes with severity and overridability |
| Workflow | `services/pipeline.py`, `workflow.py` | status machine: `needs_review → ready_for_approval → partially_approved → approved → exported` (or `rejected`) |
| Metrics | `services/metrics.py`, `evaluation.py` | dashboard numbers computed from rows; evaluation compares the immutable first extraction with `ground_truth.json` |
| Data | `models.py`, `migrations/` | Alembic migration; CHECK constraints on statuses; trigger forbids UPDATE/DELETE on `audit_events` |

## Invoice lifecycle
```mermaid
stateDiagram-v2
  [*] --> needs_review: blocking exception
  [*] --> ready_for_approval: no blocking exception
  needs_review --> ready_for_approval: correction / override with reason
  ready_for_approval --> needs_review: correction raises new exception
  ready_for_approval --> partially_approved: 1st approval (amount > threshold)
  ready_for_approval --> approved
  partially_approved --> approved: 2nd distinct approver
  needs_review --> rejected
  ready_for_approval --> rejected
  partially_approved --> needs_review: correction invalidates approvals
  approved --> exported: journal export (once)
  exported --> [*]
```

## Trust boundaries
1. **Documents and e-mail bodies** are untrusted. They are parsed by regexes into typed fields; nothing in them is executed,
   sent to a model, or used as a file path. Uploads are identified by magic bytes, not the file name; stored under a generated name.
2. **OCR binaries** run as subprocesses with an argument list (no shell), a timeout and a page cap, inside a temp directory.
3. **Human actors**: in production the API key decides the actor and role (clerk uploads/corrects, approver approves,
   controller overrides/exports). Separation of duties is checked against the audit history, not client input.
4. **n8n** is a separate trust zone: it can only call the intake webhook (shared secret) and read-only endpoints with a
   `viewer` (read-only) key; it cannot approve, export or pay.
5. **Accounting system**: the CSV leaves the system through a human. Cells starting with `= + - @` are prefixed with `'`.

## Failure paths
| Failure | Behaviour |
| --- | --- |
| Tesseract / poppler missing or times out | invoice stored with `unreadable` exception (not overridable); never auto-approved |
| Low OCR confidence (< 60) | `low_ocr_confidence` warning; fields shown with confidence badges |
| Field missing | stays empty, `missing_field` blocking exception — never defaulted |
| Totals don't add up | `total_mismatch` / `line_sum_mismatch`, not overridable; human must correct |
| Same upload retried | same `Idempotency-Key` or same sha256 → existing invoice returned / `duplicate_file` |
| Approval retried | idempotent per (invoice, approver, decision) |
| Correction after approval | approvals invalidated, invoice re-validated |
| Export retried | `Idempotency-Key` returns the same batch; invoices already exported are excluded |
| DB error | 503 with no internals; transaction rolled back |
| Unknown exception | 500 with generic message; error type logged, never the document text |
