"""
WDT — Supply-Chain Simulator.

Evaluates supplier risk, determines whether reorders should be placed
immediately to avoid stockouts, and simulates disruption scenarios.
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
    Supplier,
    SupplierArticle,
)

logger = logging.getLogger(__name__)
settings = get_settings()


class SupplyChainSimulator:
    """Analyses supplier risk and recommends reorders."""

    def simulate(self, db: Session) -> Dict[str, Any]:
        """
        Run one supply-chain simulation tick.

        Returns:
          - articles_at_risk: will stock out before next delivery?
          - recommended_orders: list of suggested purchase orders
          - supplier_performance: per-supplier metrics
          - alerts: SUPPLIER_DELAY alerts
        """
        try:
            articles_at_risk = self._find_articles_at_risk(db)
            recommended = self._build_recommendations(db, articles_at_risk)
            perf = self._supplier_performance(db)

            alerts: List[Dict[str, Any]] = []
            for art in articles_at_risk:
                alerts.append({
                    "type": "LOW_STOCK",
                    "severity": "WARN",
                    "message": (
                        f"Article {art['sku']} may stock out in {art['days_remaining']:.0f} day(s). "
                        f"Supplier lead time: {art['lead_time_days']} days."
                    ),
                    "article_id": str(art["article_id"]),
                })

            return {
                "articles_at_risk": articles_at_risk,
                "recommended_orders": recommended,
                "supplier_performance": perf,
                "alerts": alerts,
            }
        except Exception:
            logger.exception("Supply-chain simulation failed.")
            return {"articles_at_risk": [], "recommended_orders": [], "supplier_performance": [], "alerts": []}

    # ── Risk Detection ──────────────────────────────────────────────

    def _find_articles_at_risk(self, db: Session) -> List[Dict[str, Any]]:
        """
        For each active article with a supplier, check:
          days_of_stock_remaining < lead_time_days * safety_factor

        If so, the article is at risk of stocking out before a new
        delivery could arrive.
        """
        safety = settings.REORDER_SAFETY_FACTOR
        since = datetime.now(timezone.utc) - timedelta(days=30)

        articles = db.scalars(
            select(Article).where(Article.is_active == True)  # noqa: E712
        ).all()

        at_risk: List[Dict[str, Any]] = []
        for art in articles:
            # Total current stock
            total_qty = db.scalar(
                select(func.coalesce(func.sum(StockLevel.quantity), 0)).where(
                    StockLevel.article_id == art.id
                )
            ) or 0

            # Average daily consumption (PICK movements, last 30 d)
            consumed = db.scalar(
                select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
                    StockMovement.article_id == art.id,
                    StockMovement.movement_type == MovementType.PICK,
                    StockMovement.timestamp >= since,
                )
            ) or 0

            avg_daily = consumed / 30 if consumed > 0 else 0
            days_remaining = (total_qty / avg_daily) if avg_daily > 0 else 999

            required_lead = art.lead_time_days * safety

            if days_remaining < required_lead:
                at_risk.append({
                    "article_id": art.id,
                    "sku": art.sku,
                    "name": art.name,
                    "total_qty": total_qty,
                    "avg_daily_consumption": round(avg_daily, 2),
                    "days_remaining": round(days_remaining, 1),
                    "lead_time_days": art.lead_time_days,
                    "reorder_quantity": art.reorder_quantity,
                })

        return at_risk

    # ── Recommendations ─────────────────────────────────────────────

    @staticmethod
    def _build_recommendations(
        db: Session, at_risk: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Build purchase-order recommendations for at-risk articles."""
        recs: List[Dict[str, Any]] = []
        for art in at_risk:
            # Find preferred supplier
            sa = db.scalars(
                select(SupplierArticle).where(SupplierArticle.article_id == art["article_id"])
            ).first()

            supplier_name = "Unknown"
            supplier_id = None
            if sa:
                supplier = db.get(Supplier, sa.supplier_id)
                if supplier:
                    supplier_name = supplier.name
                    supplier_id = supplier.id

            recs.append({
                "article_id": str(art["article_id"]),
                "sku": art["sku"],
                "recommended_qty": art["reorder_quantity"] or int(art["avg_daily_consumption"] * art["lead_time_days"] * 1.5),
                "supplier_id": str(supplier_id) if supplier_id else None,
                "supplier_name": supplier_name,
                "urgency": "HIGH" if art["days_remaining"] < 3 else "MEDIUM",
            })
        return recs

    # ── Supplier Performance ────────────────────────────────────────

    @staticmethod
    def _supplier_performance(db: Session) -> List[Dict[str, Any]]:
        """Return per-supplier performance metrics."""
        suppliers = db.scalars(select(Supplier).where(Supplier.active == True)).all()  # noqa: E712
        return [
            {
                "supplier_id": str(s.id),
                "name": s.name,
                "avg_lead_time_days": s.avg_lead_time_days,
                "on_time_delivery_rate": s.on_time_delivery_rate,
            }
            for s in suppliers
        ]

    # ── Disruption Scenario ─────────────────────────────────────────

    def simulate_disruption(
        self,
        db: Session,
        *,
        supplier_id: Optional[str] = None,
        delay_days: int = 0,
    ) -> Dict[str, Any]:
        """
        What-if: a supplier is delayed by *delay_days* additional days.

        For every article supplied by that supplier, recalculate whether
        stock will run out before the delayed delivery.
        """
        since = datetime.now(timezone.utc) - timedelta(days=30)
        articles_affected: List[Dict[str, Any]] = []

        # Get articles linked to this supplier
        stmt = select(SupplierArticle)
        if supplier_id:
            stmt = stmt.where(SupplierArticle.supplier_id == supplier_id)
        sa_rows = db.scalars(stmt).all()

        for sa in sa_rows:
            art = db.get(Article, sa.article_id)
            if not art or not art.is_active:
                continue

            total_qty = db.scalar(
                select(func.coalesce(func.sum(StockLevel.quantity), 0)).where(
                    StockLevel.article_id == art.id
                )
            ) or 0

            consumed = db.scalar(
                select(func.coalesce(func.sum(StockMovement.quantity), 0)).where(
                    StockMovement.article_id == art.id,
                    StockMovement.movement_type == MovementType.PICK,
                    StockMovement.timestamp >= since,
                )
            ) or 0

            avg_daily = consumed / 30 if consumed > 0 else 0
            normal_lead = art.lead_time_days
            delayed_lead = normal_lead + delay_days
            days_remaining = (total_qty / avg_daily) if avg_daily > 0 else 999

            will_stockout = days_remaining < delayed_lead

            articles_affected.append({
                "article_id": str(art.id),
                "sku": art.sku,
                "days_remaining": round(days_remaining, 1),
                "normal_lead": normal_lead,
                "delayed_lead": delayed_lead,
                "will_stockout": will_stockout,
            })

        stockout_articles = [a for a in articles_affected if a["will_stockout"]]

        return {
            "scenario_type": "supplier_delay",
            "supplier_id": supplier_id,
            "delay_days": delay_days,
            "articles_affected": len(articles_affected),
            "articles_will_stockout": len(stockout_articles),
            "details": articles_affected,
            "articles_at_risk": [a["article_id"] for a in stockout_articles],
            "message": (
                f"A {delay_days}-day delay would cause stockout for "
                f"{len(stockout_articles)}/{len(articles_affected)} article(s)."
            ),
        }
