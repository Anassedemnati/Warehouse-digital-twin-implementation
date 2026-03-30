"""
WDT — Warehouse Digital Twin: FastAPI Application Entry Point.

Configures the FastAPI app, includes all routers, initialises the
database on startup, and starts the simulation engine loop.
Also exposes a WebSocket endpoint for real-time alert streaming.
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import List

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from config import get_settings
from database.connection import engine, SessionLocal
from database.models import Base
from simulation.engine import get_simulation

# ── Routers ─────────────────────────────────────────────────────────────

from api.routes_articles import router as articles_router
from api.routes_stock import router as stock_router
from api.routes_orders import router as orders_router
from api.routes_simulation import router as simulation_router
from api.routes_kpi import router as kpi_router

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("wdt")


# ─── WebSocket Connection Manager ──────────────────────────────────────


class AlertConnectionManager:
    """Manages active WebSocket connections for the alert stream."""

    def __init__(self) -> None:
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        """Accept a new WebSocket connection."""
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info("WebSocket client connected. Total: %d", len(self.active_connections))

    def disconnect(self, websocket: WebSocket) -> None:
        """Remove a disconnected WebSocket."""
        self.active_connections.remove(websocket)
        logger.info("WebSocket client disconnected. Total: %d", len(self.active_connections))

    async def broadcast(self, message: dict) -> None:
        """Send a JSON message to all connected clients."""
        payload = json.dumps(message, default=str)
        disconnected: List[WebSocket] = []
        for connection in self.active_connections:
            try:
                await connection.send_text(payload)
            except Exception:
                disconnected.append(connection)
        for ws in disconnected:
            self.active_connections.remove(ws)


alert_manager = AlertConnectionManager()


# ─── Lifespan (startup / shutdown) ─────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: runs on startup and shutdown."""
    # ── Startup ─────────────────────────────────────────────────────
    logger.info("Creating database tables (if not exists)…")
    Base.metadata.create_all(bind=engine)

    logger.info("Starting simulation engine…")
    sim = get_simulation()
    await sim.start()

    # Background task: push alerts via WebSocket
    async def _alert_broadcaster():
        """Poll simulation alerts and push them to WebSocket clients."""
        while True:
            try:
                state = sim.get_state()
                alerts = state.get("alerts", [])
                for alert in alerts:
                    alert["timestamp"] = datetime.now(timezone.utc).isoformat()
                    await alert_manager.broadcast(alert)
            except Exception:
                logger.exception("Alert broadcaster error.")
            await asyncio.sleep(settings.SIMULATION_TICK_SECONDS)

    broadcaster_task = asyncio.create_task(_alert_broadcaster())

    yield  # ── Application runs here ───────────────────────────────

    # ── Shutdown ────────────────────────────────────────────────────
    logger.info("Shutting down simulation engine…")
    await sim.stop()
    broadcaster_task.cancel()
    try:
        await broadcaster_task
    except asyncio.CancelledError:
        pass
    logger.info("WDT shutdown complete.")


# ─── App Factory ────────────────────────────────────────────────────────

app = FastAPI(
    title="WDT — Warehouse Digital Twin",
    description=(
        "Real-time Digital Twin API for warehouse storage, supply chain, "
        "and article management. Provides simulation, KPIs, alerts, "
        "and optimized picking routes."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# ── CORS ────────────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Include Routers ─────────────────────────────────────────────────────

app.include_router(articles_router)
app.include_router(stock_router)
app.include_router(orders_router)
app.include_router(simulation_router)
app.include_router(kpi_router)


# ── Health Check ────────────────────────────────────────────────────────


@app.get("/health", tags=["Health"])
def health_check():
    """Basic health-check endpoint."""
    sim = get_simulation()
    return {
        "status": "ok",
        "simulation_running": sim.running,
        "tick_count": sim.tick_count,
    }


# ── WebSocket: Alert Stream ────────────────────────────────────────────


@app.websocket("/ws/alerts")
async def websocket_alerts(websocket: WebSocket):
    """
    WebSocket endpoint that streams new alerts in real time.

    Connect via: ``ws://localhost:8000/ws/alerts``
    Messages are JSON: ``{type, severity, message, timestamp}``
    """
    await alert_manager.connect(websocket)
    try:
        while True:
            # Keep connection alive; client can send pings
            await websocket.receive_text()
    except WebSocketDisconnect:
        alert_manager.disconnect(websocket)


# ── Reports Download ────────────────────────────────────────────────────


@app.get("/reports/daily", tags=["Reports"])
def download_daily_report(
    date: str = "2026-03-30",
):
    """
    Download a daily Excel report.

    Query parameter ``date`` in YYYY-MM-DD format.
    """
    from services.excel_export import generate_daily_report
    from database.connection import SessionLocal

    db = SessionLocal()
    try:
        filepath = generate_daily_report(db, report_date=date)
        return FileResponse(
            path=filepath,
            filename=f"WDT_Daily_Report_{date}.xlsx",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    finally:
        db.close()
