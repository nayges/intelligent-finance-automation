"""Application configuration loaded from environment variables (never from source code).

Secrets (database password, API keys, webhook secret) are only read from the environment or a git-ignored `.env`.
"""
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Intelligent Finance Automation (AP)"
    # demo: open access on localhost, actor names typed in the UI, synthetic data, demo endpoints enabled.
    # production: every /api route except health/meta needs an API key; the key determines the actor and role.
    app_mode: Literal["demo", "production"] = "demo"
    database_url: str = "postgresql+psycopg://finance:finance_local_dev@localhost:5433/finance"

    # Production identities: comma-separated "name:role:key" triples, role in {viewer, clerk, approver, controller}.
    # Example: API_KEYS="dana:clerk:<random>,omar:approver:<random>,lee:approver:<random>"
    api_keys: SecretStr | None = None
    webhook_secret: SecretStr | None = None  # for the n8n ingestion webhook (X-Webhook-Secret)

    # OCR / extraction
    tesseract_cmd: str = "tesseract"
    pdftoppm_cmd: str = "pdftoppm"
    ocr_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    ocr_dpi: int = Field(default=200, ge=72, le=600)
    ocr_max_pages: int = Field(default=5, ge=1, le=50)
    min_ocr_confidence: float = Field(default=60.0, ge=0, le=100)
    min_text_chars: int = Field(default=40, ge=1)

    # Policy
    allowed_currencies: str = "CAD,USD,EUR,GBP"
    price_tolerance_pct: Decimal = Field(default=Decimal("1.0"), ge=0, le=100)
    price_tolerance_abs: Decimal = Field(default=Decimal("0.01"), ge=0)
    amount_tolerance: Decimal = Field(default=Decimal("0.01"), ge=0)  # rounding slack for tax/total checks
    second_approval_threshold: Decimal = Field(default=Decimal("5000.00"), ge=0)
    duplicate_window_days: int = Field(default=7, ge=0, le=365)

    # Labor-capacity estimate (documented in docs/METRICS.md). Estimates, not cash savings.
    manual_minutes_per_invoice: float = Field(default=8.0, ge=0)
    review_minutes_per_exception: float = Field(default=4.0, ge=0)
    clerk_hourly_cost: float = Field(default=38.0, ge=0)

    sample_data_dir: str = ""
    upload_dir: str = ""  # where original documents are kept (default backend/var/uploads)
    max_upload_bytes: int = Field(default=10_000_000, ge=1024)
    cors_origins: str = "http://localhost:5220,http://127.0.0.1:5220"
    rate_limit_per_minute: int = Field(default=600, ge=1)

    @model_validator(mode="after")
    def _check(self):
        if self.app_mode == "production" and not (self.api_keys and self.api_keys.get_secret_value().strip()):
            raise ValueError("API_KEYS must be set in production mode")
        return self

    @property
    def currency_set(self) -> set[str]:
        return {c.strip().upper() for c in self.allowed_currencies.split(",") if c.strip()}

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
