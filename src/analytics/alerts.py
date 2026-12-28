"""Rule-based alerts. They recommend a review and never act on equipment."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from src.assets import ANALYSIS_DATE, CONCEPT, evaluate
from src.ingestion.storage import to_iso

LONG_DURATION_MIN = 120
MULTIPLE_EVENTS = 3


def create_event_alerts(db: sqlite3.Connection, now: datetime) -> int:
    """Check active events and store alerts. Asset alerts are separate, below."""
    stamp, cutoff = to_iso(now), to_iso(now - timedelta(minutes=LONG_DURATION_MIN))
    found = []
    active = db.execute("SELECT * FROM traffic_events WHERE event_status='active' "
                        "AND section_id IS NOT NULL").fetchall()
    for row in active:
        label = f"Event {row['external_event_id']}"
        if row["is_full_closure"]:
            found.append(("Full closure", "High", row["section_id"], f"{label}: full closure reported",
                          "Confirm on 511 and review detour information", row["data_classification"]))
        elif (row["event_type"] == "accidentsAndIncidents" and row["start_utc"]
              and row["start_utc"] < cutoff):
            found.append(("Long duration", "Medium", row["section_id"],
                          f"{label}: active for more than {LONG_DURATION_MIN} minutes",
                          "Check that the record is still current", row["data_classification"]))
    for row in db.execute(
            "SELECT section_id, COUNT(*) n, MIN(data_classification) c FROM traffic_events "
            "WHERE event_status='active' AND event_type='accidentsAndIncidents' AND section_id "
            "IS NOT NULL GROUP BY section_id HAVING n >= ?", (MULTIPLE_EVENTS,)):
        found.append(("Multiple events", "High", row["section_id"], f"{row['n']} active incidents",
                      "Review whether the events are related", row["c"]))
    db.executemany("INSERT INTO alerts (created_utc, category, severity, section_id, trigger_text, "
                   "review_action, data_classification) VALUES (?,?,?,?,?,?,?)",
                   [(stamp, *item) for item in found])
    db.commit()
    return len(found)


def create_asset_alerts(db: sqlite3.Connection, now: datetime) -> int:
    """Alert on overdue inspections and High or Critical priority assets. Conceptual assets only."""
    found = []
    for row in evaluate():
        if row["due"] < ANALYSIS_DATE:
            late = (ANALYSIS_DATE - row["due"]).days
            found.append(("Overdue inspection", "High" if late > 90 else "Medium", row["asset_id"],
                          f"Inspection overdue by {late} days", "Schedule an inspection"))
        if row["class"] in ("Critical", "High"):
            found.append(("High priority", "High" if row["class"] == "Critical" else "Medium", row["asset_id"],
                          f"Priority score {row['score']:.1f}", f"Review: {row['action'].lower()}"))
    db.executemany("INSERT INTO alerts (created_utc, category, severity, asset_id, trigger_text, "
                   "review_action, data_classification) VALUES (?,?,?,?,?,?,?)",
                   [(to_iso(now), *item, CONCEPT) for item in found])
    db.commit()
    return len(found)
