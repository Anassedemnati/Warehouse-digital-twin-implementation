"""
WDT — Pydantic v2 Schemas.

Request / response schemas for every ORM model.
Naming convention: <Model>Create, <Model>Update, <Model>Response.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field


# ═══════════════════════════════════════════════════════════════════════
# Article
# ═══════════════════════════════════════════════════════════════════════


class ArticleCreate(BaseModel):
    """Schema for creating a new article."""

    sku: str = Field(..., max_length=50, examples=["ELEC-001"])
    name: str = Field(..., max_length=200)
    description: Optional[str] = None
    category: str = Field(default="C", pattern="^[ABC]$")
    unit_of_measure: str = Field(default="EA", max_length=20)
    weight_kg: float = Field(default=0.0, ge=0)
    volume_m3: float = Field(default=0.0, ge=0)
    reorder_point: int = Field(default=0, ge=0)
    reorder_quantity: int = Field(default=0, ge=0)
    lead_time_days: int = Field(default=7, ge=0)
    unit_cost: float = Field(default=0.0, ge=0)


class ArticleUpdate(BaseModel):
    """Schema for updating an existing article (partial update)."""

    name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    category: Optional[str] = Field(None, pattern="^[ABC]$")
    unit_of_measure: Optional[str] = Field(None, max_length=20)
    weight_kg: Optional[float] = Field(None, ge=0)
    volume_m3: Optional[float] = Field(None, ge=0)
    reorder_point: Optional[int] = Field(None, ge=0)
    reorder_quantity: Optional[int] = Field(None, ge=0)
    lead_time_days: Optional[int] = Field(None, ge=0)
    unit_cost: Optional[float] = Field(None, ge=0)
    is_active: Optional[bool] = None


class ArticleResponse(BaseModel):
    """Schema returned when reading an article."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sku: str
    name: str
    description: Optional[str] = None
    category: str
    unit_of_measure: str
    weight_kg: float
    volume_m3: float
    reorder_point: int
    reorder_quantity: int
    lead_time_days: int
    unit_cost: float
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ArticleDetailResponse(ArticleResponse):
    """Article with embedded stock levels."""

    stock_levels: List["StockLevelResponse"] = []


# ═══════════════════════════════════════════════════════════════════════
# StorageLocation
# ═══════════════════════════════════════════════════════════════════════


class StorageLocationCreate(BaseModel):
    """Schema for creating a storage location."""

    zone: str = Field(..., pattern="^[ABCD]$")
    aisle: str = Field(..., max_length=10)
    rack: str = Field(..., max_length=10)
    level: str = Field(..., max_length=10)
    position: str = Field(..., max_length=10)
    max_capacity_units: int = Field(default=100, ge=1)
    location_type: str = Field(default="PICK")
    distance_from_dock_meters: float = Field(default=0.0, ge=0)


class StorageLocationResponse(BaseModel):
    """Schema returned when reading a storage location."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    zone: str
    aisle: str
    rack: str
    level: str
    position: str
    max_capacity_units: int
    location_type: str
    distance_from_dock_meters: float
    is_active: bool
    current_units: int = 0


# ═══════════════════════════════════════════════════════════════════════
# StockLevel
# ═══════════════════════════════════════════════════════════════════════


class StockLevelCreate(BaseModel):
    """Schema for creating / setting a stock level entry."""

    article_id: uuid.UUID
    location_id: uuid.UUID
    quantity: int = Field(..., ge=0)
    lot_number: Optional[str] = None
    expiry_date: Optional[date] = None


class StockLevelResponse(BaseModel):
    """Schema returned when reading stock levels."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    article_id: uuid.UUID
    location_id: uuid.UUID
    quantity: int
    lot_number: Optional[str] = None
    expiry_date: Optional[date] = None
    last_movement_at: Optional[datetime] = None


class StockLevelDetailResponse(StockLevelResponse):
    """Stock level with embedded article and location info."""

    article: Optional[ArticleResponse] = None
    location: Optional[StorageLocationResponse] = None


# ═══════════════════════════════════════════════════════════════════════
# Order
# ═══════════════════════════════════════════════════════════════════════


class OrderCreate(BaseModel):
    """Schema for creating a new order."""

    order_number: str = Field(..., max_length=50)
    order_type: str = Field(..., pattern="^(INBOUND|OUTBOUND)$")
    customer_id: Optional[str] = None
    supplier_id: Optional[uuid.UUID] = None
    promised_at: Optional[datetime] = None
    priority: int = Field(default=3, ge=1, le=5)
    lines: List["OrderLineCreate"] = []


class OrderUpdate(BaseModel):
    """Schema for updating an order."""

    status: Optional[str] = None
    priority: Optional[int] = Field(None, ge=1, le=5)
    promised_at: Optional[datetime] = None


class OrderStatusUpdate(BaseModel):
    """Schema specifically for status transitions."""

    status: str = Field(
        ..., pattern="^(PENDING|PICKING|PACKED|DISPATCHED|CANCELLED)$"
    )


class OrderResponse(BaseModel):
    """Schema returned when reading an order."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_number: str
    order_type: str
    status: str
    customer_id: Optional[str] = None
    supplier_id: Optional[uuid.UUID] = None
    created_at: datetime
    promised_at: Optional[datetime] = None
    dispatched_at: Optional[datetime] = None
    total_lines: int
    priority: int


class OrderDetailResponse(OrderResponse):
    """Order with its line items."""

    lines: List["OrderLineResponse"] = []


# ═══════════════════════════════════════════════════════════════════════
# OrderLine
# ═══════════════════════════════════════════════════════════════════════


class OrderLineCreate(BaseModel):
    """Schema for creating an order line."""

    article_id: uuid.UUID
    quantity_ordered: int = Field(..., ge=1)
    storage_location_id: Optional[uuid.UUID] = None


class OrderLineResponse(BaseModel):
    """Schema returned when reading an order line."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    article_id: uuid.UUID
    quantity_ordered: int
    quantity_picked: int
    storage_location_id: Optional[uuid.UUID] = None
    status: str


# ═══════════════════════════════════════════════════════════════════════
# StockMovement
# ═══════════════════════════════════════════════════════════════════════


class StockMovementCreate(BaseModel):
    """Schema for recording a stock movement."""

    article_id: uuid.UUID
    from_location_id: Optional[uuid.UUID] = None
    to_location_id: Optional[uuid.UUID] = None
    quantity: int = Field(..., ge=1)
    movement_type: str = Field(
        ..., pattern="^(RECEIPT|PICK|PUTAWAY|TRANSFER|ADJUSTMENT)$"
    )
    order_id: Optional[uuid.UUID] = None
    operator_id: Optional[str] = None
    reason: Optional[str] = None


class StockMovementResponse(BaseModel):
    """Schema returned when reading a stock movement."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    article_id: uuid.UUID
    from_location_id: Optional[uuid.UUID] = None
    to_location_id: Optional[uuid.UUID] = None
    quantity: int
    movement_type: str
    order_id: Optional[uuid.UUID] = None
    timestamp: datetime
    operator_id: Optional[str] = None
    reason: Optional[str] = None


# ═══════════════════════════════════════════════════════════════════════
# Supplier
# ═══════════════════════════════════════════════════════════════════════


class SupplierCreate(BaseModel):
    """Schema for creating a supplier."""

    name: str = Field(..., max_length=200)
    contact_email: Optional[str] = Field(None, max_length=200)
    avg_lead_time_days: int = Field(default=7, ge=1)
    on_time_delivery_rate: float = Field(default=0.95, ge=0.0, le=1.0)
    active: bool = True


class SupplierUpdate(BaseModel):
    """Schema for updating a supplier."""

    name: Optional[str] = Field(None, max_length=200)
    contact_email: Optional[str] = Field(None, max_length=200)
    avg_lead_time_days: Optional[int] = Field(None, ge=1)
    on_time_delivery_rate: Optional[float] = Field(None, ge=0.0, le=1.0)
    active: Optional[bool] = None


class SupplierResponse(BaseModel):
    """Schema returned when reading a supplier."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    contact_email: Optional[str] = None
    avg_lead_time_days: int
    on_time_delivery_rate: float
    active: bool


# ═══════════════════════════════════════════════════════════════════════
# KPISnapshot
# ═══════════════════════════════════════════════════════════════════════


class KPISnapshotResponse(BaseModel):
    """Schema returned when reading a KPI snapshot."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    snapshot_at: datetime
    fulfillment_rate: float
    picking_accuracy: float
    stock_turnover: float
    capacity_utilization: float
    avg_order_cycle_minutes: float
    stockout_count: int


class KPIDashboardResponse(BaseModel):
    """Aggregated dashboard payload: KPIs + alerts + simulation status."""

    current_kpi: Optional[KPISnapshotResponse] = None
    alerts: List["AlertResponse"] = []
    simulation_running: bool = False


# ═══════════════════════════════════════════════════════════════════════
# Alert
# ═══════════════════════════════════════════════════════════════════════


class AlertResponse(BaseModel):
    """Schema returned when reading an alert."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    alert_type: str
    severity: str
    message: str
    article_id: Optional[uuid.UUID] = None
    order_id: Optional[uuid.UUID] = None
    location_id: Optional[uuid.UUID] = None
    supplier_id: Optional[uuid.UUID] = None
    acknowledged: bool
    created_at: datetime


# ═══════════════════════════════════════════════════════════════════════
# Simulation Scenario
# ═══════════════════════════════════════════════════════════════════════


class ScenarioRequest(BaseModel):
    """Body for running a what-if simulation scenario."""

    type: str = Field(..., examples=["supplier_delay", "demand_spike"])
    supplier_id: Optional[uuid.UUID] = None
    delay_days: Optional[int] = Field(None, ge=0)
    demand_spike_pct: Optional[float] = Field(None, ge=0)


class ScenarioResult(BaseModel):
    """Result returned from a simulation scenario run."""

    scenario_type: str
    articles_at_risk: list[str] = []
    recommended_orders: list[dict[str, Any]] = []
    disruption_impact: Optional[list[dict[str, Any]] | dict[str, Any]] = None
    message: str = ""


class SimulationStateResponse(BaseModel):
    """Current state of the simulation engine."""

    running: bool
    tick_count: int = 0
    last_tick_at: Optional[datetime] = None
    predictions: List[dict[str, Any]] = []
    alerts: List[dict[str, Any]] = []


# ═══════════════════════════════════════════════════════════════════════
# Stock Alert Summary
# ═══════════════════════════════════════════════════════════════════════


class StockAlertItem(BaseModel):
    """An article with a stock alert (low or stockout)."""

    article_id: uuid.UUID
    sku: str
    name: str
    total_quantity: int
    reorder_point: int
    alert_type: str  # LOW_STOCK or STOCKOUT
    days_of_stock_remaining: Optional[float] = None


# ═══════════════════════════════════════════════════════════════════════
# Picking Route
# ═══════════════════════════════════════════════════════════════════════


class PickingStep(BaseModel):
    """A single step in a picking route."""

    sequence: int
    order_line_id: uuid.UUID
    article_sku: str
    location_label: str
    quantity: int
    distance_from_previous_meters: float


class PickingRouteResponse(BaseModel):
    """Optimized picking route for an order."""

    order_id: uuid.UUID
    total_distance_meters: float
    estimated_time_minutes: float
    steps: List[PickingStep] = []


# ─── Rebuild forward refs ──────────────────────────────────────────────

ArticleDetailResponse.model_rebuild()
StockLevelDetailResponse.model_rebuild()
OrderDetailResponse.model_rebuild()
KPIDashboardResponse.model_rebuild()
