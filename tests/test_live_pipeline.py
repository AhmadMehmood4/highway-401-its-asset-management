"""Tests for the live pipeline: filtering, retention, change tracking and key safety."""

import logging
from datetime import datetime, timedelta, timezone

import pytest

from src import config
from src.config import Endpoint, load_settings
from src.database import connect
from src.ingestion import collector
from src.ingestion.client import FetchError, FetchResult
from src.ingestion.live import refresh_database
from src.ingestion.storage import COLUMNS, RawStore

T0 = datetime(2026, 12, 20, 13, 0, tzinfo=timezone.utc)
KEY = "abc123-test-key"


def event(i, road="401", **extra):
    return {"ID": i, "RoadwayName": road, "DirectionOfTravel": "Eastbound",
            "Description": "Collision at Keele Street", "EventType": "accidentsAndIncidents",
            "StartDate": int(T0.timestamp()) - 600, "Reported": int(T0.timestamp()) - 300,
            "IsFullClosure": False, **extra}


class Scripted:
    """Returns each scripted response in turn. None means a failure."""

    def __init__(self, *responses):
        self.responses = list(responses)

    def fetch(self, endpoint):
        records = self.responses.pop(0)
        if records is None:
            raise FetchError("HTTP 503", 503, 4)
        return FetchResult(records, 200, 1)


def run(tmp_path, endpoint, *responses):
    store, client = RawStore(tmp_path), Scripted(*responses)
    for step in range(len(responses)):
        collector.poll(client, store, endpoint, now=lambda s=step: T0 + timedelta(minutes=5 * s))
    return store


EVENTS = Endpoint("events", "v2/get/event", 300, "401", "history")


@pytest.mark.parametrize("name,kept", [("401", True), ("HWY 401", True), ("Highway 401 Express", True),
                                       ("4010", False), ("400", False), ("", False), (None, False)])
def test_roadway_filter(name, kept):
    assert collector.keep({"RoadwayName": name}, "401") is kept
    assert collector.keep({"Roadway": name}, "401") is kept
    assert collector.keep({"RoadwayName": name}, None)


def test_only_highway_401_is_stored_and_both_counts_logged(tmp_path):
    store = run(tmp_path, EVENTS, [event(1), event(2, road="400"), event(3, road="QEW")])
    row = store.read_log()[0]
    assert (row["records_received"], row["record_count"]) == ("3", "1")
    assert [r["ID"] for r in store.load(row["file"])] == [1]


def test_no_401_events_is_a_good_poll_but_api_empty_is_not(tmp_path):
    store = run(tmp_path, EVENTS, [event(2, road="400")], [])
    assert [r["status"] for r in store.read_log()] == ["saved", "empty"]


def test_latest_retention_keeps_one_file(tmp_path):
    cameras = Endpoint("cameras", "v2/get/cameras", 60, "401", "latest")
    store = run(tmp_path, cameras, [{"Id": 1, "Roadway": "401"}], [{"Id": 2, "Roadway": "401"}],
                [{"Id": 2, "Roadway": "401"}])
    assert [p.name for p in tmp_path.rglob("*.gz")] == ["latest.json.gz"]
    assert store.load("cameras/latest.json.gz") == [{"Id": 2, "Roadway": "401"}]
    assert [r["status"] for r in store.read_log()] == ["saved", "saved", "unchanged"]


def test_settings_retention_matches_confirmed_permission():
    by_name = {e.name: e for e in load_settings().endpoints}
    assert by_name["events"].retention == by_name["construction"].retention == "history"
    assert {by_name[n].retention for n in ("cameras", "road_conditions", "alerts")} == {"latest"}
    assert by_name["events"].roadway == "401" and by_name["alerts"].roadway is None


def test_old_log_format_is_set_aside(tmp_path):
    (tmp_path / "poll_log.csv").write_text("poll_time_utc,endpoint,status\nx,events,saved\n")
    store = RawStore(tmp_path)
    assert (tmp_path / "poll_log_old_format.csv").exists() and store.read_log() == []
    store.save_failure("events", T0, "down", 503, 4)
    assert (tmp_path / "poll_log.csv").read_text().splitlines()[0] == ",".join(COLUMNS)


def test_live_database_tracks_times_and_changes(tmp_path):
    other = event(9, Description="Roadwork at Yonge Street", EventType="roadwork")
    store = run(tmp_path / "raw", EVENTS,
                [event(1), other], [event(1, LanesAffected="2 lanes"), other], None,
                [other], [other], [event(1, LanesAffected="2 lanes"), other])
    target = tmp_path / "live.db"
    summary = refresh_database(store, target)
    assert "2 Highway 401 events" in summary and not list(tmp_path.glob("*_building.db"))
    db = connect(target)
    row = db.execute("SELECT * FROM traffic_events WHERE external_event_id='1'").fetchone()
    assert row["reported_utc"] == "2026-12-20T12:55:00Z" and row["start_utc"] == "2026-12-20T12:50:00Z"
    assert row["first_seen_utc"] == "2026-12-20T13:00:00Z" and row["event_status"] == "active"
    assert row["section_id"] == "S2" and row["location_method"] == "description"
    changes = db.execute("SELECT change_type, changed_fields, seen_utc FROM event_snapshots s JOIN "
                         "traffic_events USING (event_id) WHERE external_event_id='1' ORDER BY snapshot_id").fetchall()
    assert [tuple(c) for c in changes] == [
        ("new", None, "2026-12-20T13:00:00Z"), ("changed", "LanesAffected", "2026-12-20T13:05:00Z"),
        ("ended", None, "2026-12-20T13:15:00Z"), ("reopened", None, "2026-12-20T13:25:00Z")]
    logs = db.execute("SELECT status, COUNT(*) FROM ingestion_logs GROUP BY status").fetchall()
    assert dict(map(tuple, logs)) == {"saved": 4, "failed": 1, "unchanged": 1}
    assert db.execute("SELECT COUNT(*) FROM corridor_events").fetchone()[0] == 2


def test_collector_refreshes_database_during_run(tmp_path, monkeypatch):
    settings = load_settings()
    settings = config.Settings(**{**settings.__dict__, "raw_dir": tmp_path / "raw",
                                  "live_database": tmp_path / "live.db", "endpoints": (EVENTS,)})
    calls = []
    collector.run_forever(Scripted([event(1)], [event(1)]), RawStore(settings.raw_dir), settings,
                          clock=lambda: 0.0, sleep=lambda s: None, max_polls=2,
                          after_poll=lambda record: calls.append(record.status))
    assert calls == ["saved", "unchanged"]


def test_key_is_not_logged_by_requests(tmp_path, caplog, monkeypatch):
    monkeypatch.setenv(config.KEY_VARIABLE, KEY)
    monkeypatch.setattr(collector, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(collector, "load_settings", lambda: config.Settings(
        **{**load_settings().__dict__, "base_url": "http://127.0.0.1:1/api", "max_attempts": 1,
           "raw_dir": tmp_path / "raw", "endpoints": (EVENTS,)}))
    with caplog.at_level(logging.DEBUG):
        collector.main(["check"])
    assert KEY not in caplog.text
    report = (tmp_path / "outputs" / "api_check.txt").read_text()
    assert "events: FAILED" in report and KEY not in report


def test_secret_scan(tmp_path):
    (tmp_path / ".env").write_text(f"ONTARIO_511_API_KEY={KEY}\n")
    (tmp_path / "notes.md").write_text("nothing here")
    assert collector.find_key_in_files(KEY, tmp_path) == []
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "oops.py").write_text(f"KEY = '{KEY}'")
    assert collector.find_key_in_files(KEY, tmp_path) == ["src/oops.py"]


def test_key_loading_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv(config.KEY_VARIABLE, raising=False)
    (tmp_path / ".env.txt").write_text(f"ONTARIO_511_API_KEY={KEY}\n")
    with pytest.raises(config.ConfigError, match="Rename it to .env"):
        config.load_api_key()
    (tmp_path / ".env.txt").unlink()
    (tmp_path / ".env").write_text("ONTARIO_511_API_KEY=paste-your-key-here\n")
    with pytest.raises(config.ConfigError):
        config.load_api_key()
    (tmp_path / ".env").write_text(f'ONTARIO_511_API_KEY="{KEY}"\n')
    monkeypatch.delenv(config.KEY_VARIABLE, raising=False)
    assert config.load_api_key() == KEY


def test_gitignore_blocks_secrets_and_data():
    text = (config.PROJECT_ROOT / ".gitignore").read_text().splitlines()
    for pattern in (".env", ".env.*", "!.env.example", "data/raw/*", "database/*.db", "collector.log"):
        assert pattern in text or pattern.replace("collector.log", "*.log") in text
