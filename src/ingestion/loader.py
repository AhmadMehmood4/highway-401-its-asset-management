"""Rebuild event history in SQLite by replaying the saved polls in time order."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from src.ingestion.locate import Point, is_highway_401, locate
from src.ingestion.storage import SUCCESS, RawStore, to_iso

MISSES_TO_CLOSE = 2  # assumption A04
CODES = {"Eastbound": "EB", "Westbound": "WB"}


def unix_to_utc(value: Any) -> str | None:
    """Convert Unix seconds to UTC text. Missing, zero or odd values become None."""
    try:
        seconds = int(value)
        return to_iso(datetime.fromtimestamp(seconds, timezone.utc)) if seconds > 0 else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _write(db: sqlite3.Connection, feed: str, record: dict, seen: str,
           points: list[Point] | None, classification: str,
           change: str = "new", previous: dict | None = None) -> int:
    """Insert or update one event and record what changed. Return its event_id."""
    section, method = locate(record, points)
    code = CODES.get(record.get("DirectionOfTravel"))
    closure = record.get("IsFullClosure")
    row = {
        "source_feed": feed, "external_event_id": str(record["ID"]),
        "section_id": section, "segment_id": f"{section}-{code}" if section and code else None,
        "location_method": method, "roadway": record.get("RoadwayName"),
        "direction": record.get("DirectionOfTravel"), "event_type": record.get("EventType"),
        "event_subtype": record.get("EventSubType"), "description": record.get("Description"),
        "severity": record.get("Severity"), "lanes_affected": record.get("LanesAffected"),
        "is_full_closure": None if closure is None else int(closure),
        "latitude": record.get("Latitude"), "longitude": record.get("Longitude"),
        "reported_utc": unix_to_utc(record.get("Reported")),
        "start_utc": unix_to_utc(record.get("StartDate")),
        "planned_end_utc": unix_to_utc(record.get("PlannedEndDate")),
        "last_updated_utc": unix_to_utc(record.get("LastUpdated")),
        "first_seen_utc": seen, "last_seen_utc": seen, "first_missing_utc": None,
        "event_status": "active", "data_classification": classification,
    }
    columns = ", ".join(row)
    marks = ", ".join(f":{name}" for name in row)
    updates = ", ".join(f"{name}=excluded.{name}" for name in row
                        if name not in ("source_feed", "external_event_id", "first_seen_utc"))
    event_id = db.execute(
        f"INSERT INTO traffic_events ({columns}) VALUES ({marks}) "
        f"ON CONFLICT (source_feed, external_event_id) DO UPDATE SET {updates} "
        "RETURNING event_id", row).fetchone()[0]
    fields = None
    if change == "changed" and previous is not None:
        fields = ",".join(sorted(k for k in set(record) | set(previous) if record.get(k) != previous.get(k)))
    db.execute("INSERT INTO event_snapshots (event_id, seen_utc, change_type, changed_fields, raw_json) "
               "VALUES (?,?,?,?,?)",
               (event_id, seen, change, fields, json.dumps(record, ensure_ascii=False, sort_keys=True)))
    return event_id


def replay(db: sqlite3.Connection, store: RawStore, points: list[Point] | None,
           classification: str) -> dict[str, int]:
    """Load every poll. Return counts, including records skipped as invalid."""
    counts = {"polls": 0, "skipped_records": 0}
    for feed in ("events", "construction"):
        content: dict[str, str] = {}   # ID -> last content, to detect changes
        previous: dict[str, dict] = {}  # ID -> last record, to list changed fields
        ended: set[str] = set()
        event_ids: dict[str, int] = {}
        last_seen: dict[str, str] = {}
        missing: dict[str, tuple[int, str]] = {}  # ID -> (misses, time of first miss)
        previous_file, records = None, []
        for poll in (row for row in store.read_log() if row["endpoint"] == feed):
            if poll["status"] not in SUCCESS:
                continue  # a failed or empty poll is a gap, not a cleared road (A05)
            counts["polls"] += 1
            now = poll["poll_time_utc"]
            if poll["file"] != previous_file:
                loaded = store.load(poll["file"])
                valid = [r for r in loaded if r.get("ID") is not None]
                counts["skipped_records"] += len(loaded) - len(valid)
                # Older raw files may hold the whole province. Keep Highway 401 only.
                records = [r for r in valid if is_highway_401(r.get("RoadwayName"))]
                previous_file = poll["file"]
            present = {str(r["ID"]): r for r in records}
            for key, record in present.items():
                text = json.dumps(record, sort_keys=True)
                if content.get(key) != text:
                    change = ("reopened" if key in ended else
                              "changed" if key in content else "new")
                    event_ids[key] = _write(db, feed, record, now, points, classification,
                                            change, previous.get(key))
                    content[key], previous[key] = text, record
                    ended.discard(key)
                last_seen[key] = now
                missing.pop(key, None)
            for key in [k for k in content if k not in present]:
                misses, since = missing.get(key, (0, now))
                missing[key] = (misses + 1, since)
                if misses + 1 >= MISSES_TO_CLOSE:
                    db.execute(
                        "UPDATE traffic_events SET event_status='ended', last_seen_utc=?, "
                        "first_missing_utc=? WHERE event_id=?",
                        (last_seen[key], since, event_ids[key]))
                    db.execute("INSERT INTO event_snapshots (event_id, seen_utc, change_type) "
                               "VALUES (?,?,'ended')", (event_ids[key], since))
                    del content[key], missing[key]
                    ended.add(key)
        for key in content:
            db.execute("UPDATE traffic_events SET last_seen_utc=? WHERE event_id=?",
                       (last_seen[key], event_ids[key]))
    for row in store.read_log():
        db.execute("INSERT INTO ingestion_logs (poll_time_utc, endpoint, status, http_status, attempts, "
                   "records_received, record_count, error_message) VALUES (?,?,?,?,?,?,?,?)",
                   (row["poll_time_utc"], row["endpoint"], row["status"], row["http_status"] or None,
                    row["attempts"] or None, row.get("records_received") or None,
                    row["record_count"] or None, row["error"] or None))
    cameras = [r for r in store.read_log() if r["endpoint"] == "cameras" and r["status"] in SUCCESS]
    if cameras:
        for item in (c for c in store.load(cameras[-1]["file"]) if is_highway_401(c.get("Roadway"))):
            db.execute("INSERT OR IGNORE INTO public_cameras VALUES (?,?,?,?,?,?,?,?)",
                       (item["Id"], item.get("Source"), item.get("Roadway"), item.get("Direction"),
                        item.get("Location"), item.get("Latitude"), item.get("Longitude"),
                        classification))
    db.commit()
    return counts
