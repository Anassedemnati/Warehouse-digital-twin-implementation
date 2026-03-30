"""
WDT — Alert Engine.

Checks all KPIs against thresholds and raises typed alerts.
Alerts are persisted to the ``alerts`` table and can be broadcast
via WebSocket.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from config import get_settings
from database.models import (
    Alert,
    AlertSeverity,
    AlertType,
    Article,
    KPISnapshot,
    Order,
    OrderStatus,
    StockLevel,
    StockMovement,
    StorageLocation,
)

logger = logging.getLogger(__name__)
settings = get_settings()


class AlertEngine:
    """Evaluates warehouse state and raises alerts."""

    def check_all(self, db: Session) -> List[Dict[str, Any]]:
        """
        Run all alert checks and return a list of alert dicts.

        Each alert: ``{alert_type, severity, message, article_id?, order_id?, ...}``
        """
        alerts: List[Dict[str, Any]] = []
        alerts.extend(self._check_stockouts(db))
        alerts.extend(self._check_low_stock(db))
        alerts.extend(self._check_orders_at_risk(db))
        alerts.extend(self._check_capacity(db))
        alerts.extend(self._check_dead_stock(db))

        # Persist alerts
        for a in alerts:
            try:
                self._persist(db, a)
            except Exception:
                logger.exception("Failed to persist alert: %s", a)

        return alerts

    # ── STOCKOUT ────────────────────────────────────────────────────

    @staticmethod
    def _check_stockouts(db: Session) -> List[Dict[str, Any]]:
        """Articles with zero total stock."""
        stmt = (
            select(
                Article.id,
                Article.sku,
                func.coalesce(func.sum(StockLevel.quantity), 0).label("qty"),
            )
            .outerjoin(StockLevel, StockLevel.article_id == Article.id)
            .where(Article.is_active == True)  # noqa: E712
            .group_by(Article.id)
            .having(func.coalesce(func.sum(StockLevel.quantity), 0) == 0)
        )
        rows = db.execute(stmt).all()
        return [
            {
                "alert_type": AlertType.STOCKOUT.value,
                "severity": AlertSeverity.CRITICAL.value,
                "message": f"STOCKOUT: Article {r.sku} has 0 units in the warehouse.",
                "article_id": r.id,
            }
            for r in rows
        ]

    # ── LOW STOCK ───────────────────────────────────────────────────

    @staticmethod
    def _check_low_stock(db: Session) -> List[Dict[str, Any]]:
        """Articles below their reorder_point (but > 0)."""
        stmt = (
            select(
                Article.id,
                Article.sku,
                Article.reorder_point,
                func.coalesce(func.sum(StockLevel.quantity), 0).label("qty"),
            )
            .outerjoin(StockLevel, StockLevel.article_id == Article.id)
            .where(Article.is_active == True, Article.reorder_point > 0)  # noqa: E712
            .group_by(Article.id)
            .having(
                func.coalesce(func.sum(StockLevel.quantity), 0).between(
                    1, Article.reorder_point
                )
            )
        )
        rows = db.execute(stmt).all()
        return [
            {
                "alert_type": AlertType.LOW_STOCK.value,
                "severity": AlertSeverity.WARN.value,
                "message": (
                    f"LOW STOCK: Article {r.sku} has {r.qty} units "
                    f"(reorder point = {r.reorder_point})."
                ),
                "article_id": r.id,
            }
            for r in rows
        ]

    # ── ORDER AT RISK ───────────────────────────────────────────────

    @staticmethod
    def _check_orders_at_risk(db: Session) -> List[Dict[str, Any]]:
        """Orders whose promised_at is within 24 h and still not dispatched."""
        now = datetime.now(timezone.utc)
        horizon = now + timedelta(hours=24)
        stmt = (
            select(Order)
            .where(
                Order.promised_at.isnot(None),
                Order.promised_at <= horizon,
                Order.status.notin_([OrderStatus.DISPATCHED, OrderStatus.CANCELLED]),
            )
        )
        orders = db.scalars(stmt).all()
        return [
            {
                "alert_type": AlertType.ORDER_AT_RISK.value,
                "severity": AlertSeverity.WARN.value,
                "message": (
                    f"ORDER AT RISK: Order {o.order_number} "
                    f"(promised {o.promised_at}) may miss its deadline."
                ),
                "order_id": o.id,
            }
            for o in orders
        ]

    # ── CAPACITY CRITICAL ───────────────────────────────────────────

    @staticmethod
    def _check_capacity(db: Session) -> List[Dict[str, Any]]:
        """Storage locations over 95% capacity."""
        locations = db.scalars(
            select(StorageLocation).where(StorageLocation.is_active == True)  # noqa: E712
        ).all()
        alerts: List[Dict[str, Any]] = []
        for loc in locations:
            if loc.max_capacity_units == 0:
                continue
            usage = loc.current_units / loc.max_capacity_units
            if usage >= 0.95:
                alerts.append({
                    "alert_type": AlertType.CAPACITY_CRITICAL.value,
                    "severity": AlertSeverity.WARN.value,
                    "message": (
                        f"CAPACITY CRITICAL: Location {loc.label} is at "
                        f"{usage:.0%} capacity ({loc.current_units}/{loc.max_capacity_units})."
                    ),
                    "location_id": loc.id,
                })
        return alerts

    # ── DEAD STOCK ──────────────────────────────────────────────────

    @staticmethod
    def _check_dead_stock(db: Session) -> List[Dict[str, Any]]:
        """Articles with no movement in the last 90 days."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=90)
        recent = (
            select(StockMovement.article_id)
            .where(StockMovement.timestamp >= cutoff)
            .distinct()
            .subquery()
        )
        stmt = (
            select(Article.id, Article.sku)
            .outerjoin(recent, Article.id == recent.c.article_id)
            .where(Article.is_active == True, recent.c.article_id.is_(None))  # noqa: E712
        )
        rows = db.execute(stmt).all()
        return [
            {
                "alert_type": AlertType.DEAD_STOCK.value,
                "severity": AlertSeverity.INFO.value,
                "message": f"DEAD STOCK: Article {r.sku} has had no movement for ≥90 days.",
                "article_id": r.id,
            }
            for r in rows
        ]

    # ── Persist ─────────────────────────────────────────────────────

    @staticmethod
    def _persist(db: Session, alert_data: Dict[str, Any]) -> Alert:
        """Write an alert record to the database."""
        alert = Alert(
            alert_type=alert_data["alert_type"],
            severity=alert_data["severity"],
            message=alert_data["message"],
            article_id=alert_data.get("article_id"),
            order_id=alert_data.get("order_id"),
            location_id=alert_data.get("location_id"),
            supplier_id=alert_data.get("supplier_id"),
        )
        db.add(alert)
        db.commit()
        db.refresh(alert)
        return alert
