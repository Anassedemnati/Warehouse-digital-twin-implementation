"""
WDT — Simulation Endpoints.

Manual tick trigger, what-if scenarios, and simulation state access.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database.connection import get_db
from database.schemas import (
    ScenarioRequest,
    ScenarioResult,
    SimulationStateResponse,
)
from simulation.engine import get_simulation

router = APIRouter(prefix="/simulation", tags=["Simulation"])


# ── MANUAL TICK ─────────────────────────────────────────────────────────


@router.post(
    "/run",
    response_model=SimulationStateResponse,
    summary="Trigger a manual simulation tick",
    description="Immediately runs one simulation tick and returns the updated state.",
)
async def run_simulation_tick():
    """Run a single simulation tick manually."""
    sim = get_simulation()
    try:
        state = await sim.run_single_tick()
        return state
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Simulation tick failed: {exc}") from exc


# ── SCENARIO ────────────────────────────────────────────────────────────


@router.post(
    "/scenario",
    response_model=ScenarioResult,
    summary="Run a what-if scenario",
    description=(
        "Run a what-if simulation scenario without persisting changes. "
        "Supported types: 'supplier_delay', 'demand_spike'."
    ),
)
def run_scenario(payload: ScenarioRequest, db: Session = Depends(get_db)):
    """Execute a what-if scenario and return the impact analysis."""
    sim = get_simulation()
    result = sim.run_scenario(
        db,
        scenario_type=payload.type,
        supplier_id=str(payload.supplier_id) if payload.supplier_id else None,
        delay_days=payload.delay_days or 0,
        demand_spike_pct=payload.demand_spike_pct or 0.0,
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return ScenarioResult(
        scenario_type=result.get("scenario_type", payload.type),
        articles_at_risk=result.get("articles_at_risk", []),
        recommended_orders=result.get("recommended_orders", []),
        disruption_impact=result.get("details") if "details" in result else None,
        message=result.get("message", ""),
    )


# ── STATE SNAPSHOT ──────────────────────────────────────────────────────


@router.get(
    "/state",
    response_model=SimulationStateResponse,
    summary="Current simulation state",
    description="Returns the current state of the simulation engine.",
)
def simulation_state():
    """Return the current snapshot of the simulation engine."""
    sim = get_simulation()
    state = sim.get_state()
    return state


# ── PREDICTIONS ─────────────────────────────────────────────────────────


@router.get(
    "/predictions",
    summary="Active predictions and alerts",
    description="Returns all predictions and alerts from the last simulation tick.",
)
def simulation_predictions():
    """Return predictions and alerts from the latest tick."""
    sim = get_simulation()
    state = sim.get_state()
    return {
        "predictions": state.get("predictions", []),
        "alerts": state.get("alerts", []),
    }
