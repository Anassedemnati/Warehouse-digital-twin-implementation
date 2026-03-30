"""
WDT — Excel Report Generation Service.

Uses openpyxl to produce professionally formatted daily reports
containing KPIs, inventory, orders, alerts, predictions, and
supplier performance.
"""

from __future__ import annotations

import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database.models import (
    Article,
    KPISnapshot,
    Order,
    OrderStatus,
    StockLevel,
    StockMovement,
    StorageLocation,
    Supplier,
)

logger = logging.getLogger(__name__)

# ── Style constants ─────────────────────────────────────────────────────

_HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
_HEADER_FILL = PatternFill(start_color="2F5496", end_color="2F5496", fill_type="solid")
_WARN_FILL = PatternFill(start_color="FFC000", end_color="FFC000", fill_type="solid")
_CRITICAL_FILL = PatternFill(start_color="FF4444", end_color="FF4444", fill_type="solid")
_GREEN_FILL = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
_THIN_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)


def generate_daily_report(db: Session, report_date: str) -> str:
    """
    Generate a multi-sheet daily Excel report and return its file path.

    Sheets:
      1. KPI Summary
      2. Full Inventory Snapshot
      3. Orders Processed
      4. Stock Alerts
      5. Simulation Predictions (placeholder)
      6. Supplier Performance
    """
    wb = Workbook()

    # Sheet 1 — KPI Summary
    _build_kpi_sheet(wb, db, report_date)

    # Sheet 2 — Inventory
    _build_inventory_sheet(wb, db)

    # Sheet 3 — Orders
    _build_orders_sheet(wb, db, report_date)

    # Sheet 4 — Alerts
    _build_alerts_sheet(wb, db)

    # Sheet 5 — Predictions
    _build_predictions_sheet(wb)

    # Sheet 6 — Suppliers
    _build_supplier_sheet(wb, db)

    # Remove the default empty sheet created by Workbook()
    if "Sheet" in wb.sheetnames:
        del wb["Sheet"]

    # Save to temp file
    tmp_dir = tempfile.gettempdir()
    filepath = os.path.join(tmp_dir, f"WDT_Daily_Report_{report_date}.xlsx")
    wb.save(filepath)
    logger.info("Daily report saved to %s", filepath)
    return filepath


# ─── Sheet Builders ─────────────────────────────────────────────────────


def _build_kpi_sheet(wb: Workbook, db: Session, report_date: str) -> None:
    """Sheet 1: KPI Summary with styled KPI cards."""
    ws = wb.create_sheet("KPI Summary", 0)

    ws.merge_cells("A1:D1")
    ws["A1"] = f"WDT Daily KPI Summary — {report_date}"
    ws["A1"].font = Font(name="Calibri", bold=True, size=14, color="2F5496")

    # Fetch latest KPI
    kpi: Optional[KPISnapshot] = db.scalars(
        select(KPISnapshot).order_by(KPISnapshot.snapshot_at.desc()).limit(1)
    ).first()

    kpi_data = [
        ("Fulfillment Rate", f"{(kpi.fulfillment_rate * 100):.1f}%" if kpi else "N/A"),
        ("Picking Accuracy", f"{(kpi.picking_accuracy * 100):.1f}%" if kpi else "N/A"),
        ("Stock Turnover", f"{kpi.stock_turnover:.2f}" if kpi else "N/A"),
        ("Capacity Utilization", f"{(kpi.capacity_utilization * 100):.1f}%" if kpi else "N/A"),
        ("Avg Order Cycle (min)", f"{kpi.avg_order_cycle_minutes:.1f}" if kpi else "N/A"),
        ("Stockout Count", str(kpi.stockout_count) if kpi else "N/A"),
    ]

    for i, (label, value) in enumerate(kpi_data, start=3):
        ws.cell(row=i, column=1, value=label).font = Font(bold=True)
        ws.cell(row=i, column=2, value=value)

    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 18


def _build_inventory_sheet(wb: Workbook, db: Session) -> None:
    """Sheet 2: Full inventory snapshot."""
    ws = wb.create_sheet("Inventory")
    headers = ["SKU", "Article Name", "Category", "Location", "Quantity", "Lot #", "Expiry Date"]
    _write_header_row(ws, headers)

    stmt = (
        select(
            Article.sku,
            Article.name,
            Article.category,
            StorageLocation.zone,
            StorageLocation.aisle,
            StorageLocation.rack,
            StorageLocation.level,
            StorageLocation.position,
            StockLevel.quantity,
            StockLevel.lot_number,
            StockLevel.expiry_date,
        )
        .join(StockLevel, StockLevel.article_id == Article.id)
        .join(StorageLocation, StorageLocation.id == StockLevel.location_id)
        .order_by(Article.sku)
    )
    rows = db.execute(stmt).all()

    for r_idx, row in enumerate(rows, start=2):
        zone_val = row.zone.value if hasattr(row.zone, "value") else str(row.zone)
        location_label = f"{zone_val}-{row.aisle}-{row.rack}-{row.level}-{row.position}"
        cat_val = row.category.value if hasattr(row.category, "value") else str(row.category)
        values = [row.sku, row.name, cat_val, location_label, row.quantity, row.lot_number or "", str(row.expiry_date or "")]
        for c_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = _THIN_BORDER

    _auto_fit_columns(ws)
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"


def _build_orders_sheet(wb: Workbook, db: Session, report_date: str) -> None:
    """Sheet 3: Orders processed on the report date."""
    ws = wb.create_sheet("Orders")
    headers = ["Order #", "Type", "Status", "Priority", "Lines", "Created", "Promised", "Dispatched"]
    _write_header_row(ws, headers)

    # Parse date
    try:
        dt = datetime.strptime(report_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        dt = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0)

    next_day = dt + timedelta(days=1)
    stmt = (
        select(Order)
        .where(Order.created_at >= dt, Order.created_at < next_day)
        .order_by(Order.created_at)
    )
    orders = db.scalars(stmt).all()

    for r_idx, o in enumerate(orders, start=2):
        otype = o.order_type.value if hasattr(o.order_type, "value") else str(o.order_type)
        ostatus = o.status.value if hasattr(o.status, "value") else str(o.status)
        values = [
            o.order_number,
            otype,
            ostatus,
            o.priority,
            o.total_lines,
            str(o.created_at),
            str(o.promised_at or ""),
            str(o.dispatched_at or ""),
        ]
        for c_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = _THIN_BORDER

    _auto_fit_columns(ws)
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"


def _build_alerts_sheet(wb: Workbook, db: Session) -> None:
    """Sheet 4: Stockout and low-stock alerts."""
    ws = wb.create_sheet("Alerts")
    headers = ["SKU", "Article", "Total Qty", "Reorder Point", "Alert Type"]
    _write_header_row(ws, headers)

    from database.crud import get_low_stock_articles

    alerts = get_low_stock_articles(db)
    for r_idx, a in enumerate(alerts, start=2):
        values = [a["sku"], a["name"], a["total_quantity"], a["reorder_point"], a["alert_type"]]
        for c_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = _THIN_BORDER
            if a["alert_type"] == "STOCKOUT":
                cell.fill = _CRITICAL_FILL
            elif a["alert_type"] == "LOW_STOCK":
                cell.fill = _WARN_FILL

    _auto_fit_columns(ws)
    ws.freeze_panes = "A2"


def _build_predictions_sheet(wb: Workbook) -> None:
    """Sheet 5: Simulation predictions placeholder."""
    ws = wb.create_sheet("Predictions")
    ws["A1"] = "Simulation Predictions — Next 7 Days"
    ws["A1"].font = Font(bold=True, size=12)
    ws["A3"] = "Run the simulation engine to populate this sheet."
    ws.column_dimensions["A"].width = 50


def _build_supplier_sheet(wb: Workbook, db: Session) -> None:
    """Sheet 6: Supplier performance."""
    ws = wb.create_sheet("Supplier Performance")
    headers = ["Supplier", "Email", "Avg Lead Time (d)", "On-Time Rate", "Active"]
    _write_header_row(ws, headers)

    suppliers = db.scalars(select(Supplier).order_by(Supplier.name)).all()
    for r_idx, s in enumerate(suppliers, start=2):
        values = [
            s.name,
            s.contact_email or "",
            s.avg_lead_time_days,
            f"{s.on_time_delivery_rate:.0%}",
            "Yes" if s.active else "No",
        ]
        for c_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.border = _THIN_BORDER

    _auto_fit_columns(ws)
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"


# ─── Utilities ──────────────────────────────────────────────────────────


def _write_header_row(ws, headers: List[str]) -> None:
    """Write a styled header row to a worksheet."""
    for c_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=c_idx, value=header)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center")
        cell.border = _THIN_BORDER


def _auto_fit_columns(ws, min_width: int = 10) -> None:
    """Auto-fit column widths based on cell content length."""
    for col_cells in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col_cells[0].column)
        for cell in col_cells:
            try:
                if cell.value:
                    max_len = max(max_len, len(str(cell.value)))
            except Exception:
                pass
        ws.column_dimensions[col_letter].width = max(max_len + 2, min_width)
