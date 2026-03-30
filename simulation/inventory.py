"""
WDT — Inventory Simulator.

Analyses stock levels, detects reorder needs, calculates days-of-stock
remaining, and identifies dead stock across the warehouse.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from config import get_settings
from database.models import (
    Article,
    MovementType,
    StockLevel,
    StockMovement,
    StorageLocation,
)

logger = logging.getLogger(__name__)
settings = get_settings()

_DEAD_STOCK_DAYS = 90


class InventorySimulator:
    """Simulates and analyses warehouse inventory health."""

    def simulate(self, db: Session) -> Dict[str, Any]:
        """
        Run a full inventory simulation tick.

        Returns a dict with:
          - reorder_alerts: articles below reorder_point
          - dead_stock: articles with no movement in 90 days
          - days_of_stock: {article_id: estimated days remaining}
          - stockout_count: number of articles with zero stock
          - capacity_utilization: warehouse-wide fill %
          - stock_turnover: annualised turnover ratio
        """
        try:
            reorder_alerts = self._detect_reorder_alerts(db)
            dead_stock = self._detect_dead_stock(db)
            days_of_stock = self._calculate_days_of_stock(db)
            stockout_count = self._count_stockouts(db)
            capacity_util = self._calculate_capacity_utilization(db)
            stock_turnover = self._calculate_stock_turnover(db)

            alerts: List[Dict[str, Any]] = []
            for ra in reorder_alerts:
                alerts.append({
                    "type": "LOW_STOCK" if ra["total_qty"] > 0 else "STOCKOUT",
                    "severity": "CRITICAL" if ra["total_qty"] == 0 else "WARN",
                    "message": (
                        f"Article {ra['sku']} stock={ra['total_qty']} "
                        f"(reorder_point={ra['reorder_point']})"
                    ),
                    "article_id": str(ra["article_id"]),
                })
            for ds in dead_stock:
                alerts.append({
                    "type": "DEAD_STOCK",
                    "severity": "INFO",
                    "message": f"Article {ds['sku']} has had no movement for ≥{_DEAD_STOCK_DAYS} days.",
                    "article_id": str(ds["article_id"]),
                })

            return {
                "reorder_alerts": reorder_alerts,
                "dead_stock": dead_stock,
                "days_of_stock": days_of_stock,
                "stockout_count": stockout_count,
                "capacity_utilization": capacity_util,
                "stock_turnover": stock_turnover,
                "alerts": alerts,
            }
        except Exception:
            logger.exception("Inventory simulation failed.")
            return {"alerts": [], "stockout_count": 0, "capacity_utilization": 0.0, "stock_turnover": 0.0}

    # ── Reorder Detection ───────────────────────────────────────────

    def _detect_reorder_alerts(self, db: Session) -> List[Dict[str, Any]]:
        """Return articles whose total stock ≤ reorder_point."""
        stmt = (
            select(
                Article.id.label("article_id"),
                Article.sku,
                Article.name,
                Article.reorder_point,
                func.coalesce(func.sum(StockLevel.quantity), 0).label("total_qty"),
            )
            .outerjoin(StockLevel, StockLevel.article_id == Article.id)
            .where(Article.is_active == True)  # noqa: E712
            .group_by(Article.id)
            .having(func.coalesce(func.sum(StockLevel.quantity), 0) <= Article.reorder_point)
        )
        rows = db.execute(stmt).all()
        return [
            {
                "article_id": r.article_id,
                "sku": r.sku,
                "name": r.name,
                "reorder_point": r.reorder_point,
                "total_qty": r.total_qty,
            }
            for r in rows
        ]

    # ── Dead Stock Detection ────────────────────────────────────────

    def _detect_dead_stock(self, db: Session) -> List[Dict[str, Any]]:
        """Return articles with no stock movement in the last 90 days."""
        cutoff = datetime.now(timezone.utc) - timedelta(days=_DEAD_STOCK_DAYS)

        # Subquery: articles that DO have recent movement
        recent_moved = (
            select(StockMovement.article_id)
            .where(StockMovement.timestamp >= cutoff)
            .distinct()
            .subquery()
        )

        stmt = (
            select(Article.id.label("article_id"), Article.sku, Article.name)
            .outerjoin(recent_moved, Article.id == recent_moved.c.article_id)
            .where(Article.is_active == True, recent_moved.c.article_id.is_(None))  # noqa: E712
        )
        rows = db.execute(stmt).all()
        return [{"article_id": r.article_id, "sku": r.sku, "name": r.name} for r in rows]

    # ── Days of Stock Remaining ─────────────────────────────────────

    def _calculate_days_of_stock(self, db: Session) -> Dict[str, Optional[float]]:
        """
        For each article, estimate days of stock remaining based on
        average daily consumption over the last 30 days.

        Returns: {article_id_str: days_remaining_or_None}
        """
        since = datetime.now(timezone.utc) - timedelta(days=30)
        days_elapsed = 30

        # Total stock per article
        stock_stmt = (
            select(
                StockLevel.article_id,
                func.sum(StockLevel.quantity).label("total_qty"),
            )
            .group_by(StockLevel.article_id)
        )
        stock_rows = {str(r.article_id): r.total_qty for r in db.execute(stock_stmt).all()}

        # Total consumed (PICK movements) per article in last 30 d
        pick_stmt = (
            select(
                StockMovement.article_id,
                func.sum(StockMovement.quantity).label("total_picked"),
            )
            .where(
                StockMovement.movement_type == MovementType.PICK,
                StockMovement.timestamp >= since,
            )
            .group_by(StockMovement.article_id)
        )
        pick_rows = {str(r.article_id): r.total_picked for r in db.execute(pick_stmt).all()}

        result: Dict[str, Optional[float]] = {}
        for aid, qty in stock_rows.items():
            consumed = pick_rows.get(aid, 0)
            if consumed and consumed > 0:
                avg_daily = consumed / days_elapsed
                result[aid] = round(qty / avg_daily, 1)
            else:
                result[aid] = None  # no consumption → infinite
        return result

    # ── Stockout Count ──────────────────────────────────────────────

    def _count_stockouts(self, db: Session) -> int:
        """Count articles with zero total stock."""
        stmt = (
            select(func.count())
            .select_from(Article)
            .outerjoin(StockLevel, StockLevel.article_id == Article.id)
            .where(Article.is_active == True)  # noqa: E712
            .group_by(Article.id)
            .having(func.coalesce(func.sum(StockLevel.quantity), 0) == 0)
        )
        # This returns one row per article at 0 stock; count them
        rows = db.execute(stmt).all()
        return len(rows)

    # ── Capacity Utilization ────────────────────────────────────────

    def _calculate_capacity_utilization(self, db: Session) -> float:
        """Return warehouse-wide capacity utilization as a fraction [0..1]."""
        stmt = select(
            func.coalesce(func.sum(StockLevel.quantity), 0).label("used"),
            func.coalesce(func.sum(StorageLocation.max_capacity_units), 1).label("total"),
        ).outerjoin(StockLevel, StockLevel.location_id == StorageLocation.id)

        row = db.execute(stmt).first()
        if row and row.total > 0:
            return round(row.used / row.total, 4)
        return 0.0

    # ── Stock Turnover ──────────────────────────────────────────────

    def _calculate_stock_turnover(self, db: Session) -> float:
        """
        Annualised stock turnover = (total PICK qty last 30 d / avg stock) × 12.
        """
        since = datetime.now(timezone.utc) - timedelta(days=30)

        pick_total = db.scalar(
            select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
                StockMovement.movement_type == MovementType.PICK,
                StockMovement.timestamp >= since,
            )
        ) or 0

        avg_stock = db.scalar(
            select(func.coalesce(func.avg(StockLevel.quantity), 1))
        ) or 1

        if avg_stock == 0:
            return 0.0
        return round((pick_total / avg_stock) * 12, 2)

    # ── Demand Spike Scenario ───────────────────────────────────────

    def simulate_demand_spike(
        self, db: Session, *, spike_pct: float = 0.0
    ) -> Dict[str, Any]:
        """
        What-if scenario: what happens if demand increases by *spike_pct*%?

        Recalculates days-of-stock with inflated consumption rate.
        """
        dos = self._calculate_days_of_stock(db)
        factor = 1 + (spike_pct / 100)
        adjusted: Dict[str, Optional[float]] = {}
        articles_at_risk: List[str] = []

        for aid, days in dos.items():
            if days is not None:
                new_days = round(days / factor, 1)
                adjusted[aid] = new_days
                if new_days < 7:
                    articles_at_risk.append(aid)
            else:
                adjusted[aid] = None

        return {
            "scenario_type": "demand_spike",
            "demand_spike_pct": spike_pct,
            "adjusted_days_of_stock": adjusted,
            "articles_at_risk": articles_at_risk,
            "message": (
                f"With a {spike_pct}% demand increase, "
                f"{len(articles_at_risk)} article(s) would have <7 days of stock."
            ),
        }
