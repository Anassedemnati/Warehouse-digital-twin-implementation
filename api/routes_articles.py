"""
WDT — Article Management Endpoints.

Provides CRUD for warehouse articles / SKUs, including soft-delete
and a 30-day demand forecast.
"""

from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from database.connection import get_db
from database import crud
from database.schemas import (
    ArticleCreate,
    ArticleDetailResponse,
    ArticleResponse,
    ArticleUpdate,
)
from services.forecasting import generate_demand_forecast

router = APIRouter(prefix="/articles", tags=["Articles"])


# ── LIST ────────────────────────────────────────────────────────────────


@router.get(
    "",
    response_model=List[ArticleResponse],
    summary="List all articles",
    description="Returns a paginated, filterable list of active articles.",
)
def list_articles(
    category: Optional[str] = Query(None, regex="^[ABC]$", description="ABC category filter"),
    low_stock: bool = Query(False, description="If true, only return articles below reorder point"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list:
    """List articles with optional category and low-stock filters."""
    if low_stock:
        alerts = crud.get_low_stock_articles(db)
        return [
            crud.get_article(db, a["article_id"])
            for a in alerts
            if crud.get_article(db, a["article_id"]) is not None
        ]
    return list(crud.get_articles(db, category=category, skip=skip, limit=limit))


# ── DETAIL ──────────────────────────────────────────────────────────────


@router.get(
    "/{article_id}",
    response_model=ArticleDetailResponse,
    summary="Get article detail",
    description="Returns an article with its current stock levels across all locations.",
)
def get_article(article_id: uuid.UUID, db: Session = Depends(get_db)):
    """Fetch a single article by ID (includes stock levels)."""
    article = crud.get_article(db, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found.")
    return article


# ── CREATE ──────────────────────────────────────────────────────────────


@router.post(
    "",
    response_model=ArticleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new article",
)
def create_article(payload: ArticleCreate, db: Session = Depends(get_db)):
    """Create a new article / SKU in the master data."""
    existing = crud.get_article_by_sku(db, payload.sku)
    if existing:
        raise HTTPException(status_code=409, detail=f"SKU '{payload.sku}' already exists.")
    return crud.create_article(db, payload)


# ── UPDATE ──────────────────────────────────────────────────────────────


@router.put(
    "/{article_id}",
    response_model=ArticleResponse,
    summary="Update an article",
)
def update_article(
    article_id: uuid.UUID, payload: ArticleUpdate, db: Session = Depends(get_db)
):
    """Update an existing article's attributes (partial update)."""
    article = crud.update_article(db, article_id, payload)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found.")
    return article


# ── SOFT DELETE ─────────────────────────────────────────────────────────


@router.delete(
    "/{article_id}",
    response_model=ArticleResponse,
    summary="Deactivate (soft-delete) an article",
)
def delete_article(article_id: uuid.UUID, db: Session = Depends(get_db)):
    """Soft-delete an article by setting is_active = False."""
    article = crud.soft_delete_article(db, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found.")
    return article


# ── DEMAND FORECAST ─────────────────────────────────────────────────────


@router.get(
    "/{article_id}/forecast",
    summary="30-day demand forecast",
    description="Returns a 30-day demand forecast for the article based on historical movements.",
)
def forecast_article(article_id: uuid.UUID, db: Session = Depends(get_db)):
    """Generate a 30-day demand forecast for a single article."""
    article = crud.get_article(db, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found.")
    try:
        return generate_demand_forecast(db, article_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Forecast failed: {exc}") from exc
