# AI-assisted development

* **What the AI assistant did:** wrote most of the backend, frontend, invoice generator, tests, n8n workflows and
  documentation from the project brief; ran the test suites, the benchmark, the n8n live check and Playwright; captured the
  screenshots from the running app; fixed the bugs it found (listed in BENCHMARKS.md).
* **What the owner did:** chose the project and brief, set the constraints (synthetic data only, no fabricated results,
  human approval for consequential actions, no payments) and authorised publication to their GitHub account.
* **How results were kept honest:** every number in the docs comes from a command that was run on 2026-11-27; anything not
  run (Docker Compose, Windows setup, real invoices, ERP) is listed as a limitation; tuned and untuned accuracy are both reported.
* **Where reviewers should start:** `backend/app/services/validation.py`, `matching.py`, `workflow.py` and `tests/backend/`.
