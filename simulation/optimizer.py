"""
WDT — Storage & Picking Optimizer.

- ABC-analysis-based slot assignment (A articles closest to dock).
- Nearest-neighbour picking route optimization.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from database.models import (
    ABCCategory,
    Article,
    Order,
    OrderLine,
    StockLevel,
    StorageLocation,
)

logger = logging.getLogger(__name__)


class StorageOptimizer:
    """Optimizes slot assignment and picking routes."""

    # ── Slot Assignment (ABC) ───────────────────────────────────────

    def optimize_slot_assignment(
        self, db: Session
    ) -> List[Dict[str, Any]]:
        """
        Assign articles to locations following ABC analysis:
          - A articles → locations with lowest distance_from_dock_meters
          - B articles → medium-distance locations
          - C articles → farthest locations

        Returns a list of recommended {article_id, new_location_id,
        current_distance, new_distance, savings_meters}.
        """
        # 1 — Rank articles by category priority
        articles = db.scalars(
            select(Article).where(Article.is_active == True).order_by(Article.category)  # noqa: E712
        ).all()

        # 2 — Get available locations sorted by distance (closest first)
        locations = db.scalars(
            select(StorageLocation)
            .where(StorageLocation.is_active == True)  # noqa: E712
            .order_by(StorageLocation.distance_from_dock_meters)
        ).all()

        if not articles or not locations:
            return []

        # 3 — Build current article→distance lookup
        current_map: Dict[uuid.UUID, float] = {}
        for art in articles:
            # Find the location with the most stock for this article
            stmt = (
                select(StockLevel)
                .options(joinedload(StockLevel.location))
                .where(StockLevel.article_id == art.id)
                .order_by(StockLevel.quantity.desc())
            )
            top = db.scalars(stmt).first()
            if top and top.location:
                current_map[art.id] = top.location.distance_from_dock_meters
            else:
                current_map[art.id] = 0.0

        # 4 — Assign: A articles first, then B, then C
        priority_order = {ABCCategory.A: 0, ABCCategory.B: 1, ABCCategory.C: 2}
        sorted_articles = sorted(articles, key=lambda a: priority_order.get(a.category, 2))

        assignments: List[Dict[str, Any]] = []
        used_locations: set = set()

        for art in sorted_articles:
            for loc in locations:
                if loc.id not in used_locations:
                    current_dist = current_map.get(art.id, 0.0)
                    new_dist = loc.distance_from_dock_meters
                    assignments.append({
                        "article_id": str(art.id),
                        "sku": art.sku,
                        "category": art.category.value if hasattr(art.category, "value") else str(art.category),
                        "new_location_id": str(loc.id),
                        "new_location_label": loc.label,
                        "current_distance": current_dist,
                        "new_distance": new_dist,
                        "savings_meters": round(current_dist - new_dist, 2),
                    })
                    used_locations.add(loc.id)
                    break

        return assignments

    # ── Picking Route (Nearest Neighbour) ───────────────────────────

    def optimize_picking_route(
        self, db: Session, order_id: uuid.UUID
    ) -> Dict[str, Any]:
        """
        Given an order, calculate the nearest-neighbour picking route.

        Algorithm:
          - Start at the dock (distance = 0).
          - At each step, go to the nearest un-visited pick location.
          - Return total distance and ordered list of steps.
        """
        order = db.scalars(
            select(Order)
            .options(
                joinedload(Order.lines)
                .joinedload(OrderLine.storage_location)
            )
            .where(Order.id == order_id)
        ).unique().first()

        if not order:
            return {"error": "Order not found", "steps": [], "total_distance_meters": 0, "estimated_time_minutes": 0}

        # Build list of pick points
        picks: List[Dict[str, Any]] = []
        for line in order.lines:
            loc = line.storage_location
            if not loc:
                continue
            # Resolve article for label
            art = db.get(Article, line.article_id)
            picks.append({
                "order_line_id": line.id,
                "article_sku": art.sku if art else "???",
                "location_label": loc.label,
                "quantity": line.quantity_ordered,
                "distance_from_dock": loc.distance_from_dock_meters,
                "x": loc.distance_from_dock_meters,  # 1-D simplification
            })

        if not picks:
            return {
                "order_id": str(order_id),
                "steps": [],
                "total_distance_meters": 0,
                "estimated_time_minutes": 0,
            }

        # Nearest-neighbour
        route: List[Dict[str, Any]] = []
        remaining = list(picks)
        current_x = 0.0
        total_dist = 0.0
        seq = 0

        while remaining:
            # Find nearest
            nearest_idx = min(range(len(remaining)), key=lambda i: abs(remaining[i]["x"] - current_x))
            nearest = remaining.pop(nearest_idx)
            dist_from_prev = abs(nearest["x"] - current_x)
            total_dist += dist_from_prev
            current_x = nearest["x"]
            seq += 1

            route.append({
                "sequence": seq,
                "order_line_id": str(nearest["order_line_id"]),
                "article_sku": nearest["article_sku"],
                "location_label": nearest["location_label"],
                "quantity": nearest["quantity"],
                "distance_from_previous_meters": round(dist_from_prev, 2),
            })

        # Estimate time: 0.5 min per metre + 0.1 min per unit
        total_units = sum(s["quantity"] for s in route)
        est_time = total_dist * 0.5 + total_units * 0.1

        return {
            "order_id": str(order_id),
            "total_distance_meters": round(total_dist, 2),
            "estimated_time_minutes": round(est_time, 1),
            "steps": route,
        }

    # ── Suggest Reassignments (for engine tick) ─────────────────────

    def suggest_reassignments(self, db: Session) -> Dict[str, Any]:
        """
        Light-weight version for the simulation tick.
        Returns top-10 articles that would benefit most from slot reassignment.
        """
        try:
            assignments = self.optimize_slot_assignment(db)
            # Filter to those with positive savings and sort descending
            beneficial = [a for a in assignments if a["savings_meters"] > 0]
            beneficial.sort(key=lambda a: a["savings_meters"], reverse=True)
            top = beneficial[:10]
            total_savings = sum(a["savings_meters"] for a in top)

            return {
                "reassignment_candidates": top,
                "total_potential_savings_meters": round(total_savings, 2),
                "count": len(top),
            }
        except Exception:
            logger.exception("Optimizer suggest_reassignments failed.")
            return {"reassignment_candidates": [], "total_potential_savings_meters": 0, "count": 0}
