"""Regenerate every data-dependent output from the latest collected observations.

    python -m src.refresh

Safe while the collector runs: it reads a copy of data/raw and never writes to
data/raw or database/highway401.db. Outputs:
    database/analysis_snapshot.db
    data/reference/interchanges_estimated.csv
    outputs/analysis/*.csv, summary.json
    outputs/figures/*.png
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
from datetime import datetime
from zoneinfo import ZoneInfo
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from src.analysis import cameras as camera_model
from src.analysis import extent, figures, geometry, observed
from src.analysis.snapshot import copy_raw
from src.config import PROJECT_ROOT, load_settings
from src.corridor import load_sections
from src.database import add_indexes, create_database
from src.ingestion.loader import replay, unix_to_utc
from src.ingestion.storage import SUCCESS

OUT = PROJECT_ROOT / "outputs" / "analysis"
FIGS = PROJECT_ROOT / "outputs" / "figures"
SNAPSHOT_DB = PROJECT_ROOT / "database" / "analysis_snapshot.db"


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        if not rows:
            handle.write("no rows\n")
            return
        # Columns from every row, in first-seen order: cameras outside the corridor have no score columns.
        fields = list(dict.fromkeys(k for row in rows for k in row))
        writer = csv.DictWriter(handle, fieldnames=fields, restval="")
        writer.writeheader()
        writer.writerows(rows)


SHORT_NAMES = {"Highway 400": "Hwy 400", "Highway 404/DVP": "Hwy 404/DVP", "Highway 404 / DVP": "Hwy 404/DVP",
               "Keele Street": "Keele", "Dufferin Street": "Dufferin", "Allen Road": "Allen", "Bathurst Street": "Bathurst",
               "Avenue Road": "Avenue", "Yonge Street": "Yonge", "Bayview Avenue": "Bayview", "Leslie Street": "Leslie"}


def latest(store, endpoint: str) -> list[dict]:
    rows = [r for r in store.read_log() if r["endpoint"] == endpoint and r["status"] in SUCCESS]
    return store.load(rows[-1]["file"]) if rows else []


def run(raw_dir: Path | None = None, quiet: bool = False) -> dict:
    settings = load_settings()
    store, folder, dropped = copy_raw(raw_dir or settings.raw_dir)
    try:
        cams = latest(store, "cameras")
        points = geometry.estimate(cams)
        problems = geometry.check(points) if points else ["not enough named cameras to estimate the corridor line"]
        if points:
            geometry.write(points)
        use_points = [(p.latitude, p.longitude) for p in points] if points and not problems else None

        db = create_database(SNAPSHOT_DB)
        replay(db, store, use_points, "Official public data")
        add_indexes(db)
        from src.analysis import windows401
        before = windows401.locations(db)
        relocated = extent.apply(db, use_points) if use_points else {"skipped": "no corridor line"}
        summary = observed.summarize(db)
        events = observed.event_table(db)
        summary["continuous_windows"] = windows401.windows(db,events)
        changes = windows401.compare(before,windows401.locations(db))
        write_csv(OUT / "location_changes.csv",changes)
        write_csv(OUT / "continuous_windows.csv",summary["continuous_windows"])
        incidents = {r["section_id"]: r["incidents"] for r in summary["by_section"]}
        register = camera_model.build_register(cams, points if use_points else None, load_sections(), incidents)
        conditions = latest(store, "road_conditions")
        poll_rows = store.read_log()
        db.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    summary.update({
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "log_rows_skipped": dropped, "geometry_problems": problems, "relocated_by_extent": relocated,
        "geometry": [asdict(p) for p in points] if points else None,
        "line_length_km": round(geometry.line_length(use_points), 3) if use_points else None,
        "cameras_on_401": len(register), "cameras_in_corridor": sum(c.in_corridor for c in register),
        "camera_spacing": camera_model.spacing(register),
        "camera_criticality": {k: sum(c.criticality == k for c in register) for k in ("High", "Medium", "Low")},
        "road_conditions_latest": road_condition_counts(conditions),
    })
    series = summary["peak"].pop("series")
    write_csv(OUT / "corridor_events.csv", events)
    write_csv(OUT / "section_summary.csv", summary["by_section"])
    write_csv(OUT / "active_events_by_poll.csv", [{"poll_utc": a, "active_incidents": b, "active_work": c} for a, b, c in series])
    write_csv(OUT / "polling_gaps.csv", [{"from_utc": a, "to_utc": b, "minutes": m} for a, b, m in summary["coverage"].get("gap_list", [])])
    reg_rows = []
    for c in register:
        row = {k: v for k, v in asdict(c).items() if k != "scores"}
        row.update({f"score_{k}": v for k, v in c.scores.items()})
        row["data_classification"] = "Official public data (location, status); derived (section, score)"
        reg_rows.append(row)
    write_csv(OUT / "camera_register.csv", reg_rows)
    write_csv(OUT / "poll_log.csv", [{k: r.get(k, "") for k in ("poll_time_utc", "endpoint", "status", "http_status", "attempts",
                                                                "record_count", "records_received", "error")} for r in poll_rows])
    write_csv(OUT / "road_conditions.csv", road_condition_rows(conditions, use_points))
    camera_polls = [r["poll_time_utc"] for r in poll_rows if r.get("endpoint") == "cameras" and r.get("status") in ("saved", "unchanged")]
    if camera_polls:
        moment = datetime.fromisoformat(max(camera_polls).replace("Z", "+00:00")).astimezone(ZoneInfo("America/Toronto"))
        summary["cameras_retrieved"] = f"{moment:%b} {moment.day}, {moment:%Y}"
    summary["peak"]["series"] = series
    line_km, marks = None, []
    if use_points:
        line_km = geometry.line_length(use_points)
        run_km = 0.0
        for i, p in enumerate(points):
            if i:
                run_km += geometry.distance_km(use_points[i - 1], use_points[i])
            marks.append((SHORT_NAMES.get(p.name, p.name), run_km))
    made, figure_problems = figures.make_all(summary, register, FIGS, marks, line_km)
    summary["figure_problems"] = figure_problems
    summary["peak"].pop("series")
    (OUT / "summary.json").write_text(observed.to_json(summary), encoding="utf-8")
    if not quiet:
        report(summary, made)
    return summary


def road_condition_rows(rows: list[dict], line) -> list[dict]:
    """Latest road condition records for Highway 401, with the km of each that lies in the corridor."""
    out = []
    for r in rows:
        lines = r.get("EncodedPolyline") or []
        lines = lines if isinstance(lines, list) else [lines]
        inside = 0.0
        if line:
            for text in lines:
                try:
                    inside += sum(extent.overlap(extent.decode_polyline(text), line).values())
                except (IndexError, ValueError):
                    pass
        condition = r.get("Condition") or ["Not stated"]
        out.append({
            "location": " ".join(str(r.get("LocationDescription") or "").split()), "region": r.get("Region") or "",
            "condition": "; ".join(map(str, condition)) if isinstance(condition, list) else str(condition),
            "visibility": r.get("Visibility") or "Not stated", "drifting": r.get("Drifting") or "Not stated",
            "last_updated_utc": unix_to_utc(r.get("LastUpdated")) or "",
            "corridor_km": round(inside, 2), "covers_corridor": inside >= extent.MIN_OVERLAP_KM,
            "data_classification": "Official public data (latest only); derived (corridor_km)",
        })
    return out


def road_condition_counts(rows: list[dict]) -> dict:
    counts: dict[str, int] = {}
    for r in rows:
        values = r.get("Condition") or ["Not stated"]
        for v in values if isinstance(values, list) else [values]:
            counts[str(v)] = counts.get(str(v), 0) + 1
    return counts


def report(s: dict, made: list[Path]) -> None:
    c = s["coverage"]
    print("DATA COVERAGE (events feed)")
    if not c.get("good_polls"):
        print("  No good polls yet.")
        return
    print(f"  {c['hours_observed']} h observed, {c['good_polls']} of {c['expected_polls']} expected polls "
          f"({c['coverage_pct']}%), {c['gaps']} gaps totalling {c['gap_hours']} h, status counts {c['status']}")
    print(f"\nCORRIDOR EVENTS (unique 511 IDs, not repeated observations)\n  {s['unique_events']} events: {s['by_type']}")
    print(f"  {s['unique_incidents']} incidents. Status: {s['incident_status']}")
    print(f"  Observed duration, incidents that began and ended in the window: {s['observed_duration_min']}")
    print(f"  Relocated by full extent (polyline): {s.get('relocated_by_extent')}")
    print(f"  Located by: {s['located_by']}. Max concurrent incidents: {s['peak']['max_concurrent_incidents']}")
    for r in s["by_section"]:
        print(f"  {r['section_id']} {r['section']:<40} incidents {r['incidents']:>3} (EB {r['incidents_eb']}, WB {r['incidents_wb']}), roadwork {r['roadwork']:>3}")
    if not s["rates_shown"]:
        print("  Exposure rates withheld for gaps or insufficient incident count.")
    print(f"\nCAMERAS: {s['cameras_on_401']} on Highway 401, {s['cameras_in_corridor']} in the corridor. "
          f"Spacing {s['camera_spacing']}. Criticality {s['camera_criticality']}")
    print(f"Corridor line: {'OK' if not s['geometry_problems'] else s['geometry_problems']}")
    print(f"Road conditions (latest only): {s['road_conditions_latest']}")
    print(f"\nWrote outputs/analysis and {len(made)} figure files (PNG 300 dpi + SVG) in outputs/figures")
    for problem in s.get("figure_problems", []):
        print(f"  Figure layout warning: {problem}")


if __name__ == "__main__":
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
