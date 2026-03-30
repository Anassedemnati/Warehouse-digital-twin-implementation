"""
WDT — Shared test fixtures.

Provides an in-memory SQLite database, test session, and factory
helpers so that individual tests don't need their own DB setup.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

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
    ZoneCode,
)


@pytest.fixture()
def db() -> Session:
    """Yield a fresh in-memory SQLite session for each test."""
    engine = create_engine("sqlite:///:memory:", echo=False)
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(bind=engine, expire_on_commit=False)
    session = TestSession()
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine)


# ── Factory helpers ─────────────────────────────────────────────────────


def make_article(
    db: Session,
    *,
    sku: str | None = None,
    category: str = "B",
    reorder_point: int = 10,
    reorder_quantity: int = 50,
    lead_time_days: int = 7,
    unit_cost: float = 5.0,
) -> Article:
    """Insert and return a test article."""
    art = Article(
        id=uuid.uuid4(),
        sku=sku or f"TEST-{uuid.uuid4().hex[:6].upper()}",
        name=f"Test Article {uuid.uuid4().hex[:4]}",
        category=category,
        reorder_point=reorder_point,
        reorder_quantity=reorder_quantity,
        lead_time_days=lead_time_days,
        unit_cost=unit_cost,
    )
    db.add(art)
    db.flush()
    return art


def make_location(
    db: Session,
    *,
    zone: str = "A",
    distance: float = 10.0,
    max_capacity: int = 100,
) -> StorageLocation:
    """Insert and return a test storage location."""
    loc = StorageLocation(
        id=uuid.uuid4(),
        zone=zone,
        aisle="01",
        rack="R1",
        level="L1",
        position=f"P{uuid.uuid4().hex[:2]}",
        max_capacity_units=max_capacity,
        location_type=LocationType.PICK,
        distance_from_dock_meters=distance,
    )
    db.add(loc)
    db.flush()
    return loc


def make_stock(
    db: Session,
    article: Article,
    location: StorageLocation,
    qty: int = 50,
) -> StockLevel:
    """Insert and return a stock level entry."""
    sl = StockLevel(
        id=uuid.uuid4(),
        article_id=article.id,
        location_id=location.id,
        quantity=qty,
        last_movement_at=datetime.now(timezone.utc),
    )
    db.add(sl)
    db.flush()
    return sl


def make_movement(
    db: Session,
    article: Article,
    *,
    from_loc: StorageLocation | None = None,
    to_loc: StorageLocation | None = None,
    qty: int = 5,
    mtype: str = "PICK",
    days_ago: int = 0,
) -> StockMovement:
    """Insert and return a stock movement."""
    mv = StockMovement(
        id=uuid.uuid4(),
        article_id=article.id,
        from_location_id=from_loc.id if from_loc else None,
        to_location_id=to_loc.id if to_loc else None,
        quantity=qty,
        movement_type=mtype,
        timestamp=datetime.now(timezone.utc) - timedelta(days=days_ago),
    )
    db.add(mv)
    db.flush()
    return mv


def make_supplier(
    db: Session,
    name: str = "Test Supplier",
    lead_time: int = 7,
    on_time: float = 0.95,
) -> Supplier:
    """Insert and return a test supplier."""
    s = Supplier(
        id=uuid.uuid4(),
        name=name,
        contact_email="test@example.com",
        avg_lead_time_days=lead_time,
        on_time_delivery_rate=on_time,
    )
    db.add(s)
    db.flush()
    return s


def make_order(
    db: Session,
    *,
    order_type: str = "OUTBOUND",
    status: str = "PENDING",
    priority: int = 2,
    lines_data: list[tuple[Article, StorageLocation, int]] | None = None,
    promised_hours_from_now: int | None = 48,
) -> Order:
    """Insert and return a test order (with optional lines)."""
    now = datetime.now(timezone.utc)
    o = Order(
        id=uuid.uuid4(),
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        order_type=order_type,
        status=status,
        priority=priority,
        promised_at=now + timedelta(hours=promised_hours_from_now) if promised_hours_from_now else None,
        total_lines=len(lines_data) if lines_data else 0,
    )
    db.add(o)
    db.flush()

    if lines_data:
        for art, loc, qty in lines_data:
            line = OrderLine(
                id=uuid.uuid4(),
                order_id=o.id,
                article_id=art.id,
                quantity_ordered=qty,
                storage_location_id=loc.id,
                status=OrderLineStatus.PENDING,
            )
            db.add(line)
        db.flush()

    return o
