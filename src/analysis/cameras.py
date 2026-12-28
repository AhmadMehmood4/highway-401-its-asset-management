"""ITS asset register built from real Ontario 511 camera records.

What is real: camera ID, location text, direction, coordinates, number of views, and each
view's published status. What is derived: corridor section, chainage, spacing. What is a
proposed engineering method: the criticality score and recommended actions.

Physical condition is NOT known from 511 records, so no condition rating is assigned.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.analysis.geometry import FREEWAY_INTERCHANGES, Interchange, chainage, line_length, match_interchange

MAX_OFFSET_KM = 0.6  # a camera further than this from the corridor line is not on it
WEIGHTS = {"exposure": 0.30, "coverage_gap": 0.30, "interchange": 0.25, "incidents": 0.15}
# A camera whose loss would leave a gap of this many km or more scores 5 on coverage.
GAP_BANDS = (0.8, 1.6, 2.4, 3.2)


@dataclass
class CameraAsset:
    asset_id: str
    source: str
    location: str
    direction: str
    latitude: float | None
    longitude: float | None
    views: int
    views_enabled: int
    in_corridor: bool
    section_id: str | None
    chainage_km: float | None
    offset_km: float | None
    method: str
    scores: dict
    score: float | None
    criticality: str | None
    inspection_months: int | None
    action: str
    completeness_pct: int
    gap_if_failed_km: float | None = None
    nearest_interchange: str | None = None
    nearest_interchange_km: float | None = None
    freeway_interchange: bool | None = None


def band(value: float, edges: tuple) -> int:
    """1 to 5 from four ascending edges."""
    return 1 + sum(value >= edge for edge in edges)


def priority(scores: dict, weights: dict = WEIGHTS) -> float:
    """Same scale as the maintenance model: 100 x (weighted average - 1) / 4."""
    return round(100 * (sum(weights[k] * scores[k] for k in weights) - 1) / 4, 2)


def classify(score: float) -> str:
    return "High" if score >= 60 else "Medium" if score >= 40 else "Low"


def build_register(cameras: list[dict], points: list[Interchange] | None, sections: list,
                   incidents_by_section: dict[str, int]) -> list[CameraAsset]:
    """Place each Highway 401 camera, then score those in the corridor."""
    line = [(p.latitude, p.longitude) for p in points] if points else None
    length = line_length(line) if line else None
    by_id = {s.section_id: s for s in sections}
    assets = []
    for c in cameras:
        lat, lon = c.get("Latitude"), c.get("Longitude")
        views = c.get("Views") or []
        fields = [c.get(k) not in (None, "") for k in ("Id", "Location", "Direction", "Latitude", "Longitude")]
        asset = CameraAsset(
            asset_id=f"CAM-511-{c.get('Id')}", source=c.get("Source") or "", location=(c.get("Location") or "").strip(),
            direction=c.get("Direction") or "Unknown", latitude=lat, longitude=lon, views=len(views),
            views_enabled=sum(str(v.get("Status", "")).lower() == "enabled" for v in views),
            in_corridor=False, section_id=None, chainage_km=None, offset_km=None, method="none",
            scores={}, score=None, criticality=None, inspection_months=None, action="Outside study corridor",
            completeness_pct=round(100 * sum(fields) / len(fields)))
        if line and lat and lon:
            km, off, section = chainage((float(lat), float(lon)), line)
            asset.chainage_km, asset.offset_km = round(km, 3), round(off, 3)
            if off <= MAX_OFFSET_KM and 0 <= km <= length:
                asset.in_corridor, asset.section_id, asset.method = True, f"S{section}", "coordinates"
        if not asset.in_corridor and not (lat and lon):
            named = match_interchange(asset.location)
            if named and all(0 <= i <= 9 for i in named):
                asset.in_corridor, asset.method = True, "location text"
                asset.section_id = f"S{min(named[0] + 1, 9)}"
        assets.append(asset)

    inside = sorted((a for a in assets if a.in_corridor and a.chainage_km is not None), key=lambda a: a.chainage_km)
    for i, a in enumerate(inside):
        # Gap if this camera fails = distance between its neighbours (or to the corridor end).
        before = inside[i - 1].chainage_km if i > 0 else 0.0
        after = inside[i + 1].chainage_km if i < len(inside) - 1 else length
        a.gap_if_failed_km = round(after - before, 3)
        nearest = min(range(len(points)), key=lambda j: abs(_cum(line, j) - a.chainage_km))
        a.nearest_interchange = points[nearest].name
        near_km = abs(_cum(line, nearest) - a.chainage_km)
        a.nearest_interchange_km = round(near_km, 3)
        a.freeway_interchange = nearest in FREEWAY_INTERCHANGES
        aadts = [s.winter_adt for s in sections]
        own = by_id[a.section_id].winter_adt
        a.scores = {
            "exposure": 1 + round(4 * (own - min(aadts)) / (max(aadts) - min(aadts))) if max(aadts) > min(aadts) else 3,
            "coverage_gap": band(a.gap_if_failed_km, GAP_BANDS),
            "interchange": (5 if nearest in FREEWAY_INTERCHANGES else 3) if near_km <= 0.5 else 2,
            "incidents": band(incidents_by_section.get(a.section_id, 0), (1, 2, 4, 6)),
        }
        a.score = priority(a.scores)
        a.criticality = classify(a.score)
        a.inspection_months = 6 if a.criticality == "High" else 12
        if a.views and a.views_enabled == 0:
            a.action = "Verify status: no view published as enabled"
        elif a.gap_if_failed_km >= GAP_BANDS[-1]:
            a.action = "Review coverage: large gap if this camera fails"
        else:
            a.action = "Routine preventive maintenance"
    return assets


def _cum(line: list, index: int) -> float:
    return line_length(line[: index + 1])


def spacing(assets: list[CameraAsset]) -> dict:
    """Spacing between consecutive corridor cameras, by chainage."""
    km = sorted(a.chainage_km for a in assets if a.in_corridor and a.chainage_km is not None)
    gaps = [round(b - a, 3) for a, b in zip(km, km[1:])]
    return {"cameras": len(km), "mean_km": round(sum(gaps) / len(gaps), 3) if gaps else None,
            "max_km": max(gaps) if gaps else None, "min_km": min(gaps) if gaps else None}
