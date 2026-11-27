"""Security middleware and dependencies: rate limiting, security headers, body size limit, key-based identities.

Separation of duties is enforced server-side: the person who uploaded or corrected an invoice cannot approve it,
and invoices above the threshold need two different approvers. In production the actor comes from the API key,
never from the request body.
"""
from __future__ import annotations

import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from .config import Settings, get_settings

ROLES = ("viewer", "clerk", "approver", "controller")  # viewer: read-only (e.g. the n8n digest workflows)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window, per-client-IP limiter (in-memory; suitable for a single instance)."""

    def __init__(self, app, limit_per_minute: int):
        super().__init__(app)
        self.limit = limit_per_minute
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith("/api") or request.url.path == "/api/health":
            return await call_next(request)
        key = request.client.host if request.client else "unknown"
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.limit:
                retry = int(60 - (now - q[0])) + 1
                return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429, headers={"Retry-After": str(retry)})
            q.append(now)
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if not request.url.path.startswith(("/docs", "/redoc")):
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        response.headers.setdefault("Cache-Control", "no-store")
        return response


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_bytes: int):
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next):
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > self.max_bytes:
            return JSONResponse({"detail": "Request body too large"}, status_code=413)
        return await call_next(request)


@dataclass(frozen=True)
class Actor:
    name: str | None  # None in demo mode: the name is taken from the request body
    role: str  # demo | viewer | clerk | approver | controller

    @property
    def is_demo(self) -> bool:
        return self.role == "demo"


def parse_keys(raw: str) -> list[tuple[str, str, str]]:
    out = []
    for part in raw.split(","):
        bits = part.strip().split(":")
        if len(bits) != 3 or bits[1] not in ROLES or len(bits[2]) < 16 or not bits[0]:
            raise ValueError("API_KEYS entries must look like name:role:key with role in viewer/clerk/approver/controller and a key of 16+ chars")
        out.append((bits[0], bits[1], bits[2]))
    return out


def current_actor(x_api_key: str | None = Header(default=None), settings: Settings = Depends(get_settings)) -> Actor:
    if settings.app_mode == "demo":
        return Actor(None, "demo")
    try:
        entries = parse_keys(settings.api_keys.get_secret_value() if settings.api_keys else "")
    except ValueError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, f"Server misconfigured: {exc}") from exc
    if x_api_key:
        for name, role, key in entries:
            if secrets.compare_digest(x_api_key.encode(), key.encode()):
                return Actor(name, role)
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing API key", headers={"WWW-Authenticate": "ApiKey"})


def require_roles(*roles: str):
    def dep(actor: Actor = Depends(current_actor)) -> Actor:
        if actor.is_demo or actor.role in roles:
            return actor
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"This action requires one of the roles: {', '.join(roles)}")

    return dep


def require_webhook(x_webhook_secret: str | None = Header(default=None), settings: Settings = Depends(get_settings)) -> str:
    if settings.app_mode == "demo" and not settings.webhook_secret:
        return "demo"
    exp = settings.webhook_secret.get_secret_value() if settings.webhook_secret else ""
    if not (exp and x_webhook_secret and secrets.compare_digest(x_webhook_secret.encode(), exp.encode())):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing webhook secret")
    return "webhook"


def resolve_actor_name(actor: Actor, body_name: str | None) -> str:
    """Production: the key's identity. Demo: the name typed in the UI (required)."""
    if not actor.is_demo:
        return actor.name or "unknown"
    if not body_name or not body_name.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "actor name is required")
    return body_name.strip()
