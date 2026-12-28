"""Tests for the real-data analysis: snapshot, geometry, censoring, coverage and cameras.

All data below is invented test data and labelled SIMULATED.
"""

import csv
import hashlib
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pytest

from src import refresh
from src.analysis import cameras as cam
from src.analysis import geometry, observed
from src.analysis.snapshot import copy_raw
from src.corridor import load_sections
from src.database import create_database
from src.ingestion.loader import replay
from src.ingestion.storage import RawStore

T0 = datetime(2026, 12, 22, 1, 15, tzinfo=timezone.utc)
# An invented line 16 km long, running east-north-east, with one point per interchange.
LINE = [(43.720 + 0.0045 * k, -79.530 + 0.0115 * k * 1.6 / 1.6) for k in (0, 3, 5, 6, 7, 8, 10, 12, 14, 16)]
NAMES = ["Highway 400", "Keele St", "Dufferin St", "Allen Rd", "Bathurst St", "Avenue Rd", "Yonge St",
         "Bayview Ave", "Leslie St", "Highway 404"]


def camera(i, name, lat, lon, direction="Eastbound", enabled=True):
    return {"Id": i, "Source": "SIMULATED", "Roadway": "401", "Direction": direction, "Latitude": lat,
            "Longitude": lon, "Location": f"[SIMULATED] Highway 401 near {name}", "SortOrder": 0,
            "Views": [{"Id": i, "Url": "x", "Status": "Enabled" if enabled else "Disabled", "Description": ""}]}


def corridor_cameras():
    cams = [camera(i, n, lat + 0.0003, lon) for i, (n, (lat, lon)) in enumerate(zip(NAMES, LINE)) if n != "Avenue Rd"]
    cams.append(camera(50, "Bayview Ave", LINE[7][0] - 0.0002, LINE[7][1] + 0.001, "Westbound", enabled=False))
    cams.append(camera(60, "Islington Ave", 43.70, -79.58))  # west of the corridor
    cams.append(camera(61, "Yonge St", None, None))          # missing coordinates
    return cams


def event(i, **extra):
    return {"ID": i, "RoadwayName": "401", "DirectionOfTravel": "Eastbound",
            "Description": "[SIMULATED] collision at Keele Street", "EventType": "accidentsAndIncidents",
            "StartDate": int(T0.timestamp()) - 3600, "IsFullClosure": False, **extra}


def build_raw(path, polls):
    store = RawStore(path)
    store.save_success("cameras", T0, corridor_cameras(), 200, 1, retention="latest")
    for step, records in enumerate(polls):
        now = T0 + timedelta(minutes=5 * step)
        if records is None:
            store.save_failure("events", now, "SIMULATED outage", 503, 4)
        else:
            store.save_success("events", now, records, 200, 1)
    return store


def snapshot_db(store, points=None):
    db = create_database(":memory:")
    replay(db, store, points, "Synthetic engineering data")
    return db


def test_geometry_estimates_and_interpolates():
    points = geometry.estimate(corridor_cameras())
    assert [p.method for p in points].count("interpolated") == 1 and points[5].method == "interpolated"
    assert geometry.check(points) == []
    # Avenue Road is exit 367: one third of the way from Bathurst (366) to Yonge (369)
    assert points[5].latitude == pytest.approx(points[4].latitude + (points[6].latitude - points[4].latitude) / 3, abs=1e-6)


def test_geometry_needs_both_ends():
    assert geometry.estimate([c for c in corridor_cameras() if "404" not in c["Location"]]) is None


def test_chainage_inside_and_beyond_ends():
    line = [(p.latitude, p.longitude) for p in geometry.estimate(corridor_cameras())]
    km, off, section = geometry.chainage(line[3], line)
    assert km == pytest.approx(geometry.line_length(line[:4]), abs=0.01) and off < 0.01 and section in (3, 4)
    assert geometry.chainage((43.70, -79.58), line)[0] < 0


def test_unchanged_polls_add_no_events_and_extend_observation():
    a = event(1)
    store = build_raw(Path(tempfile.mkdtemp()), [[a]] * 12)
    db = snapshot_db(store)
    rows = observed.event_table(db)
    assert len(rows) == 1 and rows[0]["observed_min"] == 55
    assert rows[0]["started_before_collection"] and rows[0]["still_active_at_end"]


def test_censoring_and_durations(tmp_path):
    early, late, gone = event(1), event(2, StartDate=int((T0 + timedelta(minutes=10)).timestamp())), event(3)
    polls = [[early, gone]] + [[early]] * 1 + [[early, late]] * 4 + [[early]] * 3
    db = snapshot_db(build_raw(tmp_path, polls))
    s = observed.summarize(db)
    assert s["unique_incidents"] == 3
    assert s["incident_status"] == {"ended_within_window": 1, "started_before_collection": 2, "still_active": 1}
    row = {r["event_id"]: r for r in observed.event_table(db)}["2"]
    # seen 10:00 to 10:25 (polls 2-5), missing from 10:30: ends at 10:27:30
    assert row["observed_min"] == 17.5 and row["reported_min"] == 17.5
    assert s["observed_duration_min"]["n"] == 1


def test_interrupted_polling_is_measured(tmp_path):
    polls = [[event(1)]] * 3 + [None] * 6 + [[event(1)]] * 3
    s = observed.summarize(snapshot_db(build_raw(tmp_path, polls)))
    c = s["coverage"]
    assert c["good_polls"] == 6 and c["expected_polls"] == 12 and c["gaps"] == 1
    assert c["gap_hours"] == pytest.approx(35 / 60, abs=0.01) and c["status"]["failed"] == 6
    assert s["unique_incidents"] == 1  # an outage does not split one event into two


def test_no_events_and_no_polls(tmp_path):
    s = observed.summarize(snapshot_db(build_raw(tmp_path, [[]] * 3)))
    assert s["unique_events"] == 0 and s["observed_duration_min"]["median"] is None
    assert observed.summarize(create_database(":memory:"))["coverage"]["good_polls"] == 0


def test_rates_withheld_for_small_samples(tmp_path):
    s = observed.summarize(snapshot_db(build_raw(tmp_path, [[event(i) for i in range(5)]] * 2)))
    assert not s["rates_shown"] and "rate_per_mvkt" not in s["by_section"][0]


def test_camera_register():
    cams = corridor_cameras()
    points = geometry.estimate(cams)
    register = {c.asset_id: c for c in cam.build_register(cams, points, load_sections(), {"S2": 3})}
    assert not register["CAM-511-60"].in_corridor
    assert register["CAM-511-61"].in_corridor and register["CAM-511-61"].method == "location text"
    assert register["CAM-511-61"].score is None and register["CAM-511-61"].completeness_pct == 60
    disabled = register["CAM-511-50"]
    assert disabled.in_corridor and disabled.action.startswith("Verify status")
    inside = sorted((c for c in register.values() if c.chainage_km is not None and c.in_corridor), key=lambda c: c.chainage_km)
    assert all(c.score is not None and 0 <= c.score <= 100 for c in inside)
    assert inside[0].nearest_interchange == "Highway 400" and inside[0].scores["interchange"] == 5
    length = geometry.line_length([(p.latitude, p.longitude) for p in points])
    # Gaps telescope: their sum is the corridor length plus the distance between the outer cameras.
    assert sum(c.gap_if_failed_km for c in inside) == pytest.approx(
        length + inside[-1].chainage_km - inside[0].chainage_km, abs=0.01)
    assert not any(hasattr(c, "condition") for c in register.values())


def test_priority_formula():
    assert cam.priority({k: 1 for k in cam.WEIGHTS}) == 0 and cam.priority({k: 5 for k in cam.WEIGHTS}) == 100
    assert cam.band(0.79, cam.GAP_BANDS) == 1 and cam.band(3.2, cam.GAP_BANDS) == 5


def test_snapshot_skips_half_written_line_and_never_changes_raw(tmp_path):
    raw = tmp_path / "raw"
    build_raw(raw, [[event(1)], [event(1)]])
    with open(raw / "poll_log.csv", "a", encoding="utf-8") as handle:
        handle.write("2026-12-22T01:30:00Z,events,sav")  # the collector was mid-write
    before = {p: hashlib.md5(p.read_bytes()).hexdigest() for p in raw.rglob("*") if p.is_file()}
    store, folder, dropped = copy_raw(raw)
    assert dropped == 1 and len(store.read_log()) == 3
    after = {p: hashlib.md5(p.read_bytes()).hexdigest() for p in raw.rglob("*") if p.is_file()}
    assert before == after


def test_refresh_end_to_end(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    build_raw(raw, [[event(1), event(2, Description="[SIMULATED] stall at Leslie Street")]] * 4 + [[event(1)]] * 3)
    monkeypatch.setattr(refresh, "OUT", tmp_path / "out")
    monkeypatch.setattr(refresh, "FIGS", tmp_path / "figs")
    monkeypatch.setattr(refresh, "SNAPSHOT_DB", tmp_path / "snap.db")
    monkeypatch.setattr(geometry, "OUT", tmp_path / "interchanges.csv")
    s = refresh.run(raw, quiet=True)
    assert s["unique_incidents"] == 2 and s["cameras_in_corridor"] == 11 and s["geometry_problems"] == []
    assert {p.name for p in (tmp_path / "figs").glob("*.png")} == {
        "incidents_by_section.png", "incidents_by_hour.png", "active_events_timeline.png", "camera_coverage.png"}
    assert (tmp_path / "out" / "camera_register.csv").read_text(encoding="utf-8-sig").count("CAM-511-") == 12


def test_csv_writer_keeps_columns_missing_from_first_row(tmp_path):
    """Cameras outside the corridor have no score columns; the CSV must still hold them."""
    from src.refresh import write_csv
    path = tmp_path / "x.csv"
    write_csv(path, [{"id": 1}, {"id": 2, "score_exposure": 4}])
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    assert rows[1]["score_exposure"] == "4" and rows[0]["score_exposure"] == ""


def test_snapshot_reads_windows_style_paths(tmp_path):
    from src.analysis.snapshot import copy_raw, portable
    assert portable("events\\2026-12-23\\a.json.gz") == "events/2026-12-23/a.json.gz"
    raw = tmp_path / "raw"
    (raw / "events" / "d").mkdir(parents=True)
    import gzip
    (raw / "events" / "d" / "a.json.gz").write_bytes(gzip.compress(b"[]"))
    (raw / "poll_log.csv").write_text(
        "poll_time_utc,endpoint,status,http_status,attempts,record_count,records_received,sha256,file,error\n"
        "2026-12-23T01:00:00Z,events,saved,200,1,0,0,x,events\\d\\a.json.gz,\n", encoding="utf-8")
    store, folder, dropped = copy_raw(raw)
    assert dropped == 0 and store.load(store.read_log()[0]["file"]) == []


def test_point_exactly_at_interchange_goes_to_section_ending_there():
    line = [(43.70, -79.50), (43.70, -79.49), (43.70, -79.48)]
    km, off, section = geometry.chainage(line[1], line)
    assert section == 1 and off < 1e-9
