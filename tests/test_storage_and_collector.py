"""Storage, scheduling, configuration and offline pipeline tests."""

import json
import shutil
from datetime import datetime, timedelta, timezone

import pytest

from src import config
from src.config import PROJECT_ROOT, ConfigError, Endpoint, load_settings
from src.ingestion import collector
from src.ingestion.client import FetchError, FetchResult, OfflineClient
from src.ingestion.storage import RawStore, to_iso

T0 = datetime(2026, 12, 17, 18, 0, tzinfo=timezone.utc)


def save(store, minutes, records, endpoint="events"):
    return store.save_success(endpoint, T0 + timedelta(minutes=minutes), records, 200, 1)


def test_round_trip_and_duplicate_detection(tmp_path):
    store = RawStore(tmp_path)
    first = save(store, 0, [{"ID": 1, "Comment": "Québec"}])
    same = save(store, 5, [{"Comment": "Québec", "ID": 1}])  # only key order differs
    changed = save(store, 10, [{"ID": 1, "Comment": "cleared"}])
    assert [first.status, same.status, changed.status] == ["saved", "unchanged", "saved"]
    assert same.file == first.file
    assert store.load(first.file) == [{"ID": 1, "Comment": "Québec"}]
    assert len(list(tmp_path.rglob("*.gz"))) == 2 and not list(tmp_path.rglob("*.tmp"))


def test_duplicate_detection_survives_restart(tmp_path):
    save(RawStore(tmp_path), 0, [{"ID": 1}])
    assert save(RawStore(tmp_path), 5, [{"ID": 1}]).status == "unchanged"


def test_empty_and_failed_polls_are_distinct(tmp_path):
    store = RawStore(tmp_path)
    assert save(store, 0, []).status == "empty"
    assert save(store, 5, []).status == "empty"
    store.save_failure("events", T0, "HTTP 503\nline two", 503, 4)
    last = store.read_log()[-1]
    assert (last["status"], last["http_status"], last["error"]) == (
        "failed", "503", "HTTP 503 line two")


def test_timestamps_are_normalized_to_utc():
    toronto = timezone(timedelta(hours=-5))
    assert to_iso(datetime(2026, 12, 17, 13, 0, tzinfo=toronto)) == "2026-12-17T18:00:00Z"
    with pytest.raises(ValueError):
        to_iso(datetime(2026, 12, 17))


def test_gaps():
    times = [T0 + timedelta(minutes=m) for m in (0, 5, 15, 60, 65)]
    assert collector.find_gaps(times, 300) == [(times[2], times[3])]


class FlakyClient:
    """Fails for events, works for everything else."""

    def __init__(self):
        self.calls = []

    def fetch(self, endpoint):
        self.calls.append(endpoint.name)
        if endpoint.name == "events":
            raise FetchError("HTTP 503", 503, 4)
        return FetchResult([{"Id": 1}], 200, 1)


def make_settings(tmp_path, *endpoints):
    base = load_settings()
    return config.Settings(**{**base.__dict__, "raw_dir": tmp_path, "endpoints": endpoints})


def test_schedule_respects_intervals_and_survives_failures(tmp_path):
    now = [0.0]
    settings = make_settings(
        tmp_path, Endpoint("events", "a", 300), Endpoint("alerts", "b", 900))
    client, store = FlakyClient(), RawStore(tmp_path)
    collector.run_forever(client, store, settings, clock=lambda: now[0],
                          sleep=lambda s: now.__setitem__(0, now[0] + s), max_polls=6)
    assert client.calls.count("events") == 4 and client.calls.count("alerts") == 2
    assert now[0] == 900
    assert {row["status"] for row in store.read_log() if row["endpoint"] == "events"} == {"failed"}


def test_no_catching_up_after_sleep(tmp_path):
    now, waits = [0.0], []

    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds if len(waits) > 1 else 10_000  # the computer slept

    settings = make_settings(tmp_path, Endpoint("alerts", "b", 300))
    collector.run_forever(FlakyClient(), RawStore(tmp_path), settings,
                          clock=lambda: now[0], sleep=sleep, max_polls=4)
    assert waits == [300, 300, 300]


def test_settings_match_documented_paths_and_limit(tmp_path):
    paths = {item.name: item.path for item in load_settings().endpoints}
    assert paths["events"] == "v2/get/event"
    assert paths["road_conditions"] == "v3/get/roadconditions"
    text = (PROJECT_ROOT / "config" / "settings.toml").read_text()
    bad = tmp_path / "bad.toml"
    bad.write_text(text.replace("max_calls = 8", "max_calls = 11"))
    with pytest.raises(ConfigError, match="limit"):
        load_settings(bad)


def test_missing_key_gives_clear_message(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda path: None)
    monkeypatch.delenv(config.KEY_VARIABLE, raising=False)
    with pytest.raises(ConfigError, match="Copy .env.example"):
        config.load_api_key()


def test_samples_match_documented_fields_and_are_labelled():
    client = OfflineClient(PROJECT_ROOT / "data" / "sample")
    for endpoint in load_settings().endpoints:
        records = client.fetch(endpoint).records
        assert records
        for record in records:
            assert set(record) == collector.DOCUMENTED_FIELDS[endpoint.name]
            assert "SIMULATED" in json.dumps(record)


def test_offline_pipeline_end_to_end(tmp_path, monkeypatch, capsys):
    real = load_settings()
    (tmp_path / "data").mkdir()
    shutil.copytree(PROJECT_ROOT / "data" / "sample", tmp_path / "data" / "sample")
    monkeypatch.setattr(collector, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(collector, "load_settings", lambda: real)
    assert collector.main(["once", "--offline"]) == 0
    assert collector.main(["once", "--offline"]) == 0
    assert collector.main(["status", "--offline"]) == 0
    rows = RawStore(tmp_path / "data" / "demo_raw").read_log()
    assert [row["status"] for row in rows] == ["saved"] * 5 + ["unchanged"] * 5
    assert "events: 2 good polls out of 2" in capsys.readouterr().out


def test_second_collector_is_refused():
    lock = collector.acquire_lock()
    try:
        with pytest.raises(ConfigError, match="already running"):
            collector.acquire_lock()
    finally:
        lock.close()
