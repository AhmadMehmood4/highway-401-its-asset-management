"""Traffic flow calculations. Units: km, hours, vehicles."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime

from src.synthetic import TORONTO

FREE_FLOW_KMH = 100.0  # A17: reference speed for the travel time index


def density(volume_vph: float, speed_kmh: float) -> float:
    """Density (veh/km) = flow (veh/h) / speed (km/h)."""
    if speed_kmh <= 0:
        raise ValueError("speed must be positive")
    return volume_vph / speed_kmh


def travel_time_index(speed_kmh: float, free_flow_kmh: float = FREE_FLOW_KMH) -> float:
    """Observed time / free-flow time. Length cancels, leaving free-flow speed / speed."""
    if speed_kmh <= 0 or free_flow_kmh <= 0:
        raise ValueError("speeds must be positive")
    return free_flow_kmh / speed_kmh


def space_mean_speed(rows: Iterable[tuple[float, float]]) -> float:
    """Average (volume, speed) pairs as vehicle-km / vehicle-hours.

    A plain average overstates speed, because it ignores that more vehicles
    spend more time on the road when it is slow.
    """
    distance = hours = 0.0
    for volume, speed in rows:
        distance += volume
        hours += volume / speed
    if hours == 0:
        raise ValueError("no traffic to average")
    return distance / hours


def congestion_level(index: float) -> str:
    """Conceptual bands for this project, not an MTO standard (A18)."""
    if index < 1.15:
        return "Free"
    if index < 1.5:
        return "Moderate"
    return "Heavy" if index < 2.0 else "Severe"


def hourly_profile(db: sqlite3.Connection, direction: str) -> list[dict[str, float | int | str]]:
    """Corridor results for each weekday hour, in Toronto time."""
    groups: dict[int, list[tuple[float, float]]] = defaultdict(list)
    query = """SELECT m.timestamp_utc, m.volume_vph * c.length_km, m.average_speed_kmh
               FROM traffic_measurements m JOIN highway_segments s USING (segment_id)
               JOIN corridor_sections c USING (section_id) WHERE s.direction = ?"""
    cache: dict[str, int | None] = {}
    for stamp, weighted, speed in db.execute(query, (direction,)):
        if stamp not in cache:
            local = datetime.fromisoformat(stamp).astimezone(TORONTO)
            cache[stamp] = local.hour if local.weekday() < 5 else None
        if cache[stamp] is not None:
            groups[cache[stamp]].append((weighted, speed))
    total_km = db.execute("SELECT SUM(length_km) FROM corridor_sections").fetchone()[0]
    result = []
    for hour in sorted(groups):
        speed = space_mean_speed(groups[hour])
        index = travel_time_index(speed)
        result.append({"hour": hour, "speed_kmh": round(speed, 1),
                       "travel_time_min": round(total_km / speed * 60, 1),
                       "travel_time_index": round(index, 2), "level": congestion_level(index)})
    return result
