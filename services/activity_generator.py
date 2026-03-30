"""
WDT — Warehouse Activity Generator (Cron Job).

Runs every 2 minutes and hits the API to simulate realistic warehouse
operations:

  1. Create 1-3 new outbound orders (customer demand).
  2. Occasionally create an inbound PO (replenishment).
  3. Advance existing orders through their lifecycle:
       PENDING → PICKING → PACKED → DISPATCHED
  4. Record stock movements (PICK / RECEIPT / PUTAWAY).

This gives the dashboard a continuous stream of live activity.

Run:  python -m services.activity_generator          (one shot)
      python -m services.activity_generator --loop    (every 2 min)
"""

from __future__ import annotations

import logging
import random
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("activity_generator")

API_URL = "http://api:8000"  # inside Docker network
OPERATOR_IDS = [f"OP-{i}" for i in range(100, 120)]

# ── Helpers ─────────────────────────────────────────────────────────────


def api(method: str, path: str, **kwargs) -> dict | list | None:
    """Call the WDT API; return JSON or None on failure."""
    try:
        with httpx.Client(base_url=API_URL, timeout=15) as c:
            resp = getattr(c, method)(path, **kwargs)
            resp.raise_for_status()
            return resp.json()
    except Exception as exc:
        logger.warning("API %s %s failed: %s", method.upper(), path, exc)
        return None


def pick_random(items: list, k: int = 1):
    """Return up to k random items from a list."""
    k = min(k, len(items))
    return random.sample(items, k) if k > 0 else []


# ── Data Loaders ────────────────────────────────────────────────────────


def load_articles() -> list[dict]:
    """Fetch all articles from the API."""
    return api("get", "/articles") or []


def load_locations() -> list[dict]:
    """Fetch all storage locations."""
    return api("get", "/stock/locations") or []


def load_orders(status: str | None = None) -> list[dict]:
    """Fetch orders, optionally filtered by status."""
    params = {"status": status} if status else {}
    return api("get", "/orders", params=params) or []


def load_suppliers() -> list[dict]:
    """Fetch all suppliers."""
    return api("get", "/stock/suppliers") or []


# ── Action: Create Outbound Orders ──────────────────────────────────────


_outbound_counter = {"seq": 1000}


def create_outbound_orders(articles: list[dict], locations: list[dict]) -> int:
    """Create 1-3 new outbound (sales) orders with random line items."""
    if not articles or not locations:
        return 0

    count = random.randint(1, 3)
    created = 0

    for _ in range(count):
        _outbound_counter["seq"] += 1
        num_lines = random.randint(1, 5)
        line_articles = pick_random(articles, num_lines)

        lines = []
        for art in line_articles:
            loc = random.choice(locations)
            lines.append({
                "article_id": art["id"],
                "quantity_ordered": random.randint(1, 20),
                "storage_location_id": loc["id"],
            })

        now = datetime.now(timezone.utc)
        promised = now + timedelta(days=random.randint(1, 5))
        payload = {
            "order_number": f"SO-AUTO-{_outbound_counter['seq']:05d}",
            "order_type": "OUTBOUND",
            "customer_id": f"CUST-{random.randint(100, 999)}",
            "promised_at": promised.isoformat(),
            "priority": random.randint(1, 5),
            "lines": lines,
        }
        result = api("post", "/orders", json=payload)
        if result:
            created += 1
            logger.info(
                "Created outbound order %s (%d lines)",
                payload["order_number"],
                len(lines),
            )
    return created


# ── Action: Create Inbound PO ───────────────────────────────────────────


_inbound_counter = {"seq": 500}


def create_inbound_order(articles: list[dict], locations: list[dict]) -> bool:
    """Create a replenishment inbound order (30% chance per cycle)."""
    if random.random() > 0.30 or not articles or not locations:
        return False

    _inbound_counter["seq"] += 1
    num_lines = random.randint(1, 4)
    line_articles = pick_random(articles, num_lines)

    lines = []
    for art in line_articles:
        loc = random.choice(locations)
        lines.append({
            "article_id": art["id"],
            "quantity_ordered": random.randint(20, 200),
            "storage_location_id": loc["id"],
        })

    now = datetime.now(timezone.utc)
    promised = now + timedelta(days=random.randint(3, 14))
    payload = {
        "order_number": f"PO-AUTO-{_inbound_counter['seq']:05d}",
        "order_type": "INBOUND",
        "promised_at": promised.isoformat(),
        "priority": random.randint(2, 4),
        "lines": lines,
    }
    result = api("post", "/orders", json=payload)
    if result:
        logger.info(
            "Created inbound PO %s (%d lines)", payload["order_number"], len(lines)
        )
        return True
    return False


# ── Action: Advance Order Statuses ──────────────────────────────────────

_STATUS_TRANSITIONS = {
    "PENDING": "PICKING",
    "PICKING": "PACKED",
    "PACKED": "DISPATCHED",
}


def advance_orders() -> dict[str, int]:
    """Move a batch of orders to the next status in the pipeline."""
    stats = {"PENDING→PICKING": 0, "PICKING→PACKED": 0, "PACKED→DISPATCHED": 0}

    for current_status, next_status in _STATUS_TRANSITIONS.items():
        orders = load_orders(status=current_status)
        if not orders:
            continue

        # Move a random subset (30-70% of orders in this status)
        fraction = random.uniform(0.3, 0.7)
        to_advance = pick_random(orders, max(1, int(len(orders) * fraction)))

        for order in to_advance:
            result = api(
                "put",
                f"/orders/{order['id']}/status",
                json={"status": next_status},
            )
            if result:
                key = f"{current_status}→{next_status}"
                stats[key] += 1
                logger.info(
                    "Advanced %s: %s → %s",
                    order["order_number"],
                    current_status,
                    next_status,
                )

    return stats


# ── Action: Generate Stock Movements ────────────────────────────────────


def generate_stock_movements(
    articles: list[dict], locations: list[dict]
) -> int:
    """Create 3-8 random stock movements (PICK / RECEIPT / PUTAWAY)."""
    if not articles or not locations:
        return 0

    count = random.randint(3, 8)
    created = 0

    for _ in range(count):
        art = random.choice(articles)
        loc = random.choice(locations)
        movement_type = random.choices(
            ["PICK", "RECEIPT", "PUTAWAY", "TRANSFER"],
            weights=[40, 25, 20, 15],
            k=1,
        )[0]

        payload: dict = {
            "article_id": art["id"],
            "quantity": random.randint(1, 30),
            "movement_type": movement_type,
            "operator_id": random.choice(OPERATOR_IDS),
        }

        if movement_type == "PICK":
            payload["from_location_id"] = loc["id"]
        elif movement_type in ("RECEIPT", "PUTAWAY"):
            payload["to_location_id"] = loc["id"]
        elif movement_type == "TRANSFER":
            payload["from_location_id"] = loc["id"]
            payload["to_location_id"] = random.choice(locations)["id"]

        result = api("post", "/stock/movement", json=payload)
        if result:
            created += 1

    logger.info("Created %d / %d stock movements.", created, count)
    return created


# ── Main Cycle ──────────────────────────────────────────────────────────


def run_cycle() -> None:
    """Execute one full activity cycle."""
    logger.info("═══ Activity cycle started ═══")

    articles = load_articles()
    locations = load_locations()

    if not articles:
        logger.warning("No articles in DB — skipping cycle.")
        return

    # 1 — New outbound orders
    n_out = create_outbound_orders(articles, locations)

    # 2 — Possibly a new inbound PO
    new_po = create_inbound_order(articles, locations)

    # 3 — Advance existing orders through the pipeline
    transitions = advance_orders()

    # 4 — Stock movements
    n_moves = generate_stock_movements(articles, locations)

    logger.info(
        "═══ Cycle complete: +%d outbound, +%d inbound, transitions=%s, moves=%d ═══",
        n_out,
        1 if new_po else 0,
        transitions,
        n_moves,
    )


# ── Entry Point ─────────────────────────────────────────────────────────

CYCLE_INTERVAL_SECONDS = 120  # 2 minutes


def main() -> None:
    loop_mode = "--loop" in sys.argv

    if loop_mode:
        logger.info(
            "Activity generator starting in LOOP mode (every %ds).",
            CYCLE_INTERVAL_SECONDS,
        )
        # Small initial delay to let the API warm up
        time.sleep(10)
        while True:
            try:
                run_cycle()
            except Exception:
                logger.exception("Unhandled error in activity cycle.")
            time.sleep(CYCLE_INTERVAL_SECONDS)
    else:
        run_cycle()


if __name__ == "__main__":
    main()
