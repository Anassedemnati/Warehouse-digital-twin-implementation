"""
WDT — Inventory Simulator Tests.

Tests three scenarios:
  1. Normal stock levels (no alerts).
  2. Stock below reorder point (LOW_STOCK alert).
  3. Zero stock (STOCKOUT alert).
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from simulation.inventory import InventorySimulator
from tests.conftest import make_article, make_location, make_movement, make_stock


class TestInventorySimulator:
    """Unit tests for InventorySimulator."""

    def test_normal_stock_no_alerts(self, db: Session) -> None:
        """When stock is well above reorder point, no reorder alerts."""
        art = make_article(db, reorder_point=10)
        loc = make_location(db)
        make_stock(db, art, loc, qty=100)
        # Create some PICK movements to provide consumption data
        for i in range(5):
            make_movement(db, art, from_loc=loc, qty=3, days_ago=i + 1)
        db.commit()

        sim = InventorySimulator()
        result = sim.simulate(db)

        # No reorder alerts
        assert len(result["reorder_alerts"]) == 0
        assert result["stockout_count"] == 0

    def test_low_stock_alert(self, db: Session) -> None:
        """When stock is at or below reorder_point, expect a LOW_STOCK alert."""
        art = make_article(db, reorder_point=50)
        loc = make_location(db)
        make_stock(db, art, loc, qty=10)  # qty < reorder_point
        db.commit()

        sim = InventorySimulator()
        result = sim.simulate(db)

        assert len(result["reorder_alerts"]) >= 1
        skus = [a["sku"] for a in result["reorder_alerts"]]
        assert art.sku in skus

        # Should have an alert in the alerts list
        alert_types = [a["type"] for a in result["alerts"]]
        assert "LOW_STOCK" in alert_types

    def test_stockout_alert(self, db: Session) -> None:
        """When stock is zero, expect a STOCKOUT (CRITICAL) alert."""
        art = make_article(db, reorder_point=10)
        loc = make_location(db)
        make_stock(db, art, loc, qty=0)
        db.commit()

        sim = InventorySimulator()
        result = sim.simulate(db)

        assert result["stockout_count"] >= 1
        alert_types = [a["type"] for a in result["alerts"]]
        assert "STOCKOUT" in alert_types

    def test_days_of_stock_calculation(self, db: Session) -> None:
        """Days-of-stock should be calculated from recent PICK movements."""
        art = make_article(db, reorder_point=5)
        loc = make_location(db)
        make_stock(db, art, loc, qty=60)

        # 30 PICK movements of 2 units each over 30 days → 2/day avg → 60/2 = 30 days
        for i in range(30):
            make_movement(db, art, from_loc=loc, qty=2, mtype="PICK", days_ago=i)
        db.commit()

        sim = InventorySimulator()
        result = sim.simulate(db)

        dos = result["days_of_stock"]
        art_id_str = str(art.id)
        assert art_id_str in dos
        # Should be approximately 30 days (60 stock / 2 per day)
        assert 25 <= dos[art_id_str] <= 35

    def test_capacity_utilization(self, db: Session) -> None:
        """Capacity utilization should be > 0 when stock exists."""
        art = make_article(db)
        loc = make_location(db, max_capacity=100)
        make_stock(db, art, loc, qty=50)
        db.commit()

        sim = InventorySimulator()
        result = sim.simulate(db)

        assert result["capacity_utilization"] > 0
