"""
WDT — KPI & Dashboard Endpoints.

Current KPIs, history trends, and aggregated dashboard data.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from database.connection import get_db
from database import crud
from database.schemas import (
    AlertResponse,
    KPIDashboardResponse,
    KPISnapshotResponse,
)
from simulation.engine import get_simulation

router = APIRouter(prefix="/kpi", tags=["KPI"])


# ── CURRENT ─────────────────────────────────────────────────────────────


@router.get(
    "/current",
    response_model=Optional[KPISnapshotResponse],
    summary="Latest KPI snapshot",
)
def current_kpi(db: Session = Depends(get_db)):
    """Return the most recent KPI snapshot."""
    return crud.get_latest_kpi(db)


# ── HISTORY ─────────────────────────────────────────────────────────────


@router.get(
    "/history",
    response_model=List[KPISnapshotResponse],
    summary="KPI history",
    description="Returns KPI snapshots over a configurable time range.",
)
def kpi_history(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
):
    """Return KPI snapshots for the last N days."""
    return list(crud.get_kpi_history(db, days=days))


# ── DASHBOARD AGGREGATE ────────────────────────────────────────────────


@router.get(
    "/dashboard",
    response_model=KPIDashboardResponse,
    summary="Dashboard data",
    description=(
        "Single endpoint returning the latest KPIs, top alerts, "
        "and simulation engine status."
    ),
)
def dashboard_data(db: Session = Depends(get_db)):
    """Aggregated payload for the dashboard front-end."""
    sim = get_simulation()
    kpi = crud.get_latest_kpi(db)
    alerts = crud.get_active_alerts(db, limit=20)

    return KPIDashboardResponse(
        current_kpi=kpi,
        alerts=alerts,  # type: ignore[arg-type]
        simulation_running=sim.running,
    )
