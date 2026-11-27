# Build context: repository root (see docker-compose.yml)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SAMPLE_DATA_DIR=/app/sample-data UPLOAD_DIR=/data/uploads
WORKDIR /app/backend

# OCR toolchain: Tesseract (English) and poppler (pdftoppm) for scanned PDFs.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng poppler-utils \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 appuser && mkdir -p /data/uploads && chown appuser /data/uploads
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/migrations ./migrations
COPY backend/alembic.ini ./alembic.ini
COPY sample-data /app/sample-data

USER appuser
EXPOSE 8120
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8120/api/health').status==200 else 1)"
# Migrations run on startup (app.db.init_db -> alembic upgrade head).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8120", "--proxy-headers"]
