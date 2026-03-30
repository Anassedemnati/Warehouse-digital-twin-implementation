"""
WDT — Warehouse Digital Twin: Configuration Module.

Loads all application settings from environment variables (.env file).
Uses pydantic-settings for type-safe configuration with defaults.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve the project root (directory containing this file)
_BASE_DIR = Path(__file__).resolve().parent
_ENV_FILE = _BASE_DIR / ".env"


class Settings(BaseSettings):
    """Application-wide configuration loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Database ────────────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql://wdt_user:wdt_password@localhost:5432/wdt_db"

    # ── WMS Integration ─────────────────────────────────────────────────
    WMS_API_URL: str = "https://your-wms-api.example.com/api/v1"
    WMS_API_KEY: str = "changeme-wms-api-key"

    # ── ERP Integration ─────────────────────────────────────────────────
    ERP_API_URL: str = "https://your-erp-api.example.com/api/v1"
    ERP_API_KEY: str = "changeme-erp-api-key"

    # ── Simulation ──────────────────────────────────────────────────────
    SIMULATION_TICK_SECONDS: int = 30
    REORDER_SAFETY_FACTOR: float = 1.5
    LOW_STOCK_ALERT_THRESHOLD: float = 0.15

    # ── Authentication (JWT) ────────────────────────────────────────────
    SECRET_KEY: str = "changeme-super-secret-key-at-least-32-chars"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    ALGORITHM: str = "HS256"

    # ── Application ─────────────────────────────────────────────────────
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"

    # ── Streamlit Dashboard ─────────────────────────────────────────────
    STREAMLIT_PORT: int = 8501
    API_BASE_URL: str = "http://localhost:8000"


@lru_cache()
def get_settings() -> Settings:
    """Return a cached Settings instance (singleton)."""
    return Settings()
