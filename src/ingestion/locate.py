"""Decide which corridor section an event belongs to.

Coordinates are used when interchange coordinates are available. Otherwise the
interchange names in the event description are used.
"""

from __future__ import annotations

import csv
import math
import re
from pathlib import Path

from src.config import PROJECT_ROOT

INTERCHANGES_FILE = PROJECT_ROOT / "data" / "reference" / "interchanges.csv"
MAX_DISTANCE_KM = 0.75

# West to east. The pattern in position i is the western end of section S(i+1).
PATTERNS = [re.compile(pattern, re.IGNORECASE) for pattern in (
    r"\b(?:highway|hwy)\.?\s*400\b", r"\bkeele\b", r"\bdufferin\b", r"\ballen\b",
    r"\bbathurst\b", r"\bavenue\s+r(?:oa)?d\b", r"\byonge\b", r"\bbayview\b",
    r"\bleslie\b", r"\b(?:highway|hwy)\.?\s*404\b|\bdon valley\b|\bdvp\b",
)]
Point = tuple[float, float]


def is_highway_401(roadway: str | None) -> bool:
    """Accept '401', 'HWY 401' and 'Highway 401', but not '4010'."""
    return bool(re.search(r"(?<!\d)401(?!\d)", roadway or ""))


def from_description(text: str | None, direction: str | None) -> str | None:
    """Find the section from interchange names.

    One name means the event is at a boundary between two sections. It goes to the
    section downstream, where traffic is heading. With no direction, use the one to the east.
    """
    found = [i for i, pattern in enumerate(PATTERNS) if pattern.search(text or "")]
    if not found:
        return None
    if len(found) > 1:
        index = found[-1] - 1 if direction == "Westbound" else found[0]
    else:
        index = found[0] - 1 if direction == "Westbound" else found[0]
    return f"S{index + 1}" if 0 <= index <= 8 else None


def from_coordinates(latitude: float, longitude: float, points: list[Point]) -> str | None:
    """Find the nearest section, if it is within MAX_DISTANCE_KM."""
    scale_x = 111.32 * math.cos(math.radians(latitude))
    local = [((lon - longitude) * scale_x, (lat - latitude) * 110.57) for lat, lon in points]
    best_distance, best = math.inf, None
    for index, ((x1, y1), (x2, y2)) in enumerate(zip(local, local[1:]), 1):
        dx, dy = x2 - x1, y2 - y1
        along = max(0.0, min(1.0, -(x1 * dx + y1 * dy) / (dx * dx + dy * dy)))
        distance = math.hypot(x1 + along * dx, y1 + along * dy)
        # Beyond the end of the corridor is outside it, even if it is close.
        beyond_end = (index == 1 and along == 0.0) or (index == len(points) - 1 and along == 1.0)
        if distance < best_distance:
            best_distance = distance
            best = None if beyond_end and distance > 0.05 else f"S{index}"
    return best if best_distance <= MAX_DISTANCE_KM else None


def load_interchanges(path: Path = INTERCHANGES_FILE) -> list[Point] | None:
    """Read interchange coordinates, or return None if the file is not there yet."""
    if not path.exists():
        return None
    with open(path, newline="", encoding="utf-8") as handle:
        points = [(float(row["latitude"]), float(row["longitude"])) for row in csv.DictReader(handle)]
    if len(points) != len(PATTERNS):
        raise ValueError(f"expected {len(PATTERNS)} interchanges, found {len(points)}")
    return points


def locate(record: dict, points: list[Point] | None) -> tuple[str | None, str]:
    """Return (section_id, method). The method records how far to trust the answer."""
    if not is_highway_401(record.get("RoadwayName")):
        return None, "none"
    lat, lon = record.get("Latitude"), record.get("Longitude")
    if points and lat and lon:
        return from_coordinates(lat, lon, points), "coordinates"
    section = from_description(record.get("Description"), record.get("DirectionOfTravel"))
    return section, "description" if section else "none"
