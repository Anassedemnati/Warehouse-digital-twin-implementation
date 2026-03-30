"""
WDT — SimPy Simulation Engine.

Orchestrates all sub-simulators in a continuous loop.
Each *tick* (configurable via SIMULATION_TICK_SECONDS):
  1. Reads latest state from the database.
  2. Runs inventory, order-flow, supply-chain, and optimizer simulators.
  3. Writes predictions, alerts, and KPI snapshots back to the DB.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import simpy
from sqlalchemy.orm import Session

from config import get_settings
from database.connection import SessionLocal
from database import crud
from database.models import (
    Alert,
    AlertSeverity,
    AlertType,
    KPISnapshot,
)
from simulation.inventory import InventorySimulator
from simulation.orders import OrderFlowSimulator
from simulation.supply_chain import SupplyChainSimulator
from simulation.optimizer import StorageOptimizer

logger = logging.getLogger(__name__)
settings = get_settings()


class WarehouseSimulation:
    """
    Core simulation engine built on top of SimPy.

    The engine runs a continuous loop — each tick pulls the latest
    warehouse state, runs all sub-simulations, and persists results.
    """

    def __init__(self) -> None:
        self.env: simpy.Environment = simpy.Environment()
        self.running: bool = False
        self.tick_count: int = 0
        self.last_tick_at: Optional[datetime] = None
        self._task: Optional[asyncio.Task] = None  # type: ignore[type-arg]

        # Latest results cache (for GET /simulation/state)
        self.predictions: List[Dict[str, Any]] = []
        self.alerts: List[Dict[str, Any]] = []

        # Sub-simulators
        self.inventory_sim = InventorySimulator()
        self.order_sim = OrderFlowSimulator()
        self.supply_chain_sim = SupplyChainSimulator()
        self.optimizer = StorageOptimizer()

    # ── Lifecycle ───────────────────────────────────────────────────

    async def start(self) -> None:
        """Start the simulation loop as a background asyncio task."""
        if self.running:
            logger.warning("Simulation is already running.")
            return
        self.running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("Simulation engine started (tick=%ds).", settings.SIMULATION_TICK_SECONDS)

    async def stop(self) -> None:
        """Gracefully stop the simulation loop."""
        self.running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Simulation engine stopped after %d ticks.", self.tick_count)

    def get_state(self) -> Dict[str, Any]:
        """Return a snapshot of the current simulation state."""
        return {
            "running": self.running,
            "tick_count": self.tick_count,
            "last_tick_at": self.last_tick_at.isoformat() if self.last_tick_at else None,
            "predictions": self.predictions,
            "alerts": self.alerts,
        }

    # ── Main Loop ───────────────────────────────────────────────────

    async def _loop(self) -> None:
        """Continuous tick loop running at SIMULATION_TICK_SECONDS."""
        while self.running:
            try:
                await self._tick()
            except Exception:
                logger.exception("Error in simulation tick #%d", self.tick_count)
            await asyncio.sleep(settings.SIMULATION_TICK_SECONDS)

    async def _tick(self) -> None:
        """Execute one simulation tick."""
        db: Session = SessionLocal()
        try:
            self.tick_count += 1
            self.last_tick_at = datetime.now(timezone.utc)
            logger.debug("Tick #%d started.", self.tick_count)

            # Step the SimPy environment forward by one tick
            self.env.run(until=self.env.now + 1)

            # 1 — Inventory simulation
            inv_result = self.inventory_sim.simulate(db)

            # 2 — Order-flow simulation
            order_result = self.order_sim.simulate(db)

            # 3 — Supply-chain risk simulation
            sc_result = self.supply_chain_sim.simulate(db)

            # 4 — Optimizer suggestions (slot re-assignment)
            opt_result = self.optimizer.suggest_reassignments(db)

            # Aggregate predictions
            self.predictions = [
                {"source": "inventory", **inv_result},
                {"source": "orders", **order_result},
                {"source": "supply_chain", **sc_result},
                {"source": "optimizer", **opt_result},
            ]

            # Aggregate alerts
            self.alerts = (
                inv_result.get("alerts", [])
                + order_result.get("alerts", [])
                + sc_result.get("alerts", [])
            )

            # Persist KPI snapshot
            self._save_kpi_snapshot(db, inv_result, order_result)

            logger.debug("Tick #%d completed.", self.tick_count)
        finally:
            db.close()

    # ── Manual Trigger ──────────────────────────────────────────────

    async def run_single_tick(self) -> Dict[str, Any]:
        """Run one tick manually (for the POST /simulation/run endpoint)."""
        await self._tick()
        return self.get_state()

    # ── Scenario Runner ─────────────────────────────────────────────

    def run_scenario(
        self,
        db: Session,
        *,
        scenario_type: str,
        supplier_id: Optional[str] = None,
        delay_days: int = 0,
        demand_spike_pct: float = 0.0,
    ) -> Dict[str, Any]:
        """
        Execute a what-if scenario without persisting changes.

        Supported types:
          - ``supplier_delay``  — simulate a supplier delaying by N days.
          - ``demand_spike``    — simulate a demand increase by X %.
        """
        if scenario_type == "supplier_delay":
            return self.supply_chain_sim.simulate_disruption(
                db, supplier_id=supplier_id, delay_days=delay_days
            )
        elif scenario_type == "demand_spike":
            return self.inventory_sim.simulate_demand_spike(
                db, spike_pct=demand_spike_pct
            )
        else:
            return {"error": f"Unknown scenario type: {scenario_type}"}

    # ── Helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _save_kpi_snapshot(
        db: Session,
        inv_result: Dict[str, Any],
        order_result: Dict[str, Any],
    ) -> None:
        """Persist a KPI snapshot from the latest tick results."""
        try:
            crud.create_kpi_snapshot(
                db,
                fulfillment_rate=order_result.get("fulfillment_rate", 0.0),
                picking_accuracy=order_result.get("picking_accuracy", 0.0),
                stock_turnover=inv_result.get("stock_turnover", 0.0),
                capacity_utilization=inv_result.get("capacity_utilization", 0.0),
                avg_order_cycle_minutes=order_result.get("avg_cycle_minutes", 0.0),
                stockout_count=inv_result.get("stockout_count", 0),
            )
        except Exception:
            logger.exception("Failed to persist KPI snapshot.")


# ─── Singleton ──────────────────────────────────────────────────────────

_simulation_instance: Optional[WarehouseSimulation] = None


def get_simulation() -> WarehouseSimulation:
    """Return the global simulation instance (creates one if needed)."""
    global _simulation_instance
    if _simulation_instance is None:
        _simulation_instance = WarehouseSimulation()
    return _simulation_instance
