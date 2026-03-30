"""
WDT — Stock Management Endpoints.

Stock levels, movements, alerts, and inventory adjustments.
"""

from __future__ import annotations

import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from database.connection import get_db
from database import crud
from database.schemas import (
    StockAlertItem,
    StockLevelDetailResponse,
    StockLevelResponse,
    StockMovementCreate,
    StockMovementResponse,
    StorageLocationResponse,
    SupplierResponse,
)

router = APIRouter(prefix="/stock", tags=["Stock"])


# ── STORAGE LOCATIONS ───────────────────────────────────────────────────


@router.get(
    "/locations",
    response_model=List[StorageLocationResponse],
    summary="List storage locations",
    description="Returns storage locations optionally filtered by zone.",
)
def list_locations(
    zone: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(300, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    """List storage locations."""
    return list(crud.get_storage_locations(db, zone=zone, skip=skip, limit=limit))


# ── SUPPLIERS ───────────────────────────────────────────────────────────


@router.get(
    "/suppliers",
    response_model=List[SupplierResponse],
    summary="List suppliers",
    description="Returns all suppliers.",
)
def list_suppliers(db: Session = Depends(get_db)):
    """List all suppliers."""
    return list(crud.get_suppliers(db))


# ── ALL STOCK LEVELS ────────────────────────────────────────────────────


@router.get(
    "",
    response_model=List[StockLevelDetailResponse],
    summary="All stock levels",
    description="Returns stock levels per article per location.",
)
def list_stock_levels(
    skip: int = Query(0, ge=0),
    limit: int = Query(500, ge=1, le=2000),
    db: Session = Depends(get_db),
):
    """List all stock levels with article and location details."""
    return list(crud.get_all_stock_levels(db, skip=skip, limit=limit))


# ── STOCK FOR ONE ARTICLE ──────────────────────────────────────────────


@router.get(
    "/article/{article_id}",
    response_model=List[StockLevelResponse],
    summary="Stock for one article",
    description="Returns stock levels for a single article across all locations.",
)
def stock_for_article(article_id: uuid.UUID, db: Session = Depends(get_db)):
    """Get stock levels for a specific article."""
    return list(crud.get_stock_levels_for_article(db, article_id))


# ── RECORD A MOVEMENT ──────────────────────────────────────────────────


@router.post(
    "/movement",
    response_model=StockMovementResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a stock movement",
    description="Record a receipt, pick, put-away, transfer, or adjustment movement.",
)
def create_movement(payload: StockMovementCreate, db: Session = Depends(get_db)):
    """Record a stock movement and automatically adjust stock levels."""
    try:
        return crud.create_stock_movement(db, payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ── ALERTS (LOW STOCK / STOCKOUT) ──────────────────────────────────────


@router.get(
    "/alerts",
    response_model=List[StockAlertItem],
    summary="Stock alerts",
    description="Articles below their reorder point or at zero stock.",
)
def stock_alerts(db: Session = Depends(get_db)):
    """Return articles that are at or below their reorder point."""
    return crud.get_low_stock_articles(db)


# ── INVENTORY ADJUSTMENT ───────────────────────────────────────────────


@router.post(
    "/adjustment",
    response_model=StockMovementResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Inventory count adjustment",
    description="Record an inventory adjustment with a reason.",
)
def stock_adjustment(payload: StockMovementCreate, db: Session = Depends(get_db)):
    """
    Record an inventory adjustment.

    The ``movement_type`` should be ``ADJUSTMENT``.
    ``reason`` is required for audit trail.
    """
    if payload.movement_type != "ADJUSTMENT":
        raise HTTPException(
            status_code=400,
            detail="movement_type must be 'ADJUSTMENT' for this endpoint.",
        )
    if not payload.reason:
        raise HTTPException(
            status_code=400,
            detail="A reason is required for inventory adjustments.",
        )
    return crud.create_stock_movement(db, payload)
