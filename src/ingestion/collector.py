"""Command line collector for Ontario 511.

    python -m src.ingestion.collector check    test the key and compare fields
    python -m src.ingestion.collector once     poll every endpoint once
    python -m src.ingestion.collector run      keep polling until Ctrl+C
    python -m src.ingestion.collector status   show coverage, gaps and disk use
    python -m src.ingestion.collector secrets  check that the key is not in any project file

Add --offline to use the sample files instead of the live API.
"""

from __future__ import annotations

import argparse
import logging
import re
import socket
import sys
import time
from collections.abc import Callable
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Protocol

from src.config import (
    PROJECT_ROOT, ConfigError, Endpoint, Settings, load_api_key, load_settings,
)
from src.ingestion.client import FetchError, FetchResult, OfflineClient, Ontario511Client
from src.ingestion.live import refresh_database
from src.ingestion.storage import SUCCESS, PollRecord, RawStore

log = logging.getLogger(__name__)

# Fields listed on the endpoint pages at 511on.ca/developers/doc, December 17, 2026.
DOCUMENTED_FIELDS = {
    "events": {
        "ID", "SourceId", "Organization", "RoadwayName", "DirectionOfTravel",
        "Description", "Reported", "LastUpdated", "StartDate", "PlannedEndDate",
        "LanesAffected", "Latitude", "Longitude", "LatitudeSecondary",
        "LongitudeSecondary", "EventType", "EventSubType", "IsFullClosure",
        "Severity", "Comment", "EncodedPolyline", "Restrictions", "Recurrence",
        "RecurrenceSchedules", "LinkId", "Impact",
    },
    "construction": {
        "ID", "SourceId", "Organization", "RoadwayName", "DirectionOfTravel",
        "Description", "Reported", "LastUpdated", "StartDate", "PlannedEndDate",
        "LanesAffected", "Latitude", "Longitude", "LatitudeSecondary",
        "LongitudeSecondary", "EventType", "IsFullClosure", "Comment",
        "EncodedPolyline", "Recurrence", "RecurrenceSchedules", "LinkId",
    },
    "road_conditions": {
        "LocationDescription", "Condition", "Visibility", "Drifting", "Region",
        "RoadwayName", "EncodedPolyline", "LastUpdated",
    },
    "alerts": {
        "Id", "Message", "Notes", "StartTime", "EndTime", "LastUpdated",
        "Regions", "HighImportance", "SendNotification",
    },
    "cameras": {
        "Id", "Source", "SourceId", "Roadway", "Direction", "Latitude",
        "Longitude", "Location", "SortOrder", "Views",
    },
}

# An empty list is normal here. For events it is suspicious, so it counts as a gap.
EMPTY_IS_NORMAL = {"alerts", "road_conditions"}

LOCK_PORT = 49517  # arbitrary local port, used only to stop a second copy


class Client(Protocol):
    """Anything that can fetch an endpoint."""

    def fetch(self, endpoint: Endpoint) -> FetchResult: ...


def utc_now() -> datetime:
    """Current time in UTC."""
    return datetime.now(timezone.utc)


def keep(record: dict, roadway: str | None) -> bool:
    """True if the record is on the configured highway. '401' matches 'HWY 401', not '4010'."""
    if roadway is None:
        return True
    name = record.get("RoadwayName") or record.get("Roadway") or ""
    return bool(re.search(rf"(?<!\d){re.escape(roadway)}(?!\d)", str(name)))


def poll(client: Client, store: RawStore, endpoint: Endpoint,
         now: Callable[[], datetime] = utc_now) -> PollRecord:
    """Poll one endpoint, keep the configured highway, and log the outcome either way."""
    try:
        result = client.fetch(endpoint)
    except FetchError as error:
        record = store.save_failure(
            endpoint.name, now(), str(error), error.http_status, error.attempts)
        log.error("%-16s failed: %s", endpoint.name, error)
        return record
    kept = [item for item in result.records if keep(item, endpoint.roadway)]
    record = store.save_success(endpoint.name, now(), kept, result.http_status, result.attempts,
                                received=len(result.records), retention=endpoint.retention)
    log.info("%-16s %-9s %5d received, %4d kept", endpoint.name, record.status,
             len(result.records), len(kept))
    return record


def run_forever(client: Client, store: RawStore, settings: Settings,
                clock: Callable[[], float] = time.monotonic,
                sleep: Callable[[float], None] = time.sleep,
                max_polls: int | None = None,
                after_poll: Callable[[PollRecord], None] | None = None) -> None:
    """Poll each endpoint on its own interval."""
    due = {endpoint.name: clock() for endpoint in settings.endpoints}
    polls = 0
    while max_polls is None or polls < max_polls:
        endpoint = min(settings.endpoints, key=lambda item: due[item.name])
        wait = due[endpoint.name] - clock()
        if wait > 0:
            sleep(wait)
        # Schedule from the planned time, so slow responses do not cause drift.
        # After a long pause (a sleeping laptop), restart from now, with no catching up.
        following = due[endpoint.name] + endpoint.interval_seconds
        if following <= clock():
            following = clock() + endpoint.interval_seconds
        due[endpoint.name] = following
        try:
            record = poll(client, store, endpoint)
            if after_poll:
                after_poll(record)
        except OSError as error:  # disk full, or a file open in Excel
            log.error("%s could not be stored: %s", endpoint.name, error)
        polls += 1


def find_gaps(times: list[datetime], interval_seconds: int) -> list[tuple[datetime, datetime]]:
    """Return periods longer than two intervals with no successful poll."""
    limit = timedelta(seconds=interval_seconds * 2)
    return [(a, b) for a, b in zip(times, times[1:]) if b - a > limit]


def print_status(store: RawStore, settings: Settings) -> None:
    """Summarize how complete the collected history is."""
    rows = store.read_log()
    if not rows:
        print("No polls yet.")
        return
    for endpoint in settings.endpoints:
        mine = [row for row in rows if row["endpoint"] == endpoint.name]
        good = [datetime.fromisoformat(row["poll_time_utc"])
                for row in mine
                if row["status"] in SUCCESS
                or (row["status"] == "empty" and endpoint.name in EMPTY_IS_NORMAL)]
        print(f"\n{endpoint.name}: {len(good)} good polls out of {len(mine)}")
        if not good:
            continue
        print(f"  first {good[0]:%Y-%m-%d %H:%M} UTC, last {good[-1]:%Y-%m-%d %H:%M} UTC")
        gaps = find_gaps(good, endpoint.interval_seconds)
        lost = sum(((b - a) for a, b in gaps), timedelta())
        print(f"  gaps: {len(gaps)}, total {lost.total_seconds() / 3600:.1f} hours")
        for start, end in gaps[-3:]:
            print(f"    {start:%Y-%m-%d %H:%M} to {end:%Y-%m-%d %H:%M} UTC")
    size = sum(item.stat().st_size for item in store.raw_dir.rglob("*.gz"))
    print(f"\nRaw files: {size / 1e6:.1f} MB")
    failed = [row for row in rows[-288:] if row["status"] == "failed"]
    print(f"Failed polls among the last {min(len(rows), 288)}: {len(failed)}")
    for row in failed[-3:]:
        print(f"  {row['poll_time_utc']} {row['endpoint']}: {row['error']}")
    if store.raw_dir == settings.raw_dir:
        import sqlite3
        if not settings.live_database.exists():
            print("\nDatabase: not built yet. It is built about a minute after the collector starts.")
            return
        db = sqlite3.connect(settings.live_database)
        try:
            ACTIVE = "section_id IS NOT NULL AND event_status = 'active'"

            def q(where: str) -> int:
                return db.execute(f"SELECT COUNT(*) FROM traffic_events WHERE {where}").fetchone()[0]
            print(f"\nDatabase (rebuilt every {settings.database_refresh_seconds // 60} min): "
                  f"{q('1=1')} Highway 401 events, {q('section_id IS NOT NULL')} placed in the corridor, "
                  f"{q(ACTIVE)} active now, "
                  f"{q('section_id IS NOT NULL AND is_full_closure=1')} full closures")
        except sqlite3.Error as error:
            print(f"\nDatabase could not be read ({error}). It is rebuilt on the next update.")
        db.close()


def check_fields(client: Client, settings: Settings) -> bool:
    """Call each endpoint once and compare its fields with the documentation.

    Nothing is stored. The report holds counts and field names only, never the key
    or any record values, so it is safe to share.
    """
    all_ok, lines = True, [f"Ontario 511 check, {utc_now():%Y-%m-%d %H:%M} UTC"]
    for endpoint in settings.endpoints:
        try:
            result = client.fetch(endpoint)
        except FetchError as error:
            lines.append(f"{endpoint.name}: FAILED, {error}")
            all_ok = False
            continue
        records = result.records
        seen = set().union(*(record.keys() for record in records)) if records else set()
        expected = DOCUMENTED_FIELDS.get(endpoint.name, set())
        kept = sum(keep(item, endpoint.roadway) for item in records)
        lines.append(f"{endpoint.name}: OK (HTTP {result.http_status}), {len(records)} records, "
                     f"{kept} on {'Highway ' + endpoint.roadway if endpoint.roadway else 'all roads'}")
        if records and expected - seen:
            lines.append(f"  documented but not returned: {sorted(expected - seen)}")
        if seen - expected:
            lines.append(f"  returned but not documented: {sorted(seen - expected)}")
        if endpoint.name == "events" and records:
            types = Counter(str(item.get("EventType")) for item in records if keep(item, endpoint.roadway))
            with_xy = sum(bool(item.get("Latitude")) for item in records if keep(item, endpoint.roadway))
            lines.append(f"  Highway 401 event types: {dict(types)}; {with_xy} have coordinates")
    lines.append("All endpoints OK." if all_ok else "At least one endpoint failed.")
    print("\n".join(lines))
    report = PROJECT_ROOT / "outputs" / "api_check.txt"
    report.parent.mkdir(exist_ok=True)
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved to {report.relative_to(PROJECT_ROOT)}. It contains no key and no record values.")
    return all_ok


SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "raw", "demo_raw"}


def find_key_in_files(key: str, root=PROJECT_ROOT) -> list[str]:
    """Return project files that contain the key. .env is the one place it belongs."""
    hits = []
    for path in root.rglob("*"):
        if (path.is_file() and path.name != ".env" and not SKIP_DIRS & set(path.relative_to(root).parts)
                and path.stat().st_size < 50_000_000):
            try:
                if key.encode() in path.read_bytes():
                    hits.append(path.relative_to(root).as_posix())
            except OSError:
                pass
    return hits


def acquire_lock() -> socket.socket:
    """Stop a second collector from running on this computer."""
    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
    except OSError:
        lock.close()
        raise ConfigError("Another collector is already running.") from None
    return lock


def keep_windows_awake() -> None:
    """Ask Windows not to sleep while this program runs. Closing the lid still can."""
    if sys.platform == "win32":
        import ctypes
        es_continuous, es_system_required = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | es_system_required)


def main(argv: list[str] | None = None) -> int:
    """Run one command and return an exit code."""
    parser = argparse.ArgumentParser(description="Ontario 511 collector")
    parser.add_argument("command", choices=["check", "once", "run", "status", "secrets"])
    parser.add_argument("--offline", action="store_true", help="use the sample files")
    args = parser.parse_args(argv)

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if args.command == "run":
        handlers.append(logging.FileHandler(PROJECT_ROOT / "collector.log", encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(message)s")
    # urllib3 prints full request addresses, key included, at debug level. Keep it quiet.
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    try:
        settings = load_settings()
        # Sample data never shares a folder with real data.
        raw_dir = PROJECT_ROOT / "data" / "demo_raw" if args.offline else settings.raw_dir
        if args.command == "status":
            print_status(RawStore(raw_dir), settings)
            return 0
        if args.command == "secrets":
            hits = find_key_in_files(load_api_key())
            print("Key found in: " + ", ".join(hits) if hits else
                  "OK: the key is only in .env, which Git ignores.")
            return 1 if hits else 0
        client: Client = (
            OfflineClient(PROJECT_ROOT / "data" / "sample") if args.offline
            else Ontario511Client(settings, load_api_key()))
        if args.command == "check":
            return 0 if check_fields(client, settings) else 1
        lock = acquire_lock()
        store = RawStore(raw_dir)
        if args.command == "once":
            outcomes = [poll(client, store, item) for item in settings.endpoints]
            lock.close()
            return 1 if any(item.status == "failed" for item in outcomes) else 0
        keep_windows_awake()
        log.info("Collector started. Press Ctrl+C to stop.")
        refreshed = [float("-inf")]

        def refresh(record: PollRecord) -> None:
            """Rebuild the SQLite file now and then. Raw files stay the master copy."""
            if args.offline or record.endpoint != "events":
                return
            if time.monotonic() - refreshed[0] >= settings.database_refresh_seconds:
                refreshed[0] = time.monotonic()
                try:
                    log.info("Database updated: %s", refresh_database(store, settings.live_database))
                except Exception as error:  # a locked file must not stop collection
                    log.error("Database update skipped: %s", error)

        run_forever(client, store, settings, after_poll=refresh)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        log.info("Collector stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
