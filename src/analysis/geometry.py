"""Corridor geometry estimated from real Ontario 511 camera coordinates.

No official interchange coordinates were available. Each camera's location text names a
cross street, so the average position of the cameras naming an interchange gives an
estimate of where that interchange is. Classification: Derived public data.
Missing interchanges are interpolated by exit number, because exit numbers count kilometres.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

from src.config import PROJECT_ROOT
from src.ingestion.locate import PATTERNS

OUT = PROJECT_ROOT / "data" / "reference" / "interchanges_estimated.csv"
NAMES = ["Highway 400", "Keele Street", "Dufferin Street", "Allen Road", "Bathurst Street",
         "Avenue Road", "Yonge Street", "Bayview Avenue", "Leslie Street", "Highway 404 / DVP"]
EXITS = [359, 362, 364, 365, 366, 367, 369, 371, 373, 375]
FREEWAY_INTERCHANGES = {0, 3, 9}  # Highway 400, Allen Road expressway, Highway 404/DVP
Point = tuple[float, float]


@dataclass(frozen=True)
class Interchange:
    name: str
    exit: int
    latitude: float
    longitude: float
    method: str        # "cameras (n)" or "interpolated"


def match_interchange(text: str | None) -> list[int]:
    """Indexes of the interchanges named in a location text."""
    return [i for i, pattern in enumerate(PATTERNS) if pattern.search(text or "")]


def estimate(cameras: list[dict]) -> list[Interchange] | None:
    """Estimate all ten points. None if either end of the corridor has no camera."""
    sums: dict[int, list[Point]] = {}
    for camera in cameras:
        found = match_interchange(camera.get("Location"))
        if len(found) == 1 and camera.get("Latitude") and camera.get("Longitude"):
            sums.setdefault(found[0], []).append((float(camera["Latitude"]), float(camera["Longitude"])))
    if 0 not in sums or 9 not in sums:
        return None
    known = {i: (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) for i, pts in sums.items()}
    result = []
    for i in range(10):
        if i in known:
            lat, lon = known[i]
            method = f"cameras ({len(sums[i])})"
        else:
            left = max(k for k in known if k < i)
            right = min(k for k in known if k > i)
            share = (EXITS[i] - EXITS[left]) / (EXITS[right] - EXITS[left])
            lat = known[left][0] + share * (known[right][0] - known[left][0])
            lon = known[left][1] + share * (known[right][1] - known[left][1])
            method = "interpolated"
        result.append(Interchange(NAMES[i], EXITS[i], round(lat, 6), round(lon, 6), method))
    return result


def check(points: list[Interchange]) -> list[str]:
    """Plain sanity checks. Highway 401 runs west to east here, and spacing should follow exit numbers."""
    problems = []
    for a, b in zip(points, points[1:]):
        if b.longitude <= a.longitude:
            problems.append(f"{b.name} is not east of {a.name}")
    total = sum(distance_km((a.latitude, a.longitude), (b.latitude, b.longitude)) for a, b in zip(points, points[1:]))
    if not 13 <= total <= 19:
        problems.append(f"estimated corridor length {total:.1f} km is far from the official 15.95 km")
    return problems


def write(points: list[Interchange], path: Path | None = None) -> None:
    path = path or OUT  # looked up at call time, so tests can redirect OUT
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["name", "exit", "latitude", "longitude", "method", "data_classification"])
        for p in points:
            writer.writerow([p.name, p.exit, p.latitude, p.longitude, p.method, "Derived public data"])


def distance_km(a: Point, b: Point) -> float:
    """Distance on a flat local projection. Error is negligible over 20 km."""
    scale = 111.32 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot((b[1] - a[1]) * scale, (b[0] - a[0]) * 110.57)


def chainage(point: Point, line: list[Point]) -> tuple[float, float, int]:
    """Project a point onto the corridor line.

    Returns (km from Highway 400 along the line, km off the line, section number 1-9).
    Chainage below 0 or above the line length means beyond the corridor ends.
    """
    lat0 = point[0]
    sx, sy = 111.32 * math.cos(math.radians(lat0)), 110.57
    xy = [((lon - point[1]) * sx, (lat - point[0]) * sy) for lat, lon in line]
    best = (math.inf, 0.0, 1)
    run = 0.0
    for i, ((x1, y1), (x2, y2)) in enumerate(zip(xy, xy[1:])):
        dx, dy = x2 - x1, y2 - y1
        seg = math.hypot(dx, dy)
        t = -(x1 * dx + y1 * dy) / (seg * seg)
        # The first and last pieces extend past the ends, so points beyond the corridor get chainage < 0 or > length.
        if i > 0:
            t = max(t, 0.0)
        if i < len(xy) - 2:
            t = min(t, 1.0)
        off = math.hypot(x1 + t * dx, y1 + t * dy)
        # Strictly closer by more than 1 mm. A point exactly at an interchange is then assigned to the
        # section that ends there, the same way on every computer (floating-point noise cannot flip it).
        if off < best[0] - 1e-6:
            best = (off, run + t * seg, i + 1)
        run += seg
    return best[1], best[0], best[2]


def line_length(line: list[Point]) -> float:
    return sum(distance_km(a, b) for a, b in zip(line, line[1:]))


def load(path: Path | None = None) -> list[Interchange] | None:
    path = path or OUT
    if not path.exists():
        return None
    with open(path, newline="", encoding="utf-8") as handle:
        return [Interchange(r["name"], int(r["exit"]), float(r["latitude"]), float(r["longitude"]), r["method"])
                for r in csv.DictReader(handle)]
