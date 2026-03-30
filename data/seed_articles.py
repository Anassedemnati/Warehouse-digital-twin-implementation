"""
WDT — Seed Articles, Suppliers, Stock, Movements & Orders.

This script populates the database with realistic sample data:
  - 50 articles across 5 categories
  - 3 suppliers
  - Stock levels at random locations
  - 200 historical stock movements (last 30 days)
  - 20 sample orders (mixed inbound / outbound)

Run with:  python -m data.seed_articles
"""

from __future__ import annotations

import logging
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure project root is on sys.path when running as __main__
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy.orm import Session

from database.connection import SessionLocal, engine
from database.models import (
    ABCCategory,
    Article,
    Base,
    LocationType,
    MovementType,
    Order,
    OrderLine,
    OrderLineStatus,
    OrderStatus,
    OrderType,
    StockLevel,
    StockMovement,
    StorageLocation,
    Supplier,
    SupplierArticle,
)
from data.seed_warehouse import seed_warehouse

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ── Article Master Data ─────────────────────────────────────────────────

_ARTICLES = [
    # (sku, name, category, unit, weight, volume, reorder_pt, reorder_qty, lead_time, cost)
    # Electronics (10)
    ("ELEC-001", "Circuit Board PCB-A1", "A", "EA", 0.15, 0.001, 50, 200, 14, 12.50),
    ("ELEC-002", "LED Display Module", "A", "EA", 0.25, 0.002, 30, 100, 10, 28.00),
    ("ELEC-003", "Power Supply Unit 24V", "A", "EA", 1.20, 0.005, 20, 80, 12, 45.00),
    ("ELEC-004", "USB-C Connector", "A", "EA", 0.01, 0.0001, 200, 1000, 7, 0.85),
    ("ELEC-005", "Micro Controller ESP32", "A", "EA", 0.03, 0.0002, 100, 500, 10, 3.20),
    ("ELEC-006", "Resistor Pack 1K", "B", "PK", 0.05, 0.0003, 80, 400, 5, 1.20),
    ("ELEC-007", "Capacitor Ceramic 10uF", "B", "PK", 0.04, 0.0002, 80, 400, 5, 0.95),
    ("ELEC-008", "Heat Sink Aluminium", "B", "EA", 0.30, 0.003, 40, 150, 8, 4.50),
    ("ELEC-009", "Ribbon Cable 40P", "C", "EA", 0.10, 0.001, 15, 60, 7, 2.80),
    ("ELEC-010", "Solder Wire 1mm", "C", "KG", 1.00, 0.0005, 10, 30, 5, 22.00),
    # Packaging (10)
    ("PACK-001", "Cardboard Box 40x30x20", "A", "EA", 0.35, 0.024, 100, 500, 3, 0.85),
    ("PACK-002", "Bubble Wrap Roll 50m", "A", "RL", 2.50, 0.100, 20, 50, 3, 15.00),
    ("PACK-003", "Stretch Film Pallet", "B", "RL", 3.00, 0.050, 15, 40, 5, 8.50),
    ("PACK-004", "Packing Tape 50mm", "B", "RL", 0.20, 0.002, 50, 200, 3, 1.60),
    ("PACK-005", "Foam Insert Custom", "B", "EA", 0.10, 0.005, 60, 300, 7, 0.55),
    ("PACK-006", "Label Thermal 100x50", "A", "RL", 0.30, 0.003, 30, 100, 3, 4.20),
    ("PACK-007", "Poly Bag 30x40cm", "C", "PK", 0.50, 0.010, 40, 200, 3, 3.00),
    ("PACK-008", "Desiccant Sachet 5g", "C", "PK", 0.50, 0.005, 20, 100, 5, 6.00),
    ("PACK-009", "Corner Protector Card", "C", "PK", 1.00, 0.020, 10, 50, 5, 5.00),
    ("PACK-010", "Void Fill Paper 50m", "C", "RL", 4.00, 0.150, 8, 30, 4, 12.00),
    # Raw Materials (10)
    ("RAWM-001", "Aluminium Sheet 2mm", "A", "SH", 5.40, 0.004, 25, 100, 14, 35.00),
    ("RAWM-002", "Steel Rod 10mm", "A", "MT", 6.17, 0.0001, 30, 60, 14, 8.00),
    ("RAWM-003", "Copper Wire 1.5mm", "B", "KG", 1.00, 0.0001, 20, 50, 10, 14.00),
    ("RAWM-004", "Plastic Pellet ABS", "B", "KG", 1.00, 0.001, 50, 200, 7, 2.50),
    ("RAWM-005", "Rubber Gasket O-Ring", "B", "PK", 0.20, 0.001, 40, 200, 7, 3.80),
    ("RAWM-006", "Glass Pane 300x300", "C", "EA", 2.00, 0.003, 10, 40, 14, 12.00),
    ("RAWM-007", "Silicone Sealant 300ml", "C", "EA", 0.40, 0.0003, 15, 60, 5, 4.50),
    ("RAWM-008", "Epoxy Resin 1L", "C", "EA", 1.10, 0.001, 10, 30, 7, 18.00),
    ("RAWM-009", "Sandpaper 120 Grit", "C", "PK", 0.15, 0.001, 20, 80, 3, 2.20),
    ("RAWM-010", "Thread Loctite 50ml", "C", "EA", 0.06, 0.0001, 10, 40, 5, 7.50),
    # Finished Goods (10)
    ("FING-001", "Assembled Widget A", "A", "EA", 2.50, 0.010, 15, 60, 0, 120.00),
    ("FING-002", "Assembled Widget B", "A", "EA", 3.00, 0.015, 10, 40, 0, 185.00),
    ("FING-003", "Control Panel CP-500", "A", "EA", 5.00, 0.030, 8, 30, 0, 350.00),
    ("FING-004", "Sensor Module SM-10", "B", "EA", 0.50, 0.002, 20, 80, 0, 65.00),
    ("FING-005", "Motor Assembly MA-3", "B", "EA", 8.00, 0.040, 5, 20, 0, 210.00),
    ("FING-006", "Cable Harness CH-7", "B", "EA", 1.20, 0.008, 12, 50, 0, 42.00),
    ("FING-007", "Enclosure Box EB-2", "C", "EA", 3.50, 0.025, 6, 25, 0, 55.00),
    ("FING-008", "Display Unit DU-1", "C", "EA", 1.80, 0.012, 8, 30, 0, 95.00),
    ("FING-009", "Battery Pack BP-5", "C", "EA", 0.70, 0.003, 10, 40, 0, 30.00),
    ("FING-010", "Accessory Kit AK-1", "C", "EA", 0.40, 0.005, 15, 60, 0, 18.00),
    # Consumables (10)
    ("CONS-001", "Safety Gloves Nitrile M", "A", "BX", 0.80, 0.010, 30, 100, 3, 8.00),
    ("CONS-002", "Cleaning Cloth 40x40", "B", "PK", 0.50, 0.008, 20, 80, 3, 5.50),
    ("CONS-003", "Lubricant Spray 400ml", "B", "EA", 0.45, 0.0004, 15, 50, 5, 6.20),
    ("CONS-004", "Marker Pen Black", "C", "PK", 0.20, 0.002, 10, 40, 3, 3.50),
    ("CONS-005", "Cable Tie 200mm", "A", "PK", 0.30, 0.003, 40, 200, 3, 2.00),
    ("CONS-006", "Isopropyl Alcohol 1L", "B", "EA", 1.00, 0.001, 10, 30, 5, 7.00),
    ("CONS-007", "Anti-Static Mat 60x40", "C", "EA", 0.90, 0.024, 5, 15, 7, 22.00),
    ("CONS-008", "First Aid Kit Refill", "C", "EA", 1.50, 0.008, 3, 10, 5, 35.00),
    ("CONS-009", "Battery AA 4-Pack", "C", "PK", 0.12, 0.001, 20, 80, 3, 2.80),
    ("CONS-010", "Hand Sanitiser 500ml", "C", "EA", 0.55, 0.0005, 10, 40, 3, 4.00),
]

# ── Suppliers ───────────────────────────────────────────────────────────

_SUPPLIERS = [
    ("Global Components Ltd", "orders@globalcomp.example.com", 10, 0.92),
    ("PackRight Industries", "supply@packright.example.com", 4, 0.97),
    ("MetalWorks GmbH", "info@metalworks.example.com", 14, 0.88),
]


def seed_all(db: Session) -> None:
    """Run the full seed process."""
    logger.info("═══ Starting WDT seed data ═══")

    # 1 — Warehouse layout
    locations = seed_warehouse(db)
    zone_a_locs = [l for l in locations if l.zone == "A"]
    zone_b_locs = [l for l in locations if l.zone == "B"]
    zone_c_locs = [l for l in locations if l.zone == "C"]
    all_locs = zone_a_locs + zone_b_locs + zone_c_locs

    # 2 — Suppliers
    suppliers = []
    for name, email, lead, rate in _SUPPLIERS:
        s = Supplier(
            id=uuid.uuid4(),
            name=name,
            contact_email=email,
            avg_lead_time_days=lead,
            on_time_delivery_rate=rate,
        )
        suppliers.append(s)
    db.add_all(suppliers)
    db.flush()
    logger.info("Seeded %d suppliers.", len(suppliers))

    # 3 — Articles
    articles: list[Article] = []
    for sku, name, cat, uom, wt, vol, rop, roq, lt, cost in _ARTICLES:
        art = Article(
            id=uuid.uuid4(),
            sku=sku,
            name=name,
            category=cat,
            unit_of_measure=uom,
            weight_kg=wt,
            volume_m3=vol,
            reorder_point=rop,
            reorder_quantity=roq,
            lead_time_days=lt,
            unit_cost=cost,
        )
        articles.append(art)
    db.add_all(articles)
    db.flush()
    logger.info("Seeded %d articles.", len(articles))

    # 4 — Supplier ↔ Article links
    for art in articles:
        supplier = random.choice(suppliers)
        sa = SupplierArticle(
            id=uuid.uuid4(),
            supplier_id=supplier.id,
            article_id=art.id,
            supplier_sku=f"S-{art.sku}",
            supplier_lead_time_days=supplier.avg_lead_time_days,
            unit_cost=art.unit_cost * 0.7,
        )
        db.add(sa)
    db.flush()

    # 5 — Stock levels (distribute across locations)
    now = datetime.now(timezone.utc)
    stock_levels: list[StockLevel] = []
    for art in articles:
        # Place stock at 1-3 random locations appropriate to category
        if art.category == ABCCategory.A:
            locs = random.sample(zone_a_locs, min(2, len(zone_a_locs)))
        elif art.category == ABCCategory.B:
            locs = random.sample(zone_b_locs, min(2, len(zone_b_locs)))
        else:
            locs = random.sample(zone_c_locs, min(1, len(zone_c_locs)))

        for loc in locs:
            qty = random.randint(art.reorder_point, art.reorder_point * 3 + 1)
            sl = StockLevel(
                id=uuid.uuid4(),
                article_id=art.id,
                location_id=loc.id,
                quantity=qty,
                lot_number=f"LOT-{random.randint(1000, 9999)}",
                last_movement_at=now - timedelta(days=random.randint(0, 15)),
            )
            stock_levels.append(sl)
    db.add_all(stock_levels)
    db.flush()
    logger.info("Seeded %d stock level entries.", len(stock_levels))

    # 6 — Historical stock movements (200, last 30 days)
    movements: list[StockMovement] = []
    movement_types = [MovementType.PICK, MovementType.RECEIPT, MovementType.PUTAWAY, MovementType.TRANSFER]
    for _ in range(200):
        art = random.choice(articles)
        loc = random.choice(all_locs)
        mt = random.choice(movement_types)

        from_loc = loc.id if mt in (MovementType.PICK, MovementType.TRANSFER) else None
        to_loc = loc.id if mt in (MovementType.RECEIPT, MovementType.PUTAWAY, MovementType.TRANSFER) else None
        if mt == MovementType.TRANSFER:
            to_loc = random.choice(all_locs).id

        mv = StockMovement(
            id=uuid.uuid4(),
            article_id=art.id,
            from_location_id=from_loc,
            to_location_id=to_loc,
            quantity=random.randint(1, 50),
            movement_type=mt,
            timestamp=now - timedelta(days=random.randint(0, 30), hours=random.randint(0, 23)),
            operator_id=f"OP-{random.randint(100, 199)}",
        )
        movements.append(mv)
    db.add_all(movements)
    db.flush()
    logger.info("Seeded %d stock movements.", len(movements))

    # 7 — Sample orders (20)
    statuses_out = [OrderStatus.PENDING, OrderStatus.PICKING, OrderStatus.PACKED, OrderStatus.DISPATCHED]
    statuses_in = [OrderStatus.PENDING, OrderStatus.PACKED, OrderStatus.DISPATCHED]
    orders: list[Order] = []
    for i in range(1, 21):
        is_inbound = i <= 7
        o_type = OrderType.INBOUND if is_inbound else OrderType.OUTBOUND
        o_status = random.choice(statuses_in if is_inbound else statuses_out)
        created = now - timedelta(days=random.randint(0, 14), hours=random.randint(0, 12))
        promised = created + timedelta(days=random.randint(1, 5))
        dispatched = (created + timedelta(days=random.randint(1, 3))) if o_status == OrderStatus.DISPATCHED else None

        num_lines = random.randint(1, 5)
        order = Order(
            id=uuid.uuid4(),
            order_number=f"{'PO' if is_inbound else 'SO'}-2026-{i:04d}",
            order_type=o_type,
            status=o_status,
            customer_id=None if is_inbound else f"CUST-{random.randint(100, 999)}",
            supplier_id=random.choice(suppliers).id if is_inbound else None,
            created_at=created,
            promised_at=promised,
            dispatched_at=dispatched,
            total_lines=num_lines,
            priority=random.randint(1, 5),
        )
        db.add(order)
        db.flush()

        # Order lines
        line_articles = random.sample(articles, min(num_lines, len(articles)))
        for la in line_articles:
            pick_loc = random.choice(all_locs)
            qty = random.randint(1, 20)
            picked = qty if o_status in (OrderStatus.PACKED, OrderStatus.DISPATCHED) else 0
            line = OrderLine(
                id=uuid.uuid4(),
                order_id=order.id,
                article_id=la.id,
                quantity_ordered=qty,
                quantity_picked=picked,
                storage_location_id=pick_loc.id,
                status=OrderLineStatus.PICKED if picked else OrderLineStatus.PENDING,
            )
            db.add(line)

        orders.append(order)

    db.commit()
    logger.info("Seeded %d orders.", len(orders))
    logger.info("═══ Seed complete ═══")


# ── CLI entry point ─────────────────────────────────────────────────────

if __name__ == "__main__":
    logger.info("Creating tables…")
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        # Check if data already exists
        existing = db.query(Article).first()
        if existing:
            logger.warning("Data already exists — skipping seed.")
        else:
            seed_all(db)
    finally:
        db.close()
