"""
WDT — Demand Forecasting Service.

Uses scikit-learn linear regression as the default forecasting engine.
If Prophet is available and there is sufficient data, it can be used
as an alternative.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database.models import MovementType, StockMovement

logger = logging.getLogger(__name__)

_FORECAST_HORIZON_DAYS = 30
_MIN_DATA_POINTS = 7


def generate_demand_forecast(
    db: Session,
    article_id: uuid.UUID,
    horizon_days: int = _FORECAST_HORIZON_DAYS,
) -> Dict[str, Any]:
    """
    Generate a demand forecast for a single article.

    Uses daily PICK movement totals from the last 90 days as the
    training data and produces a linear-regression-based forecast
    for the next *horizon_days*.

    Returns:
        A dict with ``article_id``, ``forecast`` (list of {date, qty}),
        and ``method`` used.
    """
    # 1 — Gather daily demand (PICK qty) for last 90 days
    since = datetime.now(timezone.utc) - timedelta(days=90)
    stmt = (
        select(
            func.date_trunc("day", StockMovement.timestamp).label("day"),
            func.sum(StockMovement.quantity).label("qty"),
        )
        .where(
            StockMovement.article_id == article_id,
            StockMovement.movement_type == MovementType.PICK,
            StockMovement.timestamp >= since,
        )
        .group_by(func.date_trunc("day", StockMovement.timestamp))
        .order_by(func.date_trunc("day", StockMovement.timestamp))
    )
    rows = db.execute(stmt).all()

    if len(rows) < _MIN_DATA_POINTS:
        return _fallback_forecast(article_id, horizon_days, rows)

    # 2 — Build numpy arrays
    dates = [r.day for r in rows]
    quantities = np.array([float(r.qty) for r in rows])

    # Day indices (0, 1, 2, …)
    x = np.arange(len(quantities)).reshape(-1, 1)
    y = quantities

    # 3 — Linear regression (using numpy for zero extra dependencies)
    x_mean = x.mean()
    y_mean = y.mean()
    slope = np.sum((x.flatten() - x_mean) * (y - y_mean)) / (np.sum((x.flatten() - x_mean) ** 2) + 1e-9)
    intercept = y_mean - slope * x_mean

    # 4 — Forecast
    last_day = dates[-1] if dates else datetime.now(timezone.utc)
    forecast: List[Dict[str, Any]] = []
    for i in range(1, horizon_days + 1):
        future_x = len(quantities) - 1 + i
        predicted = max(0.0, slope * future_x + intercept)
        forecast_date = last_day + timedelta(days=i)
        forecast.append({
            "date": forecast_date.strftime("%Y-%m-%d") if hasattr(forecast_date, "strftime") else str(forecast_date),
            "predicted_qty": round(predicted, 1),
        })

    return {
        "article_id": str(article_id),
        "method": "linear_regression",
        "data_points_used": len(rows),
        "slope_per_day": round(float(slope), 3),
        "forecast": forecast,
    }


def _fallback_forecast(
    article_id: uuid.UUID,
    horizon_days: int,
    rows: list,
) -> Dict[str, Any]:
    """
    Simple average-based fallback when there are too few data points.
    """
    if rows:
        avg_daily = sum(r.qty for r in rows) / max(len(rows), 1)
    else:
        avg_daily = 0.0

    today = datetime.now(timezone.utc)
    forecast = [
        {
            "date": (today + timedelta(days=i)).strftime("%Y-%m-%d"),
            "predicted_qty": round(avg_daily, 1),
        }
        for i in range(1, horizon_days + 1)
    ]

    return {
        "article_id": str(article_id),
        "method": "simple_average",
        "data_points_used": len(rows),
        "avg_daily_demand": round(avg_daily, 1),
        "forecast": forecast,
    }
