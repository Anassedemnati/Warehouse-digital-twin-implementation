"""
WDT — Order-Flow Simulator.

Analyses the current order queue, estimates picking times, detects
orders at risk of missing their promised delivery date, and calculates
fulfilment KPIs.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from database.models import (
    Order,
    OrderLine,
    OrderStatus,
    OrderType,
    StorageLocation,
)

logger = logging.getLogger(__name__)

# Picking time model: distance_from_dock * 0.5 + quantity * 0.1  (minutes)
_DISTANCE_FACTOR = 0.5  # minutes per metre
_QUANTITY_FACTOR = 0.1   # minutes per unit


class OrderFlowSimulator:
    """Simulates and analyses the warehouse order pipeline."""

    def simulate(self, db: Session) -> Dict[str, Any]:
        """
        Run one order-flow simulation tick.

        Returns:
          - queue: priority-sorted list of active orders
          - at_risk: orders that will likely miss promised_at
          - fulfillment_rate: dispatched / total
          - picking_accuracy: quantity_picked / quantity_ordered
          - avg_cycle_minutes: mean time from creation to dispatch
          - alerts: ORDER_AT_RISK alerts
        """
        try:
            queue = self._build_priority_queue(db)
            at_risk = self._detect_at_risk(queue)
            fulfillment_rate = self._calc_fulfillment_rate(db)
            picking_accuracy = self._calc_picking_accuracy(db)
            avg_cycle = self._calc_avg_cycle_minutes(db)

            alerts: List[Dict[str, Any]] = []
            for o in at_risk:
                alerts.append({
                    "type": "ORDER_AT_RISK",
                    "severity": "WARN",
                    "message": (
                        f"Order {o['order_number']} (prio={o['priority']}) "
                        f"may miss deadline {o['promised_at']}. "
                        f"Est. pick time: {o['estimated_pick_minutes']:.1f} min."
                    ),
                    "order_id": str(o["order_id"]),
                })

            return {
                "queue": queue,
                "at_risk": at_risk,
                "fulfillment_rate": fulfillment_rate,
                "picking_accuracy": picking_accuracy,
                "avg_cycle_minutes": avg_cycle,
                "alerts": alerts,
            }
        except Exception:
            logger.exception("Order-flow simulation failed.")
            return {
                "queue": [],
                "at_risk": [],
                "fulfillment_rate": 0.0,
                "picking_accuracy": 0.0,
                "avg_cycle_minutes": 0.0,
                "alerts": [],
            }

    # ── Priority Queue ──────────────────────────────────────────────

    def _build_priority_queue(self, db: Session) -> List[Dict[str, Any]]:
        """
        Fetch active orders and sort by priority (ascending) then
        promised_at (soonest first).  Estimate picking time for each.
        """
        stmt = (
            select(Order)
            .options(joinedload(Order.lines).joinedload(OrderLine.storage_location))
            .where(Order.status.in_([OrderStatus.PENDING, OrderStatus.PICKING]))
            .order_by(Order.priority, Order.promised_at.nulls_last())
        )
        orders = db.scalars(stmt).unique().all()

        queue: List[Dict[str, Any]] = []
        for order in orders:
            pick_min = self._estimate_picking_time(order)
            queue.append({
                "order_id": order.id,
                "order_number": order.order_number,
                "order_type": order.order_type.value if hasattr(order.order_type, "value") else str(order.order_type),
                "status": order.status.value if hasattr(order.status, "value") else str(order.status),
                "priority": order.priority,
                "total_lines": order.total_lines,
                "promised_at": order.promised_at.isoformat() if order.promised_at else None,
                "estimated_pick_minutes": round(pick_min, 1),
            })
        return queue

    # ── Picking Time Estimation ─────────────────────────────────────

    @staticmethod
    def _estimate_picking_time(order: Order) -> float:
        """
        Picking time model:
          sum(distance_from_dock * 0.5 + quantity_ordered * 0.1) minutes.
        """
        total = 0.0
        for line in order.lines:
            distance = 0.0
            if line.storage_location:
                distance = line.storage_location.distance_from_dock_meters
            total += distance * _DISTANCE_FACTOR + line.quantity_ordered * _QUANTITY_FACTOR
        return total

    # ── At-Risk Detection ───────────────────────────────────────────

    def _detect_at_risk(self, queue: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        An order is *at risk* if:
          now + estimated_pick_minutes > promised_at
        """
        now = datetime.now(timezone.utc)
        at_risk: List[Dict[str, Any]] = []
        for item in queue:
            if item["promised_at"] is None:
                continue
            promised = datetime.fromisoformat(item["promised_at"])
            finish_est = now + __import__("datetime").timedelta(minutes=item["estimated_pick_minutes"])
            if finish_est > promised:
                at_risk.append(item)
        return at_risk

    # ── KPI: Fulfilment Rate ────────────────────────────────────────

    @staticmethod
    def _calc_fulfillment_rate(db: Session) -> float:
        """Fraction of outbound orders that are DISPATCHED."""
        total = db.scalar(
            select(func.count()).select_from(Order).where(
                Order.order_type == OrderType.OUTBOUND
            )
        ) or 0
        if total == 0:
            return 0.0
        dispatched = db.scalar(
            select(func.count()).select_from(Order).where(
                Order.order_type == OrderType.OUTBOUND,
                Order.status == OrderStatus.DISPATCHED,
            )
        ) or 0
        return round(dispatched / total, 4)

    # ── KPI: Picking Accuracy ───────────────────────────────────────

    @staticmethod
    def _calc_picking_accuracy(db: Session) -> float:
        """sum(quantity_picked) / sum(quantity_ordered) across all order lines."""
        row = db.execute(
            select(
                func.coalesce(func.sum(OrderLine.quantity_picked), 0).label("picked"),
                func.coalesce(func.sum(OrderLine.quantity_ordered), 1).label("ordered"),
            )
        ).first()
        if row and row.ordered > 0:
            return round(row.picked / row.ordered, 4)
        return 0.0

    # ── KPI: Average Order Cycle ────────────────────────────────────

    @staticmethod
    def _calc_avg_cycle_minutes(db: Session) -> float:
        """Average minutes between created_at and dispatched_at for dispatched orders."""
        stmt = (
            select(Order.created_at, Order.dispatched_at)
            .where(Order.status == OrderStatus.DISPATCHED, Order.dispatched_at.isnot(None))
        )
        rows = db.execute(stmt).all()
        if not rows:
            return 0.0
        deltas = [(r.dispatched_at - r.created_at).total_seconds() / 60 for r in rows]
        return round(sum(deltas) / len(deltas), 1)
