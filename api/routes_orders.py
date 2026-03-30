"""
WDT — Order Management Endpoints.

CRUD for inbound / outbound orders, at-risk detection, and picking routes.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from database.connection import get_db
from database import crud
from database.schemas import (
    OrderCreate,
    OrderDetailResponse,
    OrderResponse,
    OrderStatusUpdate,
    PickingRouteResponse,
)
from simulation.optimizer import StorageOptimizer

router = APIRouter(prefix="/orders", tags=["Orders"])
_optimizer = StorageOptimizer()


# ── LIST ────────────────────────────────────────────────────────────────


@router.get(
    "",
    response_model=List[OrderResponse],
    summary="List orders",
    description="Paginated list of orders with optional status / type / date filters.",
)
def list_orders(
    status_filter: Optional[str] = Query(None, alias="status"),
    order_type: Optional[str] = Query(None),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Return filtered, paginated list of orders."""
    return list(
        crud.get_orders(
            db,
            status=status_filter,
            order_type=order_type,
            date_from=date_from,
            date_to=date_to,
            skip=skip,
            limit=limit,
        )
    )


# ── AT-RISK ORDERS ─────────────────────────────────────────────────────
# NOTE: must be registered before /{order_id} to avoid path capture.


@router.get(
    "/at-risk",
    response_model=List[OrderResponse],
    summary="At-risk orders",
    description="Orders likely to miss their promised delivery date.",
)
def at_risk_orders(db: Session = Depends(get_db)):
    """Return orders at risk of missing promised_at."""
    return list(crud.get_at_risk_orders(db))


# ── DETAIL ──────────────────────────────────────────────────────────────


@router.get(
    "/{order_id}",
    response_model=OrderDetailResponse,
    summary="Order detail",
    description="Full order with line items and picking status.",
)
def get_order(order_id: uuid.UUID, db: Session = Depends(get_db)):
    """Fetch a single order by ID including its line items."""
    order = crud.get_order(db, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order


# ── CREATE ──────────────────────────────────────────────────────────────


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create order",
    description="Create a new inbound or outbound order with line items.",
)
def create_order(payload: OrderCreate, db: Session = Depends(get_db)):
    """Create a new order."""
    try:
        return crud.create_order(db, payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ── STATUS UPDATE ───────────────────────────────────────────────────────


@router.put(
    "/{order_id}/status",
    response_model=OrderResponse,
    summary="Update order status",
)
def update_order_status(
    order_id: uuid.UUID,
    payload: OrderStatusUpdate,
    db: Session = Depends(get_db),
):
    """Transition an order to a new status."""
    order = crud.update_order_status(db, order_id, payload)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return order


# ── PICKING ROUTE ───────────────────────────────────────────────────────


@router.get(
    "/picking-route/{order_id}",
    response_model=PickingRouteResponse,
    summary="Optimized picking route",
    description="Nearest-neighbour picking route for a specific order.",
)
def picking_route(order_id: uuid.UUID, db: Session = Depends(get_db)):
    """Calculate the optimized picking route for an order."""
    result = _optimizer.optimize_picking_route(db, order_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result
