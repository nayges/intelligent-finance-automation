# Dependency versions (pinned)

Backend (`backend/requirements.txt`): fastapi 0.115.6 · uvicorn 0.34.0 · sqlalchemy 2.0.36 · alembic 1.14.0 ·
psycopg[binary] 3.2.3 · pydantic 2.10.4 · pydantic-settings 2.7.0 · python-multipart 0.0.20 · pypdf 5.1.0.
Dev: pytest 8.3.4 · pytest-cov 6.0.0 · httpx 0.28.1 · reportlab 4.2.5 and pillow 11.0.0 (sample generator only).
Verified on Python 3.13.5 (local) and 3.12 (CI).

System: Tesseract 5.5.0 (local; CI uses Ubuntu's package) and poppler-utils (`pdftoppm`).

Frontend (`frontend/package.json`, exact versions + lockfile): react / react-dom 19.3.1 · react-router-dom 7.18.7 ·
recharts 2.15.4 · vite 6.4.6 · tailwindcss / @tailwindcss/vite 4.3.5 · typescript 5.8.3 · eslint 9.39.5.

E2E: @playwright/test 1.65.1 (Chromium). Database: PostgreSQL 17 (local), 16 (CI service). Automation: n8n 1.123.102.
