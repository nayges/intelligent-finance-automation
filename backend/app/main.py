"""FastAPI application entry point."""
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import BaseHTTPMiddleware

from . import __version__
from .config import get_settings
from .db import init_db
from .logging_setup import configure_logging
from .routers import api
from .security import BodySizeLimitMiddleware, RateLimitMiddleware, SecurityHeadersMiddleware

log = logging.getLogger("finance.http")


class RequestLogMiddleware(BaseHTTPMiddleware):
    """One structured line per request: id, method, path (no query string), status, duration. No bodies."""

    async def dispatch(self, request: Request, call_next):
        rid = uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        log.info("request", extra={"request_id": rid, "method": request.method, "path": request.url.path,
                                   "status": response.status_code, "duration_ms": round((time.perf_counter() - start) * 1000, 2)})
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=("Accounts-payable automation: invoice ingestion (PDF text or Tesseract OCR), structured extraction, currency and tax "
                     "validation, PO matching, duplicate detection, an exception queue, human approvals with separation of duties, "
                     "balanced journal CSV export and an append-only audit trail. It never pays anything. Demo mode uses fictional data."),
        lifespan=lifespan,
    )
    app.add_middleware(RequestLogMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RateLimitMiddleware, limit_per_minute=settings.rate_limit_per_minute)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_upload_bytes + 100_000)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_methods=["GET", "POST", "PATCH"],
                       allow_headers=["Content-Type", "X-API-Key", "Idempotency-Key"])

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        errors = [{"loc": [str(x) for x in e.get("loc", [])], "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return JSONResponse({"detail": "Validation failed", "errors": errors}, status_code=422)

    @app.exception_handler(SQLAlchemyError)
    async def db_handler(request: Request, exc: SQLAlchemyError):
        log.error("database error", extra={"error_type": type(exc).__name__})
        return JSONResponse({"detail": "Database error"}, status_code=503)

    @app.exception_handler(Exception)
    async def generic_handler(request: Request, exc: Exception):
        log.error("unhandled error", extra={"error_type": type(exc).__name__})
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    app.include_router(api.router)
    return app


app = create_app()
