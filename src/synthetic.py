"""Simulated traffic and simulated event polls. Seeded, so every run is identical.

Everything here is Synthetic engineering data. It tests the calculations.
It says nothing about how Highway 401 behaves.
"""

from __future__ import annotations

import random
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from src.corridor import load_sections
from src.ingestion.storage import RawStore, to_iso

TORONTO = ZoneInfo("America/Toronto")
SEED = 401
LANES_PER_DIRECTION = 7        # A15: assumed, not surveyed
EFFECTIVE_LENGTH_M = 7.5       # A16: vehicle plus detector length
WEEKEND_VOLUME_FACTOR = 0.85   # A14

# A14: assumed percent of daily volume by hour, Toronto time. Adds to 100.
HOURLY_PERCENT = [1.2, 0.8, 0.7, 0.8, 1.6, 3.9, 5.6, 6.2, 6.2, 5.6, 5.2, 5.2,
                  5.3, 5.4, 5.8, 6.2, 6.3, 6.3, 5.7, 4.8, 3.9, 3.2, 2.5, 1.6]
# A08: assumed weekday mean speed (km/h) by hour. Eastbound 7 to 9 am averages 47.
EASTBOUND_SPEED = [100, 100, 100, 100, 98, 85, 62, 47, 47, 60, 72, 76,
                   74, 70, 63, 55, 50, 49, 60, 78, 90, 96, 99, 100]
WESTBOUND_SPEED = [100, 100, 100, 100, 98, 88, 68, 55, 54, 62, 72, 75,
                   72, 67, 58, 50, 46, 46, 57, 76, 89, 96, 99, 100]
NAMES = ["Highway 400", "Keele Street", "Dufferin Street", "Allen Road", "Bathurst Street",
         "Avenue Road", "Yonge Street", "Bayview Avenue", "Leslie Street", "Highway 404"]


def occupancy_percent(volume_vph: float, speed_kmh: float, lanes: int) -> float:
    """Density per lane (veh/km) x effective length (m) / 10 gives percent of time occupied."""
    return min(100.0, volume_vph / speed_kmh / lanes * EFFECTIVE_LENGTH_M / 10)


def generate_measurements(db: sqlite3.Connection, start: datetime, days: int = 90) -> int:
    """Insert 15-minute simulated measurements for all 18 segments."""
    rng = random.Random(SEED)
    rows = []
    for section in load_sections():
        for code, speeds in (("EB", EASTBOUND_SPEED), ("WB", WESTBOUND_SPEED)):
            for step in range(days * 96):
                moment = start + timedelta(minutes=15 * step)
                local = moment.astimezone(TORONTO)
                weekend = local.weekday() >= 5
                volume = section.aadt / 2 * HOURLY_PERCENT[local.hour] / 100
                volume *= (WEEKEND_VOLUME_FACTOR if weekend else 1) * rng.uniform(0.94, 1.06)
                mean = max(speeds[local.hour], 85) if weekend else speeds[local.hour]
                speed = min(115.0, max(10.0, rng.gauss(mean, mean * 0.08)))
                rows.append((f"{section.section_id}-{code}", to_iso(moment), round(speed, 1),
                             round(volume), round(occupancy_percent(volume, speed, LANES_PER_DIRECTION), 1),
                             "Synthetic engineering data"))
    db.executemany(
        "INSERT INTO traffic_measurements (segment_id, timestamp_utc, average_speed_kmh, "
        "volume_vph, occupancy_pct, data_classification) VALUES (?,?,?,?,?,?)", rows)
    db.commit()
    return len(rows)


def simulate_polls(store: RawStore, start: datetime, days: int = 21,
                   events_per_day: float = 14.0) -> dict[str, float]:
    """Write a simulated poll history with one outage. Return the true durations (minutes).

    The truth is known here, so it shows whether the loader recovers it.
    """
    rng = random.Random(SEED)
    sections = load_sections()
    weights = [item.vehicle_km_per_day for item in sections]
    events, truth, moment, number = [], {}, start, 0
    while (moment := moment + timedelta(days=rng.expovariate(events_per_day))) < start + timedelta(days=days):
        number += 1
        index = rng.choices(range(9), weights)[0]
        eastbound = rng.random() < 0.5
        kind = rng.choices(["collision", "stalled vehicle", "debris"], [45, 40, 15])[0]
        minutes = min(480.0, max(6.0, rng.lognormvariate(3.6, 0.7)))
        stamp, direction = int(moment.timestamp()), "Eastbound" if eastbound else "Westbound"
        identifier = 950000 + number
        events.append((moment, moment + timedelta(minutes=minutes), {
            "ID": identifier, "SourceId": f"SIM-{identifier}", "Organization": "SIMULATED",
            "RoadwayName": "401", "DirectionOfTravel": direction,
            "Description": f"[SIMULATED] {kind} on Highway 401 {direction.lower()} at "
                           f"{NAMES[index if eastbound else index + 1]}",
            "Reported": stamp, "LastUpdated": stamp, "StartDate": stamp, "PlannedEndDate": None,
            "LanesAffected": f"{rng.randint(1, 3)} lanes", "Latitude": None, "Longitude": None,
            "EventType": "accidentsAndIncidents", "EventSubType": kind,
            "IsFullClosure": kind == "collision" and rng.random() < 0.05,
            "Severity": rng.choice(["Minor", "Major", "Unknown"]),
        }))
        truth[str(identifier)] = minutes
    outage = (start + timedelta(days=4, hours=2), start + timedelta(days=4, hours=5))
    for step in range(days * 288):
        now = start + timedelta(minutes=5 * step, seconds=7)
        if outage[0] <= now < outage[1]:
            store.save_failure("events", now, "SIMULATED outage", 503, 4)
            continue
        active = [record for begin, end, record in events if begin <= now < end]
        # A long-running roadwork record, so the list is never empty.
        active.append({"ID": 959999, "RoadwayName": "401", "DirectionOfTravel": "Both Directions",
                       "Description": "[SIMULATED] roadwork between Bayview Avenue and Leslie Street",
                       "StartDate": int(start.timestamp()), "EventType": "roadwork", "IsFullClosure": False})
        store.save_success("events", now, active, 200, 1)
    return truth
