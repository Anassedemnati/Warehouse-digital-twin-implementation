"""
WDT — Database ORM Models.

All SQLAlchemy models for the Warehouse Digital Twin.
Uses UUID primary keys, proper relationships, and automatic timestamps.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime, date
from typing import Optional, List

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


# ─── Base ───────────────────────────────────────────────────────────────


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""

    pass


# ─── Enums ──────────────────────────────────────────────────────────────


class ABCCategory(str, enum.Enum):
    """ABC analysis category for articles."""

    A = "A"
    B = "B"
    C = "C"


class LocationType(str, enum.Enum):
    """Type of warehouse storage location."""

    BULK = "BULK"
    PICK = "PICK"
    RESERVE = "RESERVE"


class ZoneCode(str, enum.Enum):
    """Warehouse zone identifiers."""

    A = "A"
    B = "B"
    C = "C"
    D = "D"


class OrderType(str, enum.Enum):
    """Whether an order is inbound (from supplier) or outbound (to customer)."""

    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"


class OrderStatus(str, enum.Enum):
    """Lifecycle status of an order."""

    PENDING = "PENDING"
    PICKING = "PICKING"
    PACKED = "PACKED"
    DISPATCHED = "DISPATCHED"
    CANCELLED = "CANCELLED"


class OrderLineStatus(str, enum.Enum):
    """Status of an individual order line."""

    PENDING = "PENDING"
    ALLOCATED = "ALLOCATED"
    PICKED = "PICKED"
    PACKED = "PACKED"
    SHORT = "SHORT"


class MovementType(str, enum.Enum):
    """Type of stock movement."""

    RECEIPT = "RECEIPT"
    PICK = "PICK"
    PUTAWAY = "PUTAWAY"
    TRANSFER = "TRANSFER"
    ADJUSTMENT = "ADJUSTMENT"


class AlertSeverity(str, enum.Enum):
    """Alert severity levels."""

    INFO = "INFO"
    WARN = "WARN"
    CRITICAL = "CRITICAL"


class AlertType(str, enum.Enum):
    """Types of alerts the system can raise."""

    STOCKOUT = "STOCKOUT"
    LOW_STOCK = "LOW_STOCK"
    ORDER_AT_RISK = "ORDER_AT_RISK"
    CAPACITY_CRITICAL = "CAPACITY_CRITICAL"
    SUPPLIER_DELAY = "SUPPLIER_DELAY"
    DEAD_STOCK = "DEAD_STOCK"


# ─── Helper ─────────────────────────────────────────────────────────────


def _uuid_pk() -> Mapped[uuid.UUID]:
    """Return a mapped UUID primary-key column."""
    return mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )


def _now_ts() -> Mapped[datetime]:
    """Return a mapped DateTime column defaulting to now (server-side)."""
    return mapped_column(DateTime(timezone=True), server_default=func.now())


# ─── Models ─────────────────────────────────────────────────────────────


class Article(Base):
    """Warehouse article / SKU master data."""

    __tablename__ = "articles"

    id: Mapped[uuid.UUID] = _uuid_pk()
    sku: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    category: Mapped[ABCCategory] = mapped_column(
        Enum(ABCCategory, name="abc_category"), default=ABCCategory.C
    )
    unit_of_measure: Mapped[str] = mapped_column(String(20), default="EA")
    weight_kg: Mapped[float] = mapped_column(Float, default=0.0)
    volume_m3: Mapped[float] = mapped_column(Float, default=0.0)
    reorder_point: Mapped[int] = mapped_column(Integer, default=0)
    reorder_quantity: Mapped[int] = mapped_column(Integer, default=0)
    lead_time_days: Mapped[int] = mapped_column(Integer, default=7)
    unit_cost: Mapped[float] = mapped_column(Float, default=0.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = _now_ts()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    stock_levels: Mapped[List["StockLevel"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )
    order_lines: Mapped[List["OrderLine"]] = relationship(back_populates="article")
    stock_movements: Mapped[List["StockMovement"]] = relationship(back_populates="article")
    supplier_articles: Mapped[List["SupplierArticle"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Article sku={self.sku!r} name={self.name!r}>"


class StorageLocation(Base):
    """Physical storage location in the warehouse."""

    __tablename__ = "storage_locations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    zone: Mapped[ZoneCode] = mapped_column(Enum(ZoneCode, name="zone_code"), nullable=False)
    aisle: Mapped[str] = mapped_column(String(10), nullable=False)
    rack: Mapped[str] = mapped_column(String(10), nullable=False)
    level: Mapped[str] = mapped_column(String(10), nullable=False)
    position: Mapped[str] = mapped_column(String(10), nullable=False)
    max_capacity_units: Mapped[int] = mapped_column(Integer, default=100)
    location_type: Mapped[LocationType] = mapped_column(
        Enum(LocationType, name="location_type"), default=LocationType.PICK
    )
    distance_from_dock_meters: Mapped[float] = mapped_column(Float, default=0.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Relationships
    stock_levels: Mapped[List["StockLevel"]] = relationship(
        back_populates="location", cascade="all, delete-orphan"
    )

    @property
    def label(self) -> str:
        """Human-readable location label: e.g. A-01-R1-L2-P3."""
        return f"{self.zone.value}-{self.aisle}-{self.rack}-{self.level}-{self.position}"

    @property
    def current_units(self) -> int:
        """Computed total units currently stored at this location."""
        return sum(sl.quantity for sl in self.stock_levels)

    def __repr__(self) -> str:
        return f"<StorageLocation {self.label}>"


class StockLevel(Base):
    """Current stock quantity of an article at a specific location."""

    __tablename__ = "stock_levels"

    id: Mapped[uuid.UUID] = _uuid_pk()
    article_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("articles.id"), nullable=False, index=True
    )
    location_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("storage_locations.id"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    lot_number: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    last_movement_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    article: Mapped["Article"] = relationship(back_populates="stock_levels")
    location: Mapped["StorageLocation"] = relationship(back_populates="stock_levels")

    def __repr__(self) -> str:
        return f"<StockLevel article={self.article_id} qty={self.quantity}>"


class Order(Base):
    """Inbound or outbound warehouse order."""

    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = _uuid_pk()
    order_number: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, index=True
    )
    order_type: Mapped[OrderType] = mapped_column(
        Enum(OrderType, name="order_type"), nullable=False
    )
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus, name="order_status"), default=OrderStatus.PENDING
    )
    customer_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    supplier_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id"), nullable=True
    )
    created_at: Mapped[datetime] = _now_ts()
    promised_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    dispatched_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    total_lines: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[int] = mapped_column(Integer, default=3)  # 1 (highest) – 5 (lowest)

    # Relationships
    lines: Mapped[List["OrderLine"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    supplier: Mapped[Optional["Supplier"]] = relationship(back_populates="orders")

    def __repr__(self) -> str:
        return f"<Order {self.order_number} type={self.order_type.value}>"


class OrderLine(Base):
    """Individual line item within an order."""

    __tablename__ = "order_lines"

    id: Mapped[uuid.UUID] = _uuid_pk()
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True
    )
    article_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("articles.id"), nullable=False, index=True
    )
    quantity_ordered: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_picked: Mapped[int] = mapped_column(Integer, default=0)
    storage_location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("storage_locations.id"), nullable=True
    )
    status: Mapped[OrderLineStatus] = mapped_column(
        Enum(OrderLineStatus, name="order_line_status"), default=OrderLineStatus.PENDING
    )

    # Relationships
    order: Mapped["Order"] = relationship(back_populates="lines")
    article: Mapped["Article"] = relationship(back_populates="order_lines")
    storage_location: Mapped[Optional["StorageLocation"]] = relationship()

    def __repr__(self) -> str:
        return f"<OrderLine order={self.order_id} article={self.article_id} qty={self.quantity_ordered}>"


class StockMovement(Base):
    """Auditable record of every stock movement in the warehouse."""

    __tablename__ = "stock_movements"

    id: Mapped[uuid.UUID] = _uuid_pk()
    article_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("articles.id"), nullable=False, index=True
    )
    from_location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("storage_locations.id"), nullable=True
    )
    to_location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("storage_locations.id"), nullable=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    movement_type: Mapped[MovementType] = mapped_column(
        Enum(MovementType, name="movement_type"), nullable=False
    )
    order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True
    )
    timestamp: Mapped[datetime] = _now_ts()
    operator_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    article: Mapped["Article"] = relationship(back_populates="stock_movements")
    from_location: Mapped[Optional["StorageLocation"]] = relationship(
        foreign_keys=[from_location_id]
    )
    to_location: Mapped[Optional["StorageLocation"]] = relationship(
        foreign_keys=[to_location_id]
    )
    order: Mapped[Optional["Order"]] = relationship()

    def __repr__(self) -> str:
        return f"<StockMovement {self.movement_type.value} qty={self.quantity}>"


class Supplier(Base):
    """Supplier master data."""

    __tablename__ = "suppliers"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    contact_email: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    avg_lead_time_days: Mapped[int] = mapped_column(Integer, default=7)
    on_time_delivery_rate: Mapped[float] = mapped_column(Float, default=0.95)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Relationships
    orders: Mapped[List["Order"]] = relationship(back_populates="supplier")
    supplier_articles: Mapped[List["SupplierArticle"]] = relationship(
        back_populates="supplier", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Supplier {self.name!r}>"


class SupplierArticle(Base):
    """Junction table linking suppliers to the articles they provide."""

    __tablename__ = "supplier_articles"

    id: Mapped[uuid.UUID] = _uuid_pk()
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id"), nullable=False
    )
    article_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("articles.id"), nullable=False
    )
    supplier_sku: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    supplier_lead_time_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    unit_cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Relationships
    supplier: Mapped["Supplier"] = relationship(back_populates="supplier_articles")
    article: Mapped["Article"] = relationship(back_populates="supplier_articles")


class KPISnapshot(Base):
    """Point-in-time snapshot of warehouse KPIs."""

    __tablename__ = "kpi_snapshots"

    id: Mapped[uuid.UUID] = _uuid_pk()
    snapshot_at: Mapped[datetime] = _now_ts()
    fulfillment_rate: Mapped[float] = mapped_column(Float, default=0.0)
    picking_accuracy: Mapped[float] = mapped_column(Float, default=0.0)
    stock_turnover: Mapped[float] = mapped_column(Float, default=0.0)
    capacity_utilization: Mapped[float] = mapped_column(Float, default=0.0)
    avg_order_cycle_minutes: Mapped[float] = mapped_column(Float, default=0.0)
    stockout_count: Mapped[int] = mapped_column(Integer, default=0)

    def __repr__(self) -> str:
        return f"<KPISnapshot at={self.snapshot_at} fulfillment={self.fulfillment_rate:.1%}>"


class Alert(Base):
    """Persisted alert raised by the alert engine."""

    __tablename__ = "alerts"

    id: Mapped[uuid.UUID] = _uuid_pk()
    alert_type: Mapped[AlertType] = mapped_column(
        Enum(AlertType, name="alert_type"), nullable=False
    )
    severity: Mapped[AlertSeverity] = mapped_column(
        Enum(AlertSeverity, name="alert_severity"), nullable=False
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    article_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("articles.id"), nullable=True
    )
    order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id"), nullable=True
    )
    location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("storage_locations.id"), nullable=True
    )
    supplier_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id"), nullable=True
    )
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _now_ts()

    def __repr__(self) -> str:
        return f"<Alert {self.alert_type.value} severity={self.severity.value}>"
