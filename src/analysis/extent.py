"""Relocate records by their full extent (the 511 EncodedPolyline), not just their single point.

Why: in the Dec 22 data, construction project 263034 had its point at the Highway 400 end of the corridor,
but its line ran west toward Highway 427, outside the corridor. Project 396 had its point at the Highway 404
end, but its line ran west through the corridor (Avenue Road to Warden Avenue). A point alone counted the
first and missed the second.

Rule (analysis only; the collector's loader is not changed):
- A record with a polyline is in the corridor if at least MIN_OVERLAP_KM, or at least half, of the
  line lies within MAX_OFFSET_KM of the corridor line and between its ends. (A 0.21 km overlap at
  the corridor end, as for 263034, is within the uncertainty of the estimated interchange point.)
  Its section is the one holding the most of that overlap; every section crossed by SPAN_KM or more
  is listed, and section counts include the record once in each of them.
- A record without a polyline keeps its point-based location.
"""

from __future__ import annotations

import json
import sqlite3

from src.analysis import geometry

MIN_OVERLAP_KM = 0.5      # or at least MIN_SHARE of the line, for short ramp closures
MIN_SHARE = 0.5
SPAN_KM = 0.2             # a section is listed as crossed if it holds this much of the line
MAX_OFFSET_KM = 0.6
STEP_KM = 0.05
CODES = {"Eastbound": "EB", "Westbound": "WB"}


def decode_polyline(text: str) -> list[tuple[float, float]]:
    """Google encoded polyline (precision 5) to (lat, lon) points."""
    points, index, lat, lon = [], 0, 0, 0
    while index < len(text):
        values = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(text[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            values.append(~(result >> 1) if result & 1 else result >> 1)
        lat += values[0]
        lon += values[1]
        points.append((lat / 1e5, lon / 1e5))
    return points


def overlap(polyline: list[tuple[float, float]], line: list[tuple[float, float]]) -> dict[int, float]:
    """Km of the polyline inside the corridor, by section number."""
    length = geometry.line_length(line)
    by_section: dict[int, float] = {}
    for a, b in zip(polyline, polyline[1:]):
        piece = geometry.distance_km(a, b)
        steps = max(1, int(piece / STEP_KM))
        for k in range(steps):  # test the midpoint of each short step
            f = (k + 0.5) / steps
            p = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
            km, off, section = geometry.chainage(p, line)
            if off <= MAX_OFFSET_KM and 0 <= km <= length:
                by_section[section] = by_section.get(section, 0.0) + piece / steps
    return by_section


def apply(db: sqlite3.Connection, line: list[tuple[float, float]]) -> dict[str, int]:
    """Update section_id (and record extent_method) in the analysis snapshot only. Returns counts of changes."""
    columns = {r[1] for r in db.execute("PRAGMA table_info(traffic_events)")}
    for name, kind in (("corridor_extent_km", "REAL"), ("sections_spanned", "TEXT"), ("point_section_id", "TEXT"), ("extent_method", "TEXT")):
        if name not in columns:
            db.execute(f"ALTER TABLE traffic_events ADD COLUMN {name} {kind}")
    counts = {"checked": 0, "added": 0, "removed": 0, "moved": 0, "no_polyline": 0}
    latest = db.execute("""SELECT s.event_id, s.raw_json FROM event_snapshots s
                           JOIN (SELECT event_id, MAX(snapshot_id) AS last FROM event_snapshots
                                 WHERE raw_json IS NOT NULL GROUP BY event_id) m
                           ON s.snapshot_id = m.last""").fetchall()
    for event_id, raw in latest:
        record = json.loads(raw)
        old = db.execute("SELECT section_id FROM traffic_events WHERE event_id=?", (event_id,)).fetchone()[0]
        text = record.get("EncodedPolyline")
        if not text:
            counts["no_polyline"] += 1
            db.execute("UPDATE traffic_events SET point_section_id=? WHERE event_id=?", (old, event_id))
            continue
        counts["checked"] += 1
        try:
            by_section = overlap(decode_polyline(text), line)
        except (IndexError, ValueError):
            counts["no_polyline"] += 1
            continue
        polyline = decode_polyline(text)
        line_km = sum(geometry.distance_km(a, b) for a, b in zip(polyline, polyline[1:]))
        total = sum(by_section.values())
        if total >= MIN_OVERLAP_KM or (line_km and total >= MIN_SHARE * line_km and total >= 0.05):
            main = max(by_section, key=by_section.get)
            new = f"S{main}"
            spanned = ",".join(f"S{s}" for s in sorted(by_section) if by_section[s] >= SPAN_KM or s == main)
        else:
            new, spanned = None, ""
        code = CODES.get(record.get("DirectionOfTravel"))
        db.execute("""UPDATE traffic_events SET section_id=?, segment_id=?, extent_method=?,
                      corridor_extent_km=?, sections_spanned=?, point_section_id=? WHERE event_id=?""",
                   (new, f"{new}-{code}" if new and code else None, "polyline", round(total, 2), spanned, old, event_id))
        if old is None and new:
            counts["added"] += 1
        elif old and new is None:
            counts["removed"] += 1
        elif old != new:
            counts["moved"] += 1
    db.commit()
    return counts
