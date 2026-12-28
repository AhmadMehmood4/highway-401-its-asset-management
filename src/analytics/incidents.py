"""Incident counts, rates and durations for the corridor."""

from __future__ import annotations

import math
import sqlite3
from collections import Counter
from datetime import datetime, timedelta
from statistics import mean, median

from src.synthetic import TORONTO

INCIDENT = "accidentsAndIncidents"
MAX_UNCERTAINTY_MIN = 30.0  # skip durations whose end time is too vague to use


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text)


def observed_days(db: sqlite3.Connection, max_gap_min: float = 15.0) -> float:
    """Days actually covered by good polls. Gaps longer than max_gap_min do not count."""
    times = [_time(row[0]) for row in db.execute(
        "SELECT poll_time_utc FROM ingestion_logs WHERE endpoint='events' "
        "AND status IN ('saved','unchanged') ORDER BY poll_time_utc")]
    covered = sum(((b - a) for a, b in zip(times, times[1:])
                   if b - a <= timedelta(minutes=max_gap_min)), timedelta())
    return covered.total_seconds() / 86400


def poisson_interval(count: int) -> tuple[float, float]:
    """Approximate 95% interval for a count (Byar's method)."""
    if count < 0:
        raise ValueError("count cannot be negative")
    low = 0.0 if count == 0 else count * (1 - 1 / (9 * count) - 1.96 / (3 * math.sqrt(count))) ** 3
    up = count + 1
    return low, up * (1 - 1 / (9 * up) + 1.96 / (3 * math.sqrt(up))) ** 3


def rate_per_million_vkt(count: float, aadt: float, length_km: float, days: float) -> float:
    """Events per million vehicle-km = count x 1,000,000 / (AADT x length x days)."""
    exposure = aadt * length_km * days
    if exposure <= 0:
        raise ValueError("exposure must be positive")
    return count * 1e6 / exposure


def section_rates(db: sqlite3.Connection, volume: str = "winter_adt_both") -> list[dict]:
    """Reported incident rate per section, both directions, with a 95% interval.

    Data is collected in winter, so MTO's winter volume is the default (A03).
    """
    if volume not in ("winter_adt_both", "aadt_both"):
        raise ValueError("unknown volume column")
    days = observed_days(db)
    rows = db.execute(
        """SELECT c.*, COUNT(e.event_id) AS n FROM corridor_sections c
           LEFT JOIN traffic_events e ON e.section_id = c.section_id AND e.event_type = ?
           GROUP BY c.section_id ORDER BY c.section_order""", (INCIDENT,)).fetchall()
    total = sum(row["n"] for row in rows)
    exposure = sum(row[volume] * row["length_km"] for row in rows) * days
    average = total * 1e6 / exposure if exposure else 0.0
    result = []
    for row in rows:
        if days <= 0:
            break
        low, high = (rate_per_million_vkt(value, row[volume], row["length_km"], days)
                     for value in poisson_interval(row["n"]))
        result.append({
            "section_id": row["section_id"], "section": row["section_name"], "events": row["n"],
            "per_km": round(row["n"] / row["length_km"], 1),
            "rate": round(rate_per_million_vkt(row["n"], row[volume], row["length_km"], days), 3),
            "rate_low": round(low, 3), "rate_high": round(high, 3),
            # Only call a section elevated if the whole interval is above average.
            "finding": "Above corridor average" if low > average else
                       "Below corridor average" if high < average else "No clear difference"})
    return result


def durations(db: sqlite3.Connection) -> dict:
    """Summary of ended incidents in the corridor. Active and vague ones are counted apart."""
    values, vague, no_start = [], 0, 0
    for row in db.execute(
            "SELECT * FROM traffic_events WHERE event_type=? AND section_id IS NOT NULL "
            "AND event_status='ended'", (INCIDENT,)):
        if not row["start_utc"]:
            no_start += 1
            continue
        last, gone = _time(row["last_seen_utc"]), _time(row["first_missing_utc"])
        if (gone - last).total_seconds() / 60 > MAX_UNCERTAINTY_MIN:
            vague += 1
            continue
        # The event ended somewhere between the two polls. Use the midpoint.
        minutes = (last + (gone - last) / 2 - _time(row["start_utc"])).total_seconds() / 60
        if minutes > 0:
            values.append((row["external_event_id"], minutes))
    active = db.execute("SELECT COUNT(*) FROM traffic_events WHERE event_type=? AND section_id "
                        "IS NOT NULL AND event_status='active'", (INCIDENT,)).fetchone()[0]
    minutes = [value for _, value in values]
    return {"used": len(minutes), "median_min": round(median(minutes), 1) if minutes else None,
            "mean_min": round(mean(minutes), 1) if minutes else None,
            "still_active": active, "excluded_vague_end": vague, "excluded_no_start": no_start,
            "values": values}


def time_patterns(db: sqlite3.Connection) -> dict[str, Counter]:
    """Counts by subtype, Toronto hour and weekday."""
    result = {"subtype": Counter(), "hour": Counter(), "weekday": Counter()}
    for row in db.execute("SELECT event_subtype, start_utc FROM traffic_events "
                          "WHERE event_type=? AND section_id IS NOT NULL", (INCIDENT,)):
        result["subtype"][row["event_subtype"] or "Not stated"] += 1
        if row["start_utc"]:
            local = _time(row["start_utc"]).astimezone(TORONTO)
            result["hour"][local.hour] += 1
            result["weekday"][local.strftime("%A")] += 1
    return result
