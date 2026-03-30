"""
WDT — Seed Warehouse Layout.

Creates 3 warehouse zones (A=fast, B=medium, C=slow) with 100
storage locations each (300 total).
"""

from __future__ import annotations

import logging
import uuid

from sqlalchemy.orm import Session

from database.models import LocationType, StorageLocation, ZoneCode

logger = logging.getLogger(__name__)

# Zone configuration: (zone, base_distance, location_type)
_ZONE_CONFIG = [
    (ZoneCode.A, 5.0, LocationType.PICK),       # Fast movers — closest to dock
    (ZoneCode.B, 30.0, LocationType.PICK),       # Medium movers
    (ZoneCode.C, 60.0, LocationType.BULK),       # Slow movers — farthest
]

_LOCATIONS_PER_ZONE = 100


def seed_warehouse(db: Session) -> list[StorageLocation]:
    """Insert 300 storage locations across 3 zones."""
    locations: list[StorageLocation] = []

    for zone, base_dist, loc_type in _ZONE_CONFIG:
        for idx in range(1, _LOCATIONS_PER_ZONE + 1):
            aisle = f"{(idx - 1) // 20 + 1:02d}"
            rack = f"R{(idx - 1) % 20 // 4 + 1}"
            level = f"L{(idx - 1) % 4 + 1}"
            position = f"P{idx % 5 + 1}"
            distance = base_dist + idx * 0.5

            loc = StorageLocation(
                id=uuid.uuid4(),
                zone=zone,
                aisle=aisle,
                rack=rack,
                level=level,
                position=position,
                max_capacity_units=100 if loc_type == LocationType.PICK else 500,
                location_type=loc_type,
                distance_from_dock_meters=round(distance, 1),
            )
            locations.append(loc)

    db.add_all(locations)
    db.commit()
    logger.info("Seeded %d storage locations.", len(locations))
    return locations
