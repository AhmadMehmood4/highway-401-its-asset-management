"""Build the database and print the analysis.

    python -m src.build demo    simulated polls (database/demo.db)
    python -m src.build real    your collected 511 data (database/highway401.db)
"""

from __future__ import annotations

import csv
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from src.analytics.alerts import create_asset_alerts, create_event_alerts
from src.analytics.incidents import durations, observed_days, section_rates, time_patterns
from src.analytics.traffic import hourly_profile
from src.assets import load_assets
from src.config import PROJECT_ROOT, load_settings
from src.database import add_indexes, create_database
from src.ingestion.loader import replay
from src.ingestion.locate import load_interchanges
from src.ingestion.storage import RawStore
from src.synthetic import generate_measurements, simulate_polls

MIN_DAYS = 14


def write_csv(path: Path, rows: list[dict]) -> None:
    """Save rows for Excel. The BOM makes Excel read accents correctly."""
    if rows:
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args not in (["demo"], ["real"]):
        print(__doc__)
        return 2
    mode = args[0]
    settings = load_settings()
    folder = None
    if mode == "demo":
        folder = Path(tempfile.mkdtemp())
        store, label = RawStore(folder), "Synthetic engineering data"
        truth = simulate_polls(store, datetime(2026, 12, 1, 5, tzinfo=timezone.utc))
    else:
        store, label, truth = RawStore(settings.raw_dir), "Official public data", {}

    db = create_database(PROJECT_ROOT / "database" / ("demo.db" if mode == "demo" else "highway401.db"))
    counts = replay(db, store, load_interchanges(), label)
    measurements = generate_measurements(db, datetime(2026, 9, 1, 4, tzinfo=timezone.utc))
    load_assets(db)
    add_indexes(db)
    last = db.execute("SELECT MAX(poll_time_utc) FROM ingestion_logs").fetchone()[0]
    alerts = create_event_alerts(db, datetime.fromisoformat(last)) if last else 0

    days = observed_days(db)
    print(f"INCIDENTS: {label}\n{counts['polls']} good polls, {days:.1f} days observed, "
          f"{counts['skipped_records']} invalid records skipped, {alerts} active alerts")
    if days < MIN_DAYS:
        print(f"Caution: fewer than {MIN_DAYS} days. Report counts, not patterns.")
    located = db.execute("SELECT location_method, COUNT(*) FROM traffic_events "
                         "WHERE roadway LIKE '%401%' GROUP BY 1").fetchall()
    print("Located by:", {row[0]: row[1] for row in located})
    rates = section_rates(db)
    for row in rates:
        print(f"  {row['section_id']} {row['events']:>4} events  {row['rate']:.3f} "
              f"({row['rate_low']:.3f} to {row['rate_high']:.3f}) per million veh-km  {row['finding']}")
    summary = durations(db)
    values = dict(summary.pop("values"))
    print("Durations:", summary)
    if truth and values:
        errors = [values[key] - truth[key] for key in values]
        print(f"Check against known truth: mean error {sum(errors) / len(errors):+.2f} min, "
              f"largest {max(map(abs, errors)):.1f} min, {len(errors)} events")
    print("By type:", dict(time_patterns(db)["subtype"]))

    print(f"\nTRAFFIC: Synthetic engineering data, {measurements:,} rows")
    profiles = []
    for direction in ("Eastbound", "Westbound"):
        rows = hourly_profile(db, direction)
        profiles += [{"direction": direction, **row} for row in rows]
        worst = max(rows, key=lambda item: item["travel_time_index"])
        print(f"  {direction}: worst hour {worst['hour']}:00, {worst['speed_kmh']} km/h, "
              f"{worst['travel_time_min']} min, index {worst['travel_time_index']} ({worst['level']})")
    count = create_asset_alerts(db, datetime.now(timezone.utc))
    print(f"\nASSETS: Conceptual proposed infrastructure, 50 assets, {count} review alerts")
    out = PROJECT_ROOT / "outputs"
    write_csv(out / f"{mode}_section_rates.csv", rates)
    write_csv(out / f"{mode}_simulated_hourly_profile.csv", profiles)
    db.close()
    if folder:
        shutil.rmtree(folder)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
