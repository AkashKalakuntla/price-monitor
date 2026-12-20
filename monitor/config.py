"""Settings read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    store_url: str
    fetcher: str
    alert_webhook_url: str | None
    min_price_change_pct: float
    request_delay_s: float
    max_pages: int


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/pricemon"),
        store_url=os.environ.get("STORE_URL", "http://localhost:8001").rstrip("/"),
        fetcher=os.environ.get("FETCHER", "playwright"),
        alert_webhook_url=os.environ.get("ALERT_WEBHOOK_URL") or None,
        min_price_change_pct=float(os.environ.get("MIN_PRICE_CHANGE_PCT", "1.0")),
        request_delay_s=float(os.environ.get("REQUEST_DELAY_S", "1.0")),
        max_pages=int(os.environ.get("MAX_PAGES", "50")),
    )
