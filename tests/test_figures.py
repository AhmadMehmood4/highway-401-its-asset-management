"""Figure generation tests: every chart, many data shapes, no overlapping text, PNG at 300 dpi plus SVG."""

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from PIL import Image

from src.analysis import figures as F

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "analysis_2026-12-22" / "summary.json").read_text())
SECTIONS = [(r["section_id"], r["section"]) for r in FIXTURE["by_section"]]
MARKS = [("Hwy 400", 0.0), ("Keele", 2.52), ("Dufferin", 4.42), ("Allen", 5.27), ("Bathurst", 6.56), ("Avenue", 8.08),
         ("Yonge", 9.84), ("Bayview", 11.92), ("Leslie", 13.40), ("Hwy 404/DVP", 15.33)]


def _summary(hours=2.0, incidents=0, eb=0, wb=0, gaps=(), start=datetime(2026, 12, 23, 1, 16, tzinfo=timezone.utc), seed=1):
    rng = random.Random(seed)
    polls = [start + timedelta(minutes=5 * i) for i in range(int(hours * 12) + 1)]
    polls = [p for p in polls if not any(a <= p <= b for a, b in gaps)]
    series = [(p.isoformat(), rng.randint(0, min(incidents, 3)), rng.randint(8, 14)) for p in polls]
    rows = []
    for i, (sid, name) in enumerate(SECTIONS):
        e, w = (eb if i == 0 else rng.randint(0, eb)), (wb if i == 0 else rng.randint(0, wb))
        rows.append({"section_id": sid, "section": name, "incidents": e + w, "incidents_eb": e, "incidents_wb": w})
    by_hour = {h: 0 for h in range(24)}
    for _ in range(incidents):
        by_hour[rng.choice([p.astimezone(F.TORONTO).hour for p in polls] or [0])] += 1
    return {"coverage": {"first_good_utc": polls[0].isoformat() if polls else None, "last_good_utc": polls[-1].isoformat() if polls else None,
                         "gap_list": [[a.isoformat(), b.isoformat(), int((b - a).total_seconds() / 60)] for a, b in gaps]},
            "by_section": rows, "incidents_by_hour": by_hour, "incidents_in_hour_chart": incidents,
            "incidents_began_before_collection": 0, "peak": {"series": series}, "cameras_on_401": 226}


class Cam:
    def __init__(self, km, crit="Medium", direction="Unknown", views=1):
        self.chainage_km, self.criticality, self.direction, self.views_enabled, self.in_corridor = km, crit, direction, views, True


def _assert_ok(files, problems):
    assert problems == [], problems
    pngs = [f for f in files if f.suffix == ".png"]
    assert len(pngs) == 4 and len([f for f in files if f.suffix == ".svg"]) == 4
    for f in pngs:
        dpi = Image.open(f).info.get("dpi", (0, 0))[0]
        assert round(dpi) == 300


def test_current_real_dataset(tmp_path):
    summary = dict(FIXTURE)
    summary["peak"] = {"series": [(f"2026-12-23T{1 + (16 + 5 * i) // 60:02d}:{(16 + 5 * i) % 60:02d}:06+00:00", int(15 <= i <= 24), 12)
                                  for i in range(27)]}
    cams = [Cam(km, c) for km, c in [(0.25, "Medium"), (0.65, "Medium"), (1.74, "Medium"), (2.45, "Medium"), (3.39, "Low"), (4.42, "Medium"),
                                     (5.20, "High"), (5.38, "Medium"), (6.56, "Medium"), (7.71, "Low"), (8.43, "Medium"), (9.37, "Medium"),
                                     (10.26, "Low"), (11.39, "Low"), (12.40, "Low"), (13.40, "Low"), (14.67, "Low")]]
    _assert_ok(*F.make_all(summary, cams, tmp_path, MARKS, 15.332))


def test_empty_dataset(tmp_path):
    empty = {"coverage": {}, "by_section": [], "incidents_by_hour": {}, "peak": {"series": []}}
    _assert_ok(*F.make_all(empty, [], tmp_path, [], None))


def test_single_incident(tmp_path):
    _assert_ok(*F.make_all(_summary(hours=2, incidents=1, wb=1), [Cam(3.0, "High")], tmp_path, MARKS, 15.332))


def test_multi_day_with_gaps(tmp_path):
    start = datetime(2026, 12, 23, 1, 16, tzinfo=timezone.utc)
    gaps = [(start + timedelta(hours=30), start + timedelta(hours=33)), (start + timedelta(days=4), start + timedelta(days=4, hours=1))]
    s = _summary(hours=24 * 7, incidents=12, eb=2, wb=2, gaps=gaps)
    _assert_ok(*F.make_all(s, [Cam(k / 2) for k in range(1, 30, 3)], tmp_path, MARKS, 15.332))


def test_large_synthetic_dataset(tmp_path):
    s = _summary(hours=24 * 30, incidents=400, eb=40, wb=40, seed=7)
    cams = [Cam(random.Random(k).uniform(0, 15.3), random.Random(k).choice(["High", "Medium", "Low"])) for k in range(60)]
    _assert_ok(*F.make_all(s, cams, tmp_path, MARKS, 15.332))


def test_known_directions_and_disabled_views(tmp_path):
    cams = [Cam(1.0, "High", "Eastbound"), Cam(2.0, "Low", "Westbound", 0), Cam(4.0, "Medium", "Unknown"), Cam(9.0, "Low", "Eastbound")]
    _assert_ok(*F.make_all(_summary(), cams, tmp_path, MARKS, 15.332))


def test_overlapping_cameras_are_lifted_not_moved(tmp_path):
    cams = [Cam(5.00), Cam(5.01), Cam(5.02), Cam(5.03, "High"), Cam(5.04, "Low")]
    files, problems = F.camera_distribution([vars(c) for c in cams], MARKS, 15.332, 226, "Dec 22, 2026", tmp_path / "c.png")
    assert problems == []


def test_hourly_coverage_marks_partial_hours():
    polls = [datetime(2026, 12, 23, 1, 16, tzinfo=timezone.utc) + timedelta(minutes=5 * i) for i in range(27)]
    cov = F.hourly_coverage([p.isoformat() for p in polls])
    assert cov[20] == pytest.approx(9 / 12) and cov[21] == 1.0 and cov[22] == pytest.approx(6 / 12) and cov[3] == 0.0


def test_window_text_hours_and_days():
    a = "2026-12-23T01:16:06+00:00"
    assert F.window_text(a, "2026-12-23T03:26:06+00:00") == "Dec 22, 2026, 8:16 PM to 10:26 PM Toronto time (2.2 h)"
    assert F.window_text(a, "2026-12-30T01:16:06+00:00").endswith("(7.0 days)")


def test_timeline_does_not_draw_through_gaps():
    t0 = datetime(2026, 12, 23, tzinfo=timezone.utc)
    times = [t0, t0 + timedelta(minutes=5), t0 + timedelta(hours=2)]
    xs, ys = F._segments(times, [1, 1, 2], [], timedelta(minutes=5))
    assert any(y != y for y in ys)   # NaN breaks the line at the gap
