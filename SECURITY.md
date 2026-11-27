# Security

## Reporting
Please open a private security advisory on GitHub (Security → Report a vulnerability). Do not include real invoices.

## Model
* **Modes.** `APP_MODE=demo` (default): binds to 127.0.0.1, synthetic data, typed actor names (labelled as *not* authentication),
  `/api/demo/*` enabled. `APP_MODE=production`: start-up fails without `API_KEYS`; every route except health/meta needs
  `X-API-Key`; the key decides the actor and role; demo endpoints return 404.
* **Least privilege.** Roles: `viewer` (read-only), `clerk` (upload, correct), `approver` (approve/reject), `controller` (everything above plus override, export, master data).
  n8n gets only the webhook secret and, for digests, a `viewer` key. No role can pay; there is no payment code.
* **Separation of duties.** Uploader and correctors cannot approve; two distinct approvers above the threshold; checks use
  the audit history.
* **Untrusted documents.** Magic-byte sniffing (PDF/PNG/JPEG/TIFF/text), 10 MB limit, generated storage names, OCR subprocesses
  without a shell, with timeouts and a page cap. Document text is data: never executed, never sent to an LLM, never used in SQL
  (ORM parameters only). CSV export escapes formula prefixes.
* **Integrity.** Exact `Decimal` arithmetic (`NUMERIC(14,2)` in PostgreSQL); CHECK constraints on statuses; audit table is
  append-only via trigger; corrections invalidate approvals; exports are once-only and idempotent.
* **Logging.** JSON lines: request id, path, status, duration, event names and ids. E-mail addresses and bearer tokens are
  redacted; document text and amounts are not logged.
* **HTTP.** Security headers (CSP, X-Frame-Options DENY, nosniff, Referrer-Policy), CORS allow-list, in-memory rate limit, body limit.
* **Secrets.** Only `.env.example` with placeholders is committed; gitleaks runs in CI and was run on the full history before publishing.

## Known gaps
Static API keys (no SSO/rotation), in-memory rate limit, no malware scanning of uploads, documents on local disk without
encryption at rest or retention policy.
