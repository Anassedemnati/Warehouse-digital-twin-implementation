"""
WDT — Streamlit Dashboard.

Five-page dashboard that visualises the Warehouse Digital Twin state
by calling the FastAPI backend.

Pages:
  1. Live Overview   — KPI cards, zone status, auto-refresh
  2. Inventory       — Article search, stock bar chart, ABC pie
  3. Orders          — Order queue, at-risk, picking Gantt
  4. Simulation      — Scenario sliders, run & display results
  5. Supply Chain    — Supplier table, reorder recs, disruption viz
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import os

import httpx
import pandas as pd
import streamlit as st

# ── Configuration ───────────────────────────────────────────────────────

API_URL = os.environ.get("API_BASE_URL", "http://localhost:8000")
REFRESH_SECONDS = 30


def _api(path: str, method: str = "GET", **kwargs) -> dict | list | None:
    """Call the WDT API and return JSON (or None on error)."""
    try:
        with httpx.Client(base_url=API_URL, timeout=10) as client:
            if method == "POST":
                resp = client.post(path, **kwargs)
            else:
                resp = client.get(path, **kwargs)
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:
        st.error(f"API Error ({path}): {exc}")
        return None


# ═══════════════════════════════════════════════════════════════════════
# Sidebar Navigation
# ═══════════════════════════════════════════════════════════════════════

st.set_page_config(page_title="WDT Dashboard", page_icon="🏭", layout="wide")

page = st.sidebar.radio(
    "Navigation",
    ["🏠 Live Overview", "📦 Inventory", "📋 Orders", "⚙️ Simulation", "🚚 Supply Chain"],
)


# ═══════════════════════════════════════════════════════════════════════
# Page 1 — LIVE OVERVIEW
# ═══════════════════════════════════════════════════════════════════════

if page == "🏠 Live Overview":
    st.title("🏠 Live Warehouse Overview")

    data = _api("/kpi/dashboard")
    if data:
        kpi = data.get("current_kpi") or {}
        alerts = data.get("alerts", [])
        sim_running = data.get("simulation_running", False)

        # KPI Cards
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Fulfillment Rate", f"{kpi.get('fulfillment_rate', 0) * 100:.1f}%")
        c2.metric("Capacity", f"{kpi.get('capacity_utilization', 0) * 100:.1f}%")
        c3.metric("Active Stockouts", kpi.get("stockout_count", 0))
        c4.metric("Avg Cycle (min)", f"{kpi.get('avg_order_cycle_minutes', 0):.1f}")

        st.divider()

        col_left, col_right = st.columns(2)

        with col_left:
            st.subheader("🔔 Recent Alerts")
            if alerts:
                for a in alerts[:10]:
                    icon = "🔴" if a.get("severity") == "CRITICAL" else ("🟡" if a.get("severity") == "WARN" else "🔵")
                    st.markdown(f"{icon} **{a.get('alert_type', '')}** — {a.get('message', '')}")
            else:
                st.success("No active alerts.")

        with col_right:
            st.subheader("⚙️ Simulation Status")
            st.info(f"Engine running: **{sim_running}**")

    # Auto-refresh
    time.sleep(REFRESH_SECONDS)
    st.rerun()


# ═══════════════════════════════════════════════════════════════════════
# Page 2 — INVENTORY
# ═══════════════════════════════════════════════════════════════════════

elif page == "📦 Inventory":
    st.title("📦 Inventory Management")

    search = st.text_input("🔍 Search by SKU or name")

    articles = _api("/articles")
    if articles:
        df = pd.DataFrame(articles)
        if search:
            mask = (
                df["sku"].str.contains(search, case=False, na=False)
                | df["name"].str.contains(search, case=False, na=False)
            )
            df = df[mask]

        st.dataframe(df[["sku", "name", "category", "reorder_point", "unit_cost"]].head(50), use_container_width=True)

        # ABC pie chart
        if "category" in df.columns and not df.empty:
            st.subheader("ABC Analysis")
            abc_counts = df["category"].value_counts()
            st.bar_chart(abc_counts)

    # Stock alerts
    st.subheader("⚠️ Low Stock / Stockout Alerts")
    alerts = _api("/stock/alerts")
    if alerts:
        alert_df = pd.DataFrame(alerts)
        st.dataframe(alert_df, use_container_width=True)
    else:
        st.success("All stock levels healthy.")


# ═══════════════════════════════════════════════════════════════════════
# Page 3 — ORDERS
# ═══════════════════════════════════════════════════════════════════════

elif page == "📋 Orders":
    st.title("📋 Order Management")

    col1, col2 = st.columns(2)
    with col1:
        status_filter = st.selectbox("Status", ["", "PENDING", "PICKING", "PACKED", "DISPATCHED", "CANCELLED"])
    with col2:
        type_filter = st.selectbox("Type", ["", "INBOUND", "OUTBOUND"])

    params = {}
    if status_filter:
        params["status"] = status_filter
    if type_filter:
        params["order_type"] = type_filter

    orders = _api("/orders", params=params)
    if orders:
        df = pd.DataFrame(orders)
        st.dataframe(
            df[["order_number", "order_type", "status", "priority", "total_lines", "created_at", "promised_at"]],
            use_container_width=True,
        )
    else:
        st.info("No orders found.")

    # At-risk
    st.subheader("🚨 At-Risk Orders")
    at_risk = _api("/orders/at-risk")
    if at_risk:
        st.dataframe(pd.DataFrame(at_risk), use_container_width=True)
    else:
        st.success("No orders at risk.")


# ═══════════════════════════════════════════════════════════════════════
# Page 4 — SIMULATION
# ═══════════════════════════════════════════════════════════════════════

elif page == "⚙️ Simulation":
    st.title("⚙️ Simulation & What-If Scenarios")

    st.subheader("Run a Scenario")

    scenario_type = st.selectbox("Scenario Type", ["supplier_delay", "demand_spike"])

    if scenario_type == "supplier_delay":
        delay_days = st.slider("Additional Delay (days)", 0, 30, 5)
        payload = {"type": "supplier_delay", "delay_days": delay_days}
    else:
        spike_pct = st.slider("Demand Spike (%)", 0, 200, 50)
        payload = {"type": "demand_spike", "demand_spike_pct": spike_pct}

    if st.button("▶️ Run Scenario"):
        result = _api("/simulation/scenario", method="POST", json=payload)
        if result:
            st.success(result.get("message", "Scenario completed."))
            if result.get("articles_at_risk"):
                st.warning(f"Articles at risk: {len(result['articles_at_risk'])}")
            st.json(result)

    st.divider()

    st.subheader("Current Simulation State")
    state = _api("/simulation/state")
    if state:
        st.json(state)


# ═══════════════════════════════════════════════════════════════════════
# Page 5 — SUPPLY CHAIN
# ═══════════════════════════════════════════════════════════════════════

elif page == "🚚 Supply Chain":
    st.title("🚚 Supply Chain Overview")

    # Simulation-based supply chain data
    st.subheader("Supplier Performance")
    sim_state = _api("/simulation/predictions")
    if sim_state:
        preds = sim_state.get("predictions", [])
        sc_pred = next((p for p in preds if p.get("source") == "supply_chain"), None)
        if sc_pred and sc_pred.get("supplier_performance"):
            st.dataframe(pd.DataFrame(sc_pred["supplier_performance"]), use_container_width=True)

        st.subheader("📋 Reorder Recommendations")
        if sc_pred and sc_pred.get("recommended_orders"):
            st.dataframe(pd.DataFrame(sc_pred["recommended_orders"]), use_container_width=True)
        else:
            st.success("No reorders needed at this time.")

        st.subheader("⚠️ Articles at Risk")
        if sc_pred and sc_pred.get("articles_at_risk"):
            st.dataframe(pd.DataFrame(sc_pred["articles_at_risk"]), use_container_width=True)
        else:
            st.success("No supply-chain risk detected.")
    else:
        st.info("Run a simulation tick to populate supply chain data.")
