"""Initial migration — create all WDT tables.

Revision ID: 001_initial
Revises: None
Create Date: 2026-03-30
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID


# revision identifiers, used by Alembic.
revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── Enums ───────────────────────────────────────────────────────
    abc_category = sa.Enum("A", "B", "C", name="abc_category")
    zone_code = sa.Enum("A", "B", "C", "D", name="zone_code")
    location_type = sa.Enum("BULK", "PICK", "RESERVE", name="location_type")
    order_type = sa.Enum("INBOUND", "OUTBOUND", name="order_type")
    order_status = sa.Enum(
        "PENDING", "PICKING", "PACKED", "DISPATCHED", "CANCELLED",
        name="order_status",
    )
    order_line_status = sa.Enum(
        "PENDING", "ALLOCATED", "PICKED", "PACKED", "SHORT",
        name="order_line_status",
    )
    movement_type = sa.Enum(
        "RECEIPT", "PICK", "PUTAWAY", "TRANSFER", "ADJUSTMENT",
        name="movement_type",
    )
    alert_type = sa.Enum(
        "STOCKOUT", "LOW_STOCK", "ORDER_AT_RISK",
        "CAPACITY_CRITICAL", "SUPPLIER_DELAY", "DEAD_STOCK",
        name="alert_type",
    )
    alert_severity = sa.Enum("INFO", "WARN", "CRITICAL", name="alert_severity")

    # ── suppliers ───────────────────────────────────────────────────
    op.create_table(
        "suppliers",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("contact_email", sa.String(200), nullable=True),
        sa.Column("avg_lead_time_days", sa.Integer(), default=7),
        sa.Column("on_time_delivery_rate", sa.Float(), default=0.95),
        sa.Column("active", sa.Boolean(), default=True),
    )

    # ── articles ────────────────────────────────────────────────────
    op.create_table(
        "articles",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("sku", sa.String(50), unique=True, nullable=False, index=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category", abc_category, default="C"),
        sa.Column("unit_of_measure", sa.String(20), default="EA"),
        sa.Column("weight_kg", sa.Float(), default=0.0),
        sa.Column("volume_m3", sa.Float(), default=0.0),
        sa.Column("reorder_point", sa.Integer(), default=0),
        sa.Column("reorder_quantity", sa.Integer(), default=0),
        sa.Column("lead_time_days", sa.Integer(), default=7),
        sa.Column("unit_cost", sa.Float(), default=0.0),
        sa.Column("is_active", sa.Boolean(), default=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # ── storage_locations ───────────────────────────────────────────
    op.create_table(
        "storage_locations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("zone", zone_code, nullable=False),
        sa.Column("aisle", sa.String(10), nullable=False),
        sa.Column("rack", sa.String(10), nullable=False),
        sa.Column("level", sa.String(10), nullable=False),
        sa.Column("position", sa.String(10), nullable=False),
        sa.Column("max_capacity_units", sa.Integer(), default=100),
        sa.Column("location_type", location_type, default="PICK"),
        sa.Column("distance_from_dock_meters", sa.Float(), default=0.0),
        sa.Column("is_active", sa.Boolean(), default=True),
    )

    # ── stock_levels ────────────────────────────────────────────────
    op.create_table(
        "stock_levels",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("article_id", UUID(as_uuid=True), sa.ForeignKey("articles.id"), nullable=False, index=True),
        sa.Column("location_id", UUID(as_uuid=True), sa.ForeignKey("storage_locations.id"), nullable=False, index=True),
        sa.Column("quantity", sa.Integer(), default=0),
        sa.Column("lot_number", sa.String(50), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("last_movement_at", sa.DateTime(timezone=True), nullable=True),
    )

    # ── orders ──────────────────────────────────────────────────────
    op.create_table(
        "orders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("order_number", sa.String(50), unique=True, nullable=False, index=True),
        sa.Column("order_type", order_type, nullable=False),
        sa.Column("status", order_status, default="PENDING"),
        sa.Column("customer_id", sa.String(100), nullable=True),
        sa.Column("supplier_id", UUID(as_uuid=True), sa.ForeignKey("suppliers.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("promised_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_lines", sa.Integer(), default=0),
        sa.Column("priority", sa.Integer(), default=3),
    )

    # ── order_lines ─────────────────────────────────────────────────
    op.create_table(
        "order_lines",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=False, index=True),
        sa.Column("article_id", UUID(as_uuid=True), sa.ForeignKey("articles.id"), nullable=False, index=True),
        sa.Column("quantity_ordered", sa.Integer(), nullable=False),
        sa.Column("quantity_picked", sa.Integer(), default=0),
        sa.Column("storage_location_id", UUID(as_uuid=True), sa.ForeignKey("storage_locations.id"), nullable=True),
        sa.Column("status", order_line_status, default="PENDING"),
    )

    # ── stock_movements ─────────────────────────────────────────────
    op.create_table(
        "stock_movements",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("article_id", UUID(as_uuid=True), sa.ForeignKey("articles.id"), nullable=False, index=True),
        sa.Column("from_location_id", UUID(as_uuid=True), sa.ForeignKey("storage_locations.id"), nullable=True),
        sa.Column("to_location_id", UUID(as_uuid=True), sa.ForeignKey("storage_locations.id"), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("movement_type", movement_type, nullable=False),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("operator_id", sa.String(100), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
    )

    # ── supplier_articles ───────────────────────────────────────────
    op.create_table(
        "supplier_articles",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("supplier_id", UUID(as_uuid=True), sa.ForeignKey("suppliers.id"), nullable=False),
        sa.Column("article_id", UUID(as_uuid=True), sa.ForeignKey("articles.id"), nullable=False),
        sa.Column("supplier_sku", sa.String(50), nullable=True),
        sa.Column("supplier_lead_time_days", sa.Integer(), nullable=True),
        sa.Column("unit_cost", sa.Float(), nullable=True),
    )

    # ── kpi_snapshots ───────────────────────────────────────────────
    op.create_table(
        "kpi_snapshots",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("snapshot_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("fulfillment_rate", sa.Float(), default=0.0),
        sa.Column("picking_accuracy", sa.Float(), default=0.0),
        sa.Column("stock_turnover", sa.Float(), default=0.0),
        sa.Column("capacity_utilization", sa.Float(), default=0.0),
        sa.Column("avg_order_cycle_minutes", sa.Float(), default=0.0),
        sa.Column("stockout_count", sa.Integer(), default=0),
    )

    # ── alerts ──────────────────────────────────────────────────────
    op.create_table(
        "alerts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("alert_type", alert_type, nullable=False),
        sa.Column("severity", alert_severity, nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("article_id", UUID(as_uuid=True), sa.ForeignKey("articles.id"), nullable=True),
        sa.Column("order_id", UUID(as_uuid=True), sa.ForeignKey("orders.id"), nullable=True),
        sa.Column("location_id", UUID(as_uuid=True), sa.ForeignKey("storage_locations.id"), nullable=True),
        sa.Column("supplier_id", UUID(as_uuid=True), sa.ForeignKey("suppliers.id"), nullable=True),
        sa.Column("acknowledged", sa.Boolean(), default=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("alerts")
    op.drop_table("kpi_snapshots")
    op.drop_table("supplier_articles")
    op.drop_table("stock_movements")
    op.drop_table("order_lines")
    op.drop_table("orders")
    op.drop_table("stock_levels")
    op.drop_table("storage_locations")
    op.drop_table("articles")
    op.drop_table("suppliers")

    # Drop enums
    for name in [
        "alert_severity", "alert_type", "movement_type",
        "order_line_status", "order_status", "order_type",
        "location_type", "zone_code", "abc_category",
    ]:
        sa.Enum(name=name).drop(op.get_bind(), checkfirst=True)
