"""
WDT — Real-Time ERP / WMS Sync Service.

Periodically polls the external WMS and ERP APIs, reconciles data
with the local PostgreSQL database, and pushes updates.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.orm import Session

from config import get_settings
from database.connection import SessionLocal

logger = logging.getLogger(__name__)
settings = get_settings()


class ERPWMSSyncService:
    """Bidirectional sync loop between WDT and external WMS / ERP."""

    def __init__(self) -> None:
        self._running = False
        self._task: Optional[asyncio.Task] = None  # type: ignore[type-arg]

    async def start(self) -> None:
        """Start the background sync loop."""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("ERP/WMS sync service started.")

    async def stop(self) -> None:
        """Stop the sync loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("ERP/WMS sync service stopped.")

    async def _loop(self) -> None:
        """Main sync loop — runs every SIMULATION_TICK_SECONDS."""
        while self._running:
            try:
                await self._sync_tick()
            except Exception:
                logger.exception("Sync tick failed.")
            await asyncio.sleep(settings.SIMULATION_TICK_SECONDS * 2)  # slower cadence

    async def _sync_tick(self) -> None:
        """Execute one sync cycle: pull from WMS → reconcile → push updates."""
        db: Session = SessionLocal()
        try:
            # 1 — Pull stock updates from WMS
            wms_data = await self._pull_wms_stock()
            if wms_data:
                self._reconcile_stock(db, wms_data)

            # 2 — Pull order updates from ERP
            erp_data = await self._pull_erp_orders()
            if erp_data:
                self._reconcile_orders(db, erp_data)

            logger.debug("Sync tick completed.")
        finally:
            db.close()

    # ── WMS Pull ────────────────────────────────────────────────────

    async def _pull_wms_stock(self) -> List[Dict[str, Any]]:
        """Fetch latest stock snapshot from the WMS API."""
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(
                    f"{settings.WMS_API_URL}/stock",
                    headers={"Authorization": f"Bearer {settings.WMS_API_KEY}"},
                )
                resp.raise_for_status()
                return resp.json()
        except httpx.HTTPError as exc:
            logger.warning("WMS stock pull failed: %s", exc)
            return []

    # ── ERP Pull ────────────────────────────────────────────────────

    async def _pull_erp_orders(self) -> List[Dict[str, Any]]:
        """Fetch recent orders from the ERP API."""
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(
                    f"{settings.ERP_API_URL}/orders",
                    headers={"Authorization": f"Bearer {settings.ERP_API_KEY}"},
                )
                resp.raise_for_status()
                return resp.json()
        except httpx.HTTPError as exc:
            logger.warning("ERP order pull failed: %s", exc)
            return []

    # ── Reconciliation ──────────────────────────────────────────────

    @staticmethod
    def _reconcile_stock(db: Session, wms_data: List[Dict[str, Any]]) -> None:
        """
        Compare WMS stock snapshot with local DB and update discrepancies.

        This is a placeholder — real implementation depends on the
        WMS payload schema.
        """
        logger.debug("Reconciling %d stock records from WMS.", len(wms_data))
        # TODO: implement per your WMS contract
        # for item in wms_data:
        #     sku = item["sku"]
        #     location_code = item["location"]
        #     quantity = item["quantity"]
        #     ...

    @staticmethod
    def _reconcile_orders(db: Session, erp_data: List[Dict[str, Any]]) -> None:
        """
        Compare ERP order feed with local DB and create / update orders.

        This is a placeholder — real implementation depends on the
        ERP payload schema.
        """
        logger.debug("Reconciling %d orders from ERP.", len(erp_data))
        # TODO: implement per your ERP contract
