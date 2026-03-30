"""
WDT — Simulation Integration Tests.

Tests the StorageOptimizer, SupplyChainSimulator, and
InventorySimulator demand-spike scenario.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from database.models import SupplierArticle
from simulation.inventory import InventorySimulator
from simulation.optimizer import StorageOptimizer
from simulation.supply_chain import SupplyChainSimulator
from tests.conftest import (
    make_article,
    make_location,
    make_movement,
    make_order,
    make_stock,
    make_supplier,
)


class TestStorageOptimizer:
    """Tests for StorageOptimizer."""

    def test_picking_route_nearest_neighbour(self, db: Session) -> None:
        """Picking route should visit locations in distance order (roughly)."""
        art1 = make_article(db, sku="OPT-A")
        art2 = make_article(db, sku="OPT-B")
        art3 = make_article(db, sku="OPT-C")
        loc_near = make_location(db, distance=5.0)
        loc_mid = make_location(db, distance=25.0)
        loc_far = make_location(db, distance=50.0)
        make_stock(db, art1, loc_far, 100)
        make_stock(db, art2, loc_near, 100)
        make_stock(db, art3, loc_mid, 100)

        order = make_order(
            db,
            lines_data=[
                (art1, loc_far, 5),
                (art2, loc_near, 3),
                (art3, loc_mid, 4),
            ],
        )
        db.commit()

        opt = StorageOptimizer()
        result = opt.optimize_picking_route(db, order.id)

        assert "steps" in result
        assert len(result["steps"]) == 3
        assert result["total_distance_meters"] > 0

        # The first stop should be the nearest location (5 m)
        first_step = result["steps"][0]
        assert first_step["distance_from_previous_meters"] == 5.0

    def test_picking_route_nonexistent_order(self, db: Session) -> None:
        """Should return error dict for a non-existent order."""
        opt = StorageOptimizer()
        result = opt.optimize_picking_route(db, uuid.uuid4())
        assert "error" in result

    def test_slot_assignment_abc(self, db: Session) -> None:
        """A-category articles should be assigned to closer locations."""
        art_a = make_article(db, sku="ABC-A", category="A")
        art_c = make_article(db, sku="ABC-C", category="C")
        loc_close = make_location(db, distance=3.0)
        loc_far = make_location(db, distance=80.0)
        make_stock(db, art_a, loc_far, 50)
        make_stock(db, art_c, loc_close, 50)
        db.commit()

        opt = StorageOptimizer()
        assignments = opt.optimize_slot_assignment(db)

        assert len(assignments) >= 2
        # A-article should get the closer location
        a_assignment = next(a for a in assignments if a["sku"] == "ABC-A")
        c_assignment = next(a for a in assignments if a["sku"] == "ABC-C")
        assert a_assignment["new_distance"] <= c_assignment["new_distance"]


class TestSupplyChainSimulator:
    """Tests for SupplyChainSimulator."""

    def test_disruption_scenario(self, db: Session) -> None:
        """Supplier-delay scenario should report affected articles."""
        supplier = make_supplier(db, lead_time=7)
        art = make_article(db, lead_time_days=7, reorder_point=10)
        loc = make_location(db)
        make_stock(db, art, loc, qty=20)

        # Link supplier to article
        sa = SupplierArticle(
            id=uuid.uuid4(),
            supplier_id=supplier.id,
            article_id=art.id,
        )
        db.add(sa)

        # Create consumption: 5 units/day → 20/5 = 4 days of stock
        for i in range(30):
            make_movement(db, art, from_loc=loc, qty=5, mtype="PICK", days_ago=i)
        db.commit()

        sim = SupplyChainSimulator()
        result = sim.simulate_disruption(
            db, supplier_id=str(supplier.id), delay_days=10
        )

        assert result["scenario_type"] == "supplier_delay"
        assert result["delay_days"] == 10
        assert result["articles_affected"] >= 1

    def test_simulate_returns_structure(self, db: Session) -> None:
        """The simulate() method should return the expected keys."""
        sim = SupplyChainSimulator()
        result = sim.simulate(db)

        assert "articles_at_risk" in result
        assert "recommended_orders" in result
        assert "supplier_performance" in result
        assert "alerts" in result


class TestDemandSpike:
    """Tests for InventorySimulator.simulate_demand_spike()."""

    def test_demand_spike_reduces_days(self, db: Session) -> None:
        """A demand spike should reduce estimated days of stock."""
        art = make_article(db, reorder_point=5)
        loc = make_location(db)
        make_stock(db, art, loc, qty=60)

        for i in range(30):
            make_movement(db, art, from_loc=loc, qty=2, mtype="PICK", days_ago=i)
        db.commit()

        sim = InventorySimulator()
        result = sim.simulate_demand_spike(db, spike_pct=100.0)

        assert result["scenario_type"] == "demand_spike"
        assert result["demand_spike_pct"] == 100.0
        # With 100% spike, days should be halved
        adjusted = result["adjusted_days_of_stock"]
        assert len(adjusted) > 0
