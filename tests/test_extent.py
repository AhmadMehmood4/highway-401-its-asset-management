"""Polyline relocation tests."""

import json
import sqlite3

import pytest

from src.analysis import extent, geometry

LINE = [(43.70, -79.50 + 0.02 * i) for i in range(10)]  # straight east-west line, about 14.5 km


def encode(points):
    """Encoder used only to build test inputs."""
    out, plat, plon = [], 0, 0
    for lat, lon in points:
        for value, prev in ((round(lat * 1e5), plat), (round(lon * 1e5), plon)):
            d = value - prev
            d = ~(d << 1) if d < 0 else d << 1
            while d >= 0x20:
                out.append(chr((0x20 | (d & 0x1F)) + 63))
                d >>= 5
            out.append(chr(d + 63))
        plat, plon = round(lat * 1e5), round(lon * 1e5)
    return "".join(out)


def test_decode_matches_google_reference_example():
    pts = extent.decode_polyline("_p~iF~ps|U_ulLnnqC_mqNvxq`@")
    assert pts == [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]


def test_overlap_by_section():
    inside = [(43.70, -79.47), (43.70, -79.43)]   # about 3.2 km, crossing sections 2, 3 and 4
    by = extent.overlap(inside, LINE)
    assert sum(by.values()) == pytest.approx(geometry.line_length(inside), rel=0.02)
    assert set(by) == {2, 3, 4}
    outside_west = [(43.70, -79.502), (43.70, -79.56)]
    assert sum(extent.overlap(outside_west, LINE).values()) < 0.2


def _db(records):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE traffic_events (event_id INTEGER PRIMARY KEY, section_id TEXT, segment_id TEXT, location_method TEXT)")
    db.execute("CREATE TABLE event_snapshots (snapshot_id INTEGER PRIMARY KEY, event_id INTEGER, raw_json TEXT)")
    for i, (section, record) in enumerate(records, 1):
        db.execute("INSERT INTO traffic_events VALUES (?,?,NULL,'coordinates')", (i, section))
        db.execute("INSERT INTO event_snapshots (event_id, raw_json) VALUES (?,?)", (i, json.dumps(record)))
    return db


def test_apply_adds_misses_and_removes_end_touchers():
    long_inside = {"DirectionOfTravel": "Eastbound", "EncodedPolyline": encode([(43.70, -79.52), (43.70, -79.35)])}
    end_touch = {"DirectionOfTravel": "N/A", "EncodedPolyline": encode([(43.70, -79.498), (43.70, -79.56)])}
    ramp = {"DirectionOfTravel": "Westbound", "EncodedPolyline": encode([(43.7002, -79.4410), (43.7006, -79.4380)])}
    no_line = {"DirectionOfTravel": "Eastbound"}
    db = _db([(None, long_inside), ("S1", end_touch), (None, ramp), ("S4", no_line)])
    counts = extent.apply(db, LINE)
    rows = {r[0]: r[1:] for r in db.execute("SELECT event_id, section_id, sections_spanned FROM traffic_events")}
    assert rows[1][0] is not None and rows[1][1].count("S") >= 8   # point missed it, extent finds it
    assert rows[2][0] is None                                       # 0.1 to 0.2 km at the end: removed
    assert rows[3][0] == "S4"                                       # short ramp fully inside: kept
    assert rows[4][0] == "S4"                                       # no polyline: point location kept
    assert counts["added"] == 2 and counts["removed"] == 1 and counts["no_polyline"] == 1


def test_schedule_status():
    from datetime import datetime, timezone
    from src.analysis.observed import schedule_status
    first = datetime(2026, 12, 23, 1, tzinfo=timezone.utc)
    last = datetime(2026, 12, 23, 3, tzinfo=timezone.utc)
    assert schedule_status("2026-12-30T04:00:00Z", None, first, last) == "Scheduled after window"
    assert schedule_status("2022-04-04T04:00:00Z", "2026-11-30T05:00:00Z", first, last) == "Past planned end, still listed"
    assert schedule_status("2005-07-11T04:00:00Z", "2029-10-05T04:00:00Z", first, last) == "Start date implausible"
    assert schedule_status("2026-12-22T04:00:00Z", "2026-12-24T10:00:00Z", first, last) == "Within stated dates"
