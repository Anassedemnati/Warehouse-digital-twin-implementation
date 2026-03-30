"""
WDT — Database Connection.

Provides the SQLAlchemy engine, session factory, and a FastAPI dependency
that yields a scoped database session per request.
"""

from __future__ import annotations

from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from config import get_settings

settings = get_settings()

# ─── Engine ─────────────────────────────────────────────────────────────

engine = create_engine(
    settings.DATABASE_URL,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    echo=settings.DEBUG,
)

# ─── Session Factory ────────────────────────────────────────────────────

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


# ─── FastAPI Dependency ─────────────────────────────────────────────────


def get_db() -> Generator[Session, None, None]:
    """
    Yield a database session for the duration of a single request.

    The session is automatically closed when the request ends,
    regardless of whether an exception occurred.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
