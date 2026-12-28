"""Database, loader, location, traffic, incident and alert tests."""

import math
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from src.analytics import alerts, incidents, traffic
from src.database import add_indexes, create_database
from src.ingestion.loader import replay, unix_to_utc
from src.ingestion.locate import from_coordinates, from_description, is_highway_401, locate
from src.ingestion.storage import RawStore
from src.synthetic import HOURLY_PERCENT, generate_measurements, occupancy_percent, simulate_polls

T0 = datetime(2026, 12, 1, 5, tzinfo=timezone.utc)
SIM = "Synthetic engineering data"


@pytest.fixture
def db():
    connection = create_database(":memory:")
    yield connection
    connection.close()


def event(identifier=1, **changes):
    record = {"ID": identifier, "RoadwayName": "401", "DirectionOfTravel": "Eastbound",
              "Description": "Collision at Keele Street", "EventType": "accidentsAndIncidents",
              "StartDate": int(T0.timestamp()), "IsFullClosure": False}
    return {**record, **changes}


def run_polls(db, tmp_path, *polls):
    """Each poll is a list of records, or None for a failure. Five minutes apart."""
    store = RawStore(tmp_path)
    for step, records in enumerate(polls):
        now = T0 + timedelta(minutes=5 * step)
        if records is None:
            store.save_failure("events", now, "down", 503, 4)
        else:
            store.save_success("events", now, records, 200, 1)
    counts = replay(db, store, None, SIM)
    return counts, {row["external_event_id"]: row for row in db.execute("SELECT * FROM traffic_events")}


def test_reference_rows_and_foreign_keys(db):
    assert db.execute("SELECT COUNT(*) FROM corridor_sections").fetchone()[0] == 9
    assert db.execute("SELECT COUNT(*) FROM highway_segments").fetchone()[0] == 18
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO highway_segments (segment_id, section_id, direction) "
                   "VALUES ('X','S99','Eastbound')")


def test_measurements_must_be_labelled_synthetic(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO traffic_measurements (segment_id, timestamp_utc, average_speed_kmh, "
                   "volume_vph, occupancy_pct, data_classification) "
                   "VALUES ('S1-EB','x',50,1,1,'Official public data')")


def test_public_cameras_hold_no_condition_or_cost(db):
    columns = {row[1] for row in db.execute("PRAGMA table_info(public_cameras)")}
    assert not columns & {"condition_score", "criticality", "replacement_cost", "install_year"}


def test_event_closes_after_two_misses(db, tmp_path):
    other = event(2)
    _, rows = run_polls(db, tmp_path, [event(), other], [event(), other], [other], [other])
    assert rows["1"]["event_status"] == "ended" and rows["2"]["event_status"] == "active"
    assert rows["1"]["last_seen_utc"] == "2026-12-01T05:05:00Z"
    assert rows["1"]["first_missing_utc"] == "2026-12-01T05:10:00Z"


def test_one_miss_failure_or_empty_poll_does_not_close(db, tmp_path):
    other = event(2)
    _, rows = run_polls(db, tmp_path, [event(), other], [other], [event(), other], None, None, [],
                        [event(), other])
    assert rows["1"]["event_status"] == "active"


def test_returning_event_reopens_without_duplicate(db, tmp_path):
    other = event(2)
    _, rows = run_polls(db, tmp_path, [event(), other], [other], [other], [event(), other])
    assert len(rows) == 2 and rows["1"]["event_status"] == "active"
    assert rows["1"]["first_seen_utc"] == "2026-12-01T05:00:00Z"


def test_changes_create_snapshots_and_bad_records_are_counted(db, tmp_path):
    counts, rows = run_polls(db, tmp_path, [event(), {"Description": "no ID"}],
                             [event(LanesAffected="2 lanes")], [event(LanesAffected="2 lanes")])
    assert counts["skipped_records"] == 1 and rows["1"]["lanes_affected"] == "2 lanes"
    assert db.execute("SELECT COUNT(*) FROM event_snapshots").fetchone()[0] == 2


@pytest.mark.parametrize("value", [None, "", "x", 0, -5, 10**30])
def test_bad_timestamps_become_none(value):
    assert unix_to_utc(value) is None


@pytest.mark.parametrize("text,direction,expected", [
    ("at Keele Street", "Eastbound", "S2"), ("at Keele Street", "Westbound", "S1"),
    ("between Bayview Avenue and Leslie Street", "Both Directions", "S8"),
    ("from Leslie St to Bayview Ave", "Westbound", "S8"),
    ("at Highway 404", "Eastbound", None), ("at HWY 400", "Westbound", None),
    ("at Avenue Rd", "Eastbound", "S6"), ("at Park Avenue", "Eastbound", None),
    (None, "Eastbound", None)])
def test_location_from_description(text, direction, expected):
    assert from_description(text, direction) == expected


def test_location_from_coordinates():
    points = [(43.7 + 0.005 * i, -79.5 + 0.02 * i) for i in range(10)]  # invented line
    middle = ((points[3][0] + points[4][0]) / 2, (points[3][1] + points[4][1]) / 2)
    assert from_coordinates(*middle, points) == "S4"
    assert from_coordinates(middle[0] + 0.05, middle[1], points) is None
    assert from_coordinates(points[0][0], points[0][1] - 0.005, points) is None
    assert locate(event(Latitude=middle[0], Longitude=middle[1]), points) == ("S4", "coordinates")


def test_roadway_filter():
    assert is_highway_401("HWY 401") and not is_highway_401("4010") and not is_highway_401(None)
    assert locate(event(RoadwayName="400"), None) == (None, "none")


def test_traffic_relationships():
    assert traffic.density(2000, 50) == 40
    assert traffic.travel_time_index(50) == 2
    # Equal volumes at 100 and 50 km/h: 2 km in 0.01 + 0.02 h = 66.7, not 75.
    assert traffic.space_mean_speed([(1, 100), (1, 50)]) == pytest.approx(66.67, abs=0.01)
    assert occupancy_percent(2000, 50, 1) == 30
    for bad in (lambda: traffic.density(1, 0), lambda: traffic.travel_time_index(0),
                lambda: traffic.space_mean_speed([])):
        with pytest.raises(ValueError):
            bad()


def test_generated_traffic_is_reproducible_and_keeps_daily_volume(db):
    assert sum(HOURLY_PERCENT) == pytest.approx(100)
    start = datetime(2026, 9, 1, 4, tzinfo=timezone.utc)  # Tuesday, midnight in Toronto
    assert generate_measurements(db, start, days=1) == 18 * 96
    second = create_database(":memory:")
    generate_measurements(second, start, days=1)
    query = "SELECT segment_id, volume_vph, average_speed_kmh FROM traffic_measurements"
    assert [tuple(r) for r in db.execute(query)] == [tuple(r) for r in second.execute(query)]
    daily = db.execute("SELECT SUM(volume_vph)/4 FROM traffic_measurements m JOIN highway_segments "
                       "USING (segment_id) WHERE section_id='S1'").fetchone()[0]
    assert daily == pytest.approx(416_100, rel=0.02)


def test_rate_hand_calculation():
    # 10 events, 100,000 vehicles a day, 2 km, 5 days = 1,000,000 vehicle-km
    assert incidents.rate_per_million_vkt(10, 100_000, 2, 5) == 10
    with pytest.raises(ValueError):
        incidents.rate_per_million_vkt(1, 100_000, 2, 0)


def test_poisson_interval_against_published_exact_values():
    low, high = incidents.poisson_interval(10)  # exact: 4.80 to 18.39
    assert low == pytest.approx(4.80, abs=0.05) and high == pytest.approx(18.39, abs=0.05)
    assert incidents.poisson_interval(0)[0] == 0


def test_simulated_history_recovers_true_durations(db, tmp_path):
    store = RawStore(tmp_path)
    truth = simulate_polls(store, T0, days=7)
    replay(db, store, None, SIM)
    summary = incidents.durations(db)
    errors = [value - truth[key] for key, value in summary["values"]]
    assert len(errors) > 50
    assert abs(sum(errors) / len(errors)) < 0.5 and max(map(abs, errors)) <= 2.6
    assert incidents.observed_days(db) == pytest.approx(7 - 3 / 24, abs=0.02)  # 3-hour outage
    counted = sum(row["events"] for row in incidents.section_rates(db))
    assert counted == db.execute("SELECT COUNT(*) FROM traffic_events WHERE "
                                 "event_type='accidentsAndIncidents'").fetchone()[0]


def test_durations_exclude_vague_active_and_no_start(db, tmp_path):
    gap = [None] * 8
    keep = event(9, EventType="roadwork")
    run_polls(db, tmp_path, [event(1), event(2, StartDate=None), event(3), keep],
              [event(1), event(3), keep], [event(1), event(3), keep], *gap,
              [event(3), keep], [event(3), keep])
    summary = incidents.durations(db)
    assert (summary["used"], summary["still_active"], summary["excluded_vague_end"],
            summary["excluded_no_start"]) == (0, 1, 1, 1)


def test_alert_rules(db, tmp_path):
    records = [event(i) for i in (1, 2, 3)] + [
        event(4, IsFullClosure=True, Description="at Yonge Street", EventType="closures")]
    run_polls(db, tmp_path, records)
    assert alerts.create_event_alerts(db, T0 + timedelta(minutes=10)) == 2
    assert {r[0] for r in db.execute("SELECT category FROM alerts")} == {"Full closure", "Multiple events"}
    db.execute("DELETE FROM alerts")
    assert alerts.create_event_alerts(db, T0 + timedelta(hours=3)) == 5


def test_index_is_used(db):
    add_indexes(db)
    plan = db.execute("EXPLAIN QUERY PLAN SELECT * FROM traffic_measurements WHERE "
                      "segment_id='S1-EB' AND timestamp_utc>'2026'").fetchone()[3]
    assert "ix_measurements_segment_time" in plan


def test_congestion_bands():
    assert [traffic.congestion_level(x) for x in (1, 1.2, 1.6, 2)] == [
        "Free", "Moderate", "Heavy", "Severe"]
    assert not math.isnan(traffic.travel_time_index(47))
