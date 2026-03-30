"""
WDT — CRUD Operations.

Encapsulates all Create / Read / Update / Delete logic for the database.
Each function accepts a SQLAlchemy ``Session`` and the relevant Pydantic schema.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Sequence

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, joinedload

from database.models import (
    Alert,
    Article,
    KPISnapshot,
    Order,
    OrderLine,
    StockLevel,
    StockMovement,
    StorageLocation,
    Supplier,
    SupplierArticle,
)
from database.schemas import (
    ArticleCreate,
    ArticleUpdate,
    OrderCreate,
    OrderLineCreate,
    OrderStatusUpdate,
    StockLevelCreate,
    StockMovementCreate,
    SupplierCreate,
    SupplierUpdate,
)


# ═══════════════════════════════════════════════════════════════════════
# Articles
# ═══════════════════════════════════════════════════════════════════════


def get_articles(
    db: Session,
    *,
    category: Optional[str] = None,
    is_active: bool = True,
    skip: int = 0,
    limit: int = 100,
) -> Sequence[Article]:
    """Return a filtered, paginated list of articles."""
    stmt = select(Article).where(Article.is_active == is_active)
    if category:
        stmt = stmt.where(Article.category == category)
    stmt = stmt.order_by(Article.sku).offset(skip).limit(limit)
    return db.scalars(stmt).all()


def get_article(db: Session, article_id: uuid.UUID) -> Optional[Article]:
    """Return a single article by ID with eager-loaded stock levels."""
    stmt = (
        select(Article)
        .options(joinedload(Article.stock_levels))
        .where(Article.id == article_id)
    )
    return db.scalars(stmt).unique().first()


def get_article_by_sku(db: Session, sku: str) -> Optional[Article]:
    """Return a single article by SKU."""
    return db.scalars(select(Article).where(Article.sku == sku)).first()


def create_article(db: Session, payload: ArticleCreate) -> Article:
    """Insert a new article and return it."""
    article = Article(**payload.model_dump())
    db.add(article)
    db.commit()
    db.refresh(article)
    return article


def update_article(
    db: Session, article_id: uuid.UUID, payload: ArticleUpdate
) -> Optional[Article]:
    """Update an existing article with non-null fields from the payload."""
    article = db.get(Article, article_id)
    if article is None:
        return None
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(article, field, value)
    db.commit()
    db.refresh(article)
    return article


def soft_delete_article(db: Session, article_id: uuid.UUID) -> Optional[Article]:
    """Soft-delete an article (set is_active = False)."""
    article = db.get(Article, article_id)
    if article is None:
        return None
    article.is_active = False
    db.commit()
    db.refresh(article)
    return article


# ═══════════════════════════════════════════════════════════════════════
# Storage Locations
# ═══════════════════════════════════════════════════════════════════════


def get_storage_locations(
    db: Session,
    *,
    zone: Optional[str] = None,
    location_type: Optional[str] = None,
    skip: int = 0,
    limit: int = 200,
) -> Sequence[StorageLocation]:
    """Return storage locations with optional filters."""
    stmt = select(StorageLocation).where(StorageLocation.is_active == True)  # noqa: E712
    if zone:
        stmt = stmt.where(StorageLocation.zone == zone)
    if location_type:
        stmt = stmt.where(StorageLocation.location_type == location_type)
    stmt = stmt.offset(skip).limit(limit)
    return db.scalars(stmt).all()


def get_storage_location(db: Session, loc_id: uuid.UUID) -> Optional[StorageLocation]:
    """Return a single storage location by ID."""
    return db.get(StorageLocation, loc_id)


# ═══════════════════════════════════════════════════════════════════════
# Stock Levels
# ═══════════════════════════════════════════════════════════════════════


def get_all_stock_levels(
    db: Session, *, skip: int = 0, limit: int = 500
) -> Sequence[StockLevel]:
    """Return all stock levels with article and location relationships."""
    stmt = (
        select(StockLevel)
        .options(joinedload(StockLevel.article), joinedload(StockLevel.location))
        .offset(skip)
        .limit(limit)
    )
    return db.scalars(stmt).unique().all()


def get_stock_levels_for_article(
    db: Session, article_id: uuid.UUID
) -> Sequence[StockLevel]:
    """Return all stock levels for one article (across all locations)."""
    stmt = (
        select(StockLevel)
        .options(joinedload(StockLevel.location))
        .where(StockLevel.article_id == article_id)
    )
    return db.scalars(stmt).unique().all()


def upsert_stock_level(db: Session, payload: StockLevelCreate) -> StockLevel:
    """Create or update a stock level entry."""
    stmt = select(StockLevel).where(
        and_(
            StockLevel.article_id == payload.article_id,
            StockLevel.location_id == payload.location_id,
        )
    )
    existing = db.scalars(stmt).first()
    if existing:
        existing.quantity = payload.quantity
        existing.lot_number = payload.lot_number
        existing.expiry_date = payload.expiry_date
        existing.last_movement_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(existing)
        return existing

    sl = StockLevel(
        **payload.model_dump(),
        last_movement_at=datetime.now(timezone.utc),
    )
    db.add(sl)
    db.commit()
    db.refresh(sl)
    return sl


def get_low_stock_articles(db: Session) -> List[dict]:
    """Return articles whose total stock is at or below their reorder point."""
    stmt = (
        select(
            Article.id,
            Article.sku,
            Article.name,
            Article.reorder_point,
            func.coalesce(func.sum(StockLevel.quantity), 0).label("total_qty"),
        )
        .outerjoin(StockLevel, StockLevel.article_id == Article.id)
        .where(Article.is_active == True)  # noqa: E712
        .group_by(Article.id)
        .having(
            func.coalesce(func.sum(StockLevel.quantity), 0) <= Article.reorder_point
        )
    )
    rows = db.execute(stmt).all()
    results = []
    for row in rows:
        alert_type = "STOCKOUT" if row.total_qty == 0 else "LOW_STOCK"
        results.append(
            {
                "article_id": row.id,
                "sku": row.sku,
                "name": row.name,
                "total_quantity": row.total_qty,
                "reorder_point": row.reorder_point,
                "alert_type": alert_type,
            }
        )
    return results


# ═══════════════════════════════════════════════════════════════════════
# Stock Movements
# ═══════════════════════════════════════════════════════════════════════


def create_stock_movement(
    db: Session, payload: StockMovementCreate
) -> StockMovement:
    """Record a stock movement and adjust stock levels accordingly."""
    movement = StockMovement(**payload.model_dump())
    db.add(movement)

    now = datetime.now(timezone.utc)

    # Decrease source
    if payload.from_location_id:
        src = db.scalars(
            select(StockLevel).where(
                and_(
                    StockLevel.article_id == payload.article_id,
                    StockLevel.location_id == payload.from_location_id,
                )
            )
        ).first()
        if src:
            src.quantity = max(src.quantity - payload.quantity, 0)
            src.last_movement_at = now

    # Increase destination
    if payload.to_location_id:
        dst = db.scalars(
            select(StockLevel).where(
                and_(
                    StockLevel.article_id == payload.article_id,
                    StockLevel.location_id == payload.to_location_id,
                )
            )
        ).first()
        if dst:
            dst.quantity += payload.quantity
            dst.last_movement_at = now
        else:
            dst = StockLevel(
                article_id=payload.article_id,
                location_id=payload.to_location_id,
                quantity=payload.quantity,
                last_movement_at=now,
            )
            db.add(dst)

    db.commit()
    db.refresh(movement)
    return movement


def get_stock_movements(
    db: Session,
    *,
    article_id: Optional[uuid.UUID] = None,
    days: int = 30,
    skip: int = 0,
    limit: int = 500,
) -> Sequence[StockMovement]:
    """Return recent stock movements, optionally filtered by article."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = select(StockMovement).where(StockMovement.timestamp >= since)
    if article_id:
        stmt = stmt.where(StockMovement.article_id == article_id)
    stmt = stmt.order_by(StockMovement.timestamp.desc()).offset(skip).limit(limit)
    return db.scalars(stmt).all()


# ═══════════════════════════════════════════════════════════════════════
# Orders
# ═══════════════════════════════════════════════════════════════════════


def get_orders(
    db: Session,
    *,
    status: Optional[str] = None,
    order_type: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    skip: int = 0,
    limit: int = 100,
) -> Sequence[Order]:
    """Return paginated list of orders with optional filters."""
    stmt = select(Order)
    if status:
        stmt = stmt.where(Order.status == status)
    if order_type:
        stmt = stmt.where(Order.order_type == order_type)
    if date_from:
        stmt = stmt.where(Order.created_at >= date_from)
    if date_to:
        stmt = stmt.where(Order.created_at <= date_to)
    stmt = stmt.order_by(Order.created_at.desc()).offset(skip).limit(limit)
    return db.scalars(stmt).all()


def get_order(db: Session, order_id: uuid.UUID) -> Optional[Order]:
    """Return an order by ID with eager-loaded lines."""
    stmt = (
        select(Order)
        .options(joinedload(Order.lines))
        .where(Order.id == order_id)
    )
    return db.scalars(stmt).unique().first()


def create_order(db: Session, payload: OrderCreate) -> Order:
    """Create an order with its line items."""
    order = Order(
        order_number=payload.order_number,
        order_type=payload.order_type,
        customer_id=payload.customer_id,
        supplier_id=payload.supplier_id,
        promised_at=payload.promised_at,
        priority=payload.priority,
        total_lines=len(payload.lines),
    )
    db.add(order)
    db.flush()

    for line_data in payload.lines:
        line = OrderLine(
            order_id=order.id,
            article_id=line_data.article_id,
            quantity_ordered=line_data.quantity_ordered,
            storage_location_id=line_data.storage_location_id,
        )
        db.add(line)

    db.commit()
    db.refresh(order)
    return order


def update_order_status(
    db: Session, order_id: uuid.UUID, payload: OrderStatusUpdate
) -> Optional[Order]:
    """Update the status of an order."""
    order = db.get(Order, order_id)
    if order is None:
        return None
    order.status = payload.status
    if payload.status == "DISPATCHED":
        order.dispatched_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(order)
    return order


def get_at_risk_orders(db: Session) -> Sequence[Order]:
    """Return orders at risk of missing their promised date."""
    now = datetime.now(timezone.utc)
    # Orders that are not yet dispatched and whose promised_at is within 24 h
    risk_horizon = now + timedelta(hours=24)
    stmt = (
        select(Order)
        .where(
            and_(
                Order.promised_at.isnot(None),
                Order.promised_at <= risk_horizon,
                Order.status.notin_(["DISPATCHED", "CANCELLED"]),
            )
        )
        .order_by(Order.promised_at)
    )
    return db.scalars(stmt).all()


# ═══════════════════════════════════════════════════════════════════════
# Suppliers
# ═══════════════════════════════════════════════════════════════════════


def get_suppliers(
    db: Session, *, active_only: bool = True, skip: int = 0, limit: int = 50
) -> Sequence[Supplier]:
    """Return list of suppliers."""
    stmt = select(Supplier)
    if active_only:
        stmt = stmt.where(Supplier.active == True)  # noqa: E712
    stmt = stmt.order_by(Supplier.name).offset(skip).limit(limit)
    return db.scalars(stmt).all()


def get_supplier(db: Session, supplier_id: uuid.UUID) -> Optional[Supplier]:
    """Return a single supplier."""
    return db.get(Supplier, supplier_id)


def create_supplier(db: Session, payload: SupplierCreate) -> Supplier:
    """Insert a new supplier."""
    supplier = Supplier(**payload.model_dump())
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier


def update_supplier(
    db: Session, supplier_id: uuid.UUID, payload: SupplierUpdate
) -> Optional[Supplier]:
    """Update an existing supplier."""
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        return None
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(supplier, field, value)
    db.commit()
    db.refresh(supplier)
    return supplier


# ═══════════════════════════════════════════════════════════════════════
# KPI Snapshots
# ═══════════════════════════════════════════════════════════════════════


def create_kpi_snapshot(db: Session, **kpi_values: float) -> KPISnapshot:
    """Insert a new KPI snapshot."""
    snap = KPISnapshot(**kpi_values)
    db.add(snap)
    db.commit()
    db.refresh(snap)
    return snap


def get_latest_kpi(db: Session) -> Optional[KPISnapshot]:
    """Return the most recent KPI snapshot."""
    stmt = select(KPISnapshot).order_by(KPISnapshot.snapshot_at.desc()).limit(1)
    return db.scalars(stmt).first()


def get_kpi_history(
    db: Session, *, days: int = 30, limit: int = 1000
) -> Sequence[KPISnapshot]:
    """Return KPI snapshots over a time range."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = (
        select(KPISnapshot)
        .where(KPISnapshot.snapshot_at >= since)
        .order_by(KPISnapshot.snapshot_at)
        .limit(limit)
    )
    return db.scalars(stmt).all()


# ═══════════════════════════════════════════════════════════════════════
# Alerts
# ═══════════════════════════════════════════════════════════════════════


def create_alert(db: Session, **alert_fields: object) -> Alert:
    """Persist a new alert."""
    alert = Alert(**alert_fields)
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def get_active_alerts(
    db: Session, *, skip: int = 0, limit: int = 100
) -> Sequence[Alert]:
    """Return unacknowledged alerts, most recent first."""
    stmt = (
        select(Alert)
        .where(Alert.acknowledged == False)  # noqa: E712
        .order_by(Alert.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    return db.scalars(stmt).all()


def acknowledge_alert(db: Session, alert_id: uuid.UUID) -> Optional[Alert]:
    """Mark an alert as acknowledged."""
    alert = db.get(Alert, alert_id)
    if alert is None:
        return None
    alert.acknowledged = True
    db.commit()
    db.refresh(alert)
    return alert
