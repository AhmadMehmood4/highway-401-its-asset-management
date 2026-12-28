"""Load the Highway 401 corridor sections and report basic exposure figures.

    python -m src.corridor
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from src.config import PROJECT_ROOT

SECTIONS_FILE = PROJECT_ROOT / "data" / "reference" / "corridor_sections.csv"

# MTO lengths from Highway 427 to Highway 400, used only to check the published
# travel times, which cover Highway 427 to Highway 404 (LHRS 47667, 47663, 47661, 47660).
LENGTH_427_TO_400_KM = 2.411 + 2.432 + 1.369 + 1.450


@dataclass(frozen=True)
class Section:
    """One MTO traffic section."""

    section_id: str
    lhrs: int
    name: str
    from_exit: int
    to_exit: int
    length_km: float
    aadt: int
    winter_adt: int
    summer_adt: int
    truck_pct: float

    @property
    def vehicle_km_per_day(self) -> float:
        """Exposure: vehicles per day multiplied by section length."""
        return self.aadt * self.length_km


def load_sections(path: Path = SECTIONS_FILE) -> list[Section]:
    """Read the sections and check that they join end to end."""
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    sections = [
        Section(row["section_id"], int(row["lhrs"]),
                f"{row['from_interchange']} to {row['to_interchange']}",
                int(row["from_exit"]), int(row["to_exit"]),
                float(row["length_km"]), int(row["aadt"]),
                int(row["winter_adt"]), int(row["summer_adt"]), float(row["truck_pct"]))
        for row in rows
    ]
    for left, right in zip(sections, sections[1:]):
        if left.to_exit != right.from_exit:
            raise ValueError(f"{left.section_id} and {right.section_id} do not join")
    if any(item.length_km <= 0 or item.aadt <= 0 for item in sections):
        raise ValueError("lengths and volumes must be positive")
    return sections


def travel_time_minutes(length_km: float, speed_kmh: float) -> float:
    """Travel time = length / speed, converted from hours to minutes."""
    if speed_kmh <= 0:
        raise ValueError("speed must be positive")
    return length_km / speed_kmh * 60


def main() -> None:
    """Print the corridor table and checks."""
    sections = load_sections()
    total_km = sum(item.length_km for item in sections)
    total_vkt = sum(item.vehicle_km_per_day for item in sections)
    print(f"{'ID':<4}{'Section':<52}{'km':>6}{'AADT':>10}{'veh-km/day':>13}")
    for item in sections:
        print(f"{item.section_id:<4}{item.name:<52}{item.length_km:>6.3f}"
              f"{item.aadt:>10,}{item.vehicle_km_per_day:>13,.0f}")
    print(f"\nTotal length: {total_km:.3f} km. "
          f"Exit numbers: {sections[-1].to_exit} - {sections[0].from_exit} = "
          f"{sections[-1].to_exit - sections[0].from_exit} km.")
    print(f"Vehicle-kilometres per day: {total_vkt:,.0f}")
    winter = sum(item.winter_adt * item.length_km for item in sections)
    print(f"Winter vehicle-kilometres per day: {winter:,.0f} ({winter / total_vkt - 1:+.1%})")
    print(f"Length-weighted AADT: {total_vkt / total_km:,.0f}")
    published_km = total_km + LENGTH_427_TO_400_KM
    print(f"\nCheck against published trips, Highway 427 to 404 ({published_km:.1f} km):")
    print(f"  56 km/h gives {travel_time_minutes(published_km, 56):.1f} min "
          "(published: about 25 min, 2016)")
    print(f"  47 km/h gives {travel_time_minutes(published_km, 47):.1f} min "
          "(published: 28 to 32 min, 2024)")


if __name__ == "__main__":
    main()
