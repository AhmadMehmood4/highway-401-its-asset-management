"""Conceptual asset inventory and the maintenance priority model.

    python -m src.assets      regenerate data/synthetic/*.csv (seeded)

The Excel workbook does the same calculations with formulas. Tests compare the two.
Every asset here is conceptual. None is an MTO asset record.
"""

from __future__ import annotations

import csv
import random
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from src.config import PROJECT_ROOT
from src.corridor import load_sections

TYPES_FILE = PROJECT_ROOT / "data" / "reference" / "asset_types.csv"
FOLDER = PROJECT_ROOT / "data" / "synthetic"
ANALYSIS_DATE = date(2026, 12, 17)
CAD_PER_USD, ESCALATION = 1.35, 1.25   # A21, A22: assumed
SEED = 401

WEIGHTS = {"safety": 0.30, "criticality": 0.25, "condition": 0.25, "likelihood": 0.15, "urgency": 0.05}
REPAIR_SHARE = 0.25                    # A24: repair cost as a share of replacement
CONCEPT = "Conceptual proposed infrastructure"
SYNTHETIC = "Synthetic engineering data"
FINDINGS = {5: "No defects", 4: "Minor wear", 3: "Moderate wear, monitor",
            2: "Significant wear, repair needed", 1: "Failed or unsafe, replace"}

# (type, section, km west of the section base point, parent). The parent is a cabinet.
LAYOUT = [
    *[("Roadside cabinet", s, km, None) for s, km in
      (("S1", 1.60), ("S2", 0.90), ("S4", 0.70), ("S6", 0.80), ("S7", 1.00), ("S8", 0.95), ("S9", 1.10))],
    *[("Network switch", s, km, s) for s, km in
      (("S1", 1.60), ("S2", 0.90), ("S4", 0.70), ("S6", 0.80), ("S7", 1.00), ("S8", 0.95), ("S9", 1.10))],
    *[("Uninterruptible power supply", s, km, s) for s, km in
      (("S1", 1.60), ("S2", 0.90), ("S4", 0.70), ("S7", 1.00), ("S9", 1.10))],
    *[("Power supply pedestal", s, km, None) for s, km in (("S1", 1.62), ("S4", 0.72), ("S7", 1.02), ("S9", 1.12))],
    *[("CCTV camera", s, km, p) for s, km, p in
      (("S1", 2.40, "S1"), ("S2", 1.10, "S2"), ("S3", 0.40, "S4"), ("S4", 0.50, "S4"), ("S5", 0.60, "S4"),
       ("S6", 0.50, "S6"), ("S7", 1.30, "S7"), ("S8", 0.60, "S8"), ("S9", 0.70, "S9"))],
    *[("Vehicle detection station", s, km, p) for s, km, p in
      (("S1", 0.80, "S1"), ("S2", 0.50, "S2"), ("S3", 0.30, "S2"), ("S4", 1.00, "S4"), ("S5", 0.30, "S4"),
       ("S6", 1.20, "S6"), ("S7", 0.60, "S7"), ("S8", 1.40, "S8"), ("S9", 1.60, "S9"))],
    *[("Variable message sign", s, km, s) for s, km in (("S1", 2.00), ("S4", 0.90), ("S7", 1.50), ("S9", 1.40))],
    *[("Queue warning sign", s, km, s) for s, km in (("S1", 1.20), ("S8", 1.10))],
    *[("Fibre-optic cable", s, 0.0, None) for s in ("S1", "S4", "S7")],
]
# Three cable assets cover the corridor. Length is the sum of the sections listed.
CABLE_SECTIONS = {"S1": ("S1", "S2", "S3"), "S4": ("S4", "S5", "S6"), "S7": ("S7", "S8", "S9")}
BASE_CRITICALITY = {"CAM": 3, "VDS": 3, "VMS": 4, "QWS": 4, "CAB": 4, "NSW": 4, "UPS": 3, "PWR": 4, "FOC": 5}


@dataclass(frozen=True)
class AssetType:
    """Unit values for one type, in the units of asset_types.csv."""

    name: str
    code: str
    life: int
    capital_usd: float
    om_usd: float
    power_w: float
    safety: int
    inspection_months: int
    pm_activity: str
    pm_hours: float

    @property
    def replacement_cad(self) -> float:
        return self.capital_usd * CAD_PER_USD * ESCALATION

    @property
    def maintenance_cad(self) -> float:
        return self.om_usd * CAD_PER_USD * ESCALATION


def load_types() -> dict[str, AssetType]:
    """Read unit values by type name."""
    with open(TYPES_FILE, newline="", encoding="utf-8") as handle:
        return {row["asset_type"]: AssetType(
            row["asset_type"], row["code"], int(row["service_life_years"]), float(row["capital_usd2020"]),
            float(row["om_usd"]), float(row["avg_power_w"]), int(row["safety_impact"]),
            int(row["inspection_months"]), row["pm_activity"], float(row["pm_hours"]))
            for row in csv.DictReader(handle)}


def add_months(day: date, months: int) -> date:
    """Same result as Excel EDATE, including month ends."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    last = (date(year + month // 11, (month + 1) % 12 + 1, 1) - timedelta(days=1)).day
    return date(year, month + 1, min(day.day, last))


def generate() -> tuple[list[dict], list[dict], list[dict]]:
    """Create assets, inspections and maintenance records. Always the same result."""
    rng = random.Random(SEED)
    types, sections = load_types(), {s.section_id: s for s in load_sections()}
    counters: dict[tuple, int] = {}
    assets, inspections, maintenance = [], [], []
    for kind, section, km, parent in LAYOUT:
        info = types[kind]
        key = (info.code, section)
        counters[key] = counters.get(key, 0) + 1
        asset_id = f"{info.code}-{section}-{counters[key]:02d}"
        year = rng.randint(2026 - int(info.life * 1.15), 2024)
        busy = sections[section].aadt > 400_000
        length = round(sum(sections[s].length_km for s in CABLE_SECTIONS[section]), 3) if info.code == "FOC" else None
        ratio = (ANALYSIS_DATE.year - year) / info.life
        condition = max(1, min(5, round(5 - 3.1 * ratio + rng.gauss(0, 0.6))))
        status = ("Out of service" if condition == 1 and rng.random() < 0.6 else
                  "Degraded" if condition <= 2 else "Operational")
        assets.append({
            "asset_id": asset_id, "asset_type": kind,
            "asset_name": f"{kind}, {sections[section].name}", "section_id": section,
            "direction": "Both" if info.code in ("FOC", "CAB", "NSW", "UPS", "PWR") else rng.choice(["Eastbound", "Westbound"]),
            "lhrs": sections[section].lhrs, "lhrs_offset_km": km,
            "parent_asset_id": f"CAB-{parent}-01" if parent else "", "install_year": year,
            "length_km": length or "", "operational_status": status,
            "criticality": min(5, BASE_CRITICALITY[info.code] + (1 if busy else 0)),
            "data_classification": CONCEPT})
        # Latest inspection is usually inside its interval, and sometimes overdue.
        interval = info.inspection_months
        latest = ANALYSIS_DATE - timedelta(days=round(interval * 30.4 * rng.uniform(0.05, 1.2)))
        scores = [condition]
        for _ in range(2):
            scores.insert(0, min(5, scores[0] + rng.choice([0, 0, 1])))
        for back, score in zip((2, 1, 0), scores):
            day = add_months(latest, -interval * back) + timedelta(days=rng.randint(-10, 25) if back else 0)
            if day.year > year:
                inspections.append({"asset_id": asset_id, "inspection_date": day.isoformat(),
                                    "condition_score": score, "finding": FINDINGS[score],
                                    "data_classification": SYNTHETIC})
        service = ANALYSIS_DATE - timedelta(days=round(365 * rng.uniform(0.05, 1.15)))
        maintenance.append({"asset_id": asset_id, "last_maintenance": max(service, date(year, 12, 1)).isoformat(),
                            "data_classification": SYNTHETIC})
    inspections.sort(key=lambda row: (row["inspection_date"], row["asset_id"]))
    return assets, inspections, maintenance


# ---------------------------------------------------------------- scoring

def likelihood_score(age: float, life: float) -> int:
    """1 to 5 from the share of service life used."""
    if life <= 0 or age < 0:
        raise ValueError("life must be positive and age cannot be negative")
    used = age / life
    return 1 if used < 0.25 else 2 if used < 0.5 else 3 if used < 0.75 else 4 if used < 1 else 5


def urgency_score(days_to_inspection: int) -> int:
    """1 to 5 from days until the next inspection. Negative means overdue."""
    return (5 if days_to_inspection < -90 else 4 if days_to_inspection < 0 else
            3 if days_to_inspection <= 30 else 2 if days_to_inspection <= 90 else 1)


def priority_score(scores: dict[str, float], weights: dict[str, float] = WEIGHTS) -> float:
    """100 x (weighted average - 1) / 4, so all 1s give 0 and all 5s give 100."""
    if abs(sum(weights.values()) - 1) > 1e-9:
        raise ValueError("weights must add to 1")
    if any(not 1 <= scores[key] <= 5 for key in weights):
        raise ValueError("scores must be from 1 to 5")
    # Rounding stops 79.9999999 from missing the Critical band.
    return round(100 * (sum(weights[key] * scores[key] for key in weights) - 1) / 4, 2)


def priority_class(score: float) -> str:
    """Conceptual bands for this project."""
    return "Critical" if score >= 80 else "High" if score >= 60 else "Medium" if score >= 40 else "Low"


def recommended_action(condition: int, remaining_life: float) -> str:
    """Age alone never triggers replacement. An old asset in good condition is serviced."""
    if condition == 1 or (condition == 2 and remaining_life <= 0):
        return "Replace"
    if condition == 2:
        return "Repair"
    return "Service" if condition == 3 or remaining_life <= 0 else "Monitor"


def evaluate() -> list[dict]:
    """Score every asset from the CSV files."""
    types = load_types()
    latest: dict[str, tuple[str, int]] = {}
    for row in read("inspections"):
        if row["asset_id"] not in latest or row["inspection_date"] > latest[row["asset_id"]][0]:
            latest[row["asset_id"]] = (row["inspection_date"], int(row["condition_score"]))
    result = []
    for row in read("assets"):
        info = types[row["asset_type"]]
        inspected, condition = latest[row["asset_id"]]
        age = ANALYSIS_DATE.year - int(row["install_year"])
        due = add_months(date.fromisoformat(inspected), info.inspection_months)
        quantity = float(row["length_km"] or 1)
        scores = {"safety": info.safety, "criticality": int(row["criticality"]), "condition": 6 - condition,
                  "likelihood": likelihood_score(age, info.life),
                  "urgency": urgency_score((due - ANALYSIS_DATE).days)}
        before = priority_score(scores)
        action = recommended_action(condition, info.life - age)
        replacement = info.replacement_cad * quantity
        cost = {"Replace": replacement, "Repair": REPAIR_SHARE * replacement,
                "Service": info.maintenance_cad * quantity, "Monitor": 0.0}[action]
        after = {"Replace": {**scores, "condition": 1, "likelihood": 1, "urgency": 1},
                 "Repair": {**scores, "condition": 2, "urgency": 1},
                 "Service": {**scores, "urgency": 1}, "Monitor": scores}[action]
        result.append({**row, "age": age, "condition": condition, "due": due, "scores": scores,
                       "score": before, "class": priority_class(before), "action": action, "cost": cost,
                       "replacement": replacement, "reduction": before - priority_score(after)})
    return result


def read(name: str) -> list[dict]:
    """Read one generated file."""
    with open(FOLDER / f"{name}.csv", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def load_assets(db: sqlite3.Connection) -> None:
    """Copy the inventory into SQLite. Parents go first, for the foreign key."""
    types = load_types()
    for row in sorted(read("assets"), key=lambda r: bool(r["parent_asset_id"])):
        info = types[row["asset_type"]]
        db.execute("INSERT INTO infrastructure_assets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            row["asset_id"], row["parent_asset_id"] or None, row["section_id"], row["direction"],
            float(row["lhrs_offset_km"]), row["asset_type"], row["asset_name"], int(row["install_year"]),
            info.life, float(row["length_km"]) if row["length_km"] else None, row["operational_status"],
            int(row["criticality"]), info.replacement_cad * float(row["length_km"] or 1),
            row["data_classification"]))
    db.executemany("INSERT INTO asset_inspections (asset_id, inspection_date, condition_score, finding, "
                   "data_classification) VALUES (:asset_id,:inspection_date,:condition_score,:finding,"
                   ":data_classification)", read("inspections"))
    db.executemany("INSERT INTO maintenance_records (asset_id, maintenance_type, scheduled_date, "
                   "completion_date, data_classification) VALUES (:asset_id,'Preventive',:last_maintenance,"
                   ":last_maintenance,:data_classification)", read("maintenance"))
    db.commit()


def main() -> None:
    """Write the CSV files and print a summary."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, rows in zip(("assets", "inspections", "maintenance"), generate()):
        with open(FOLDER / f"{name}.csv", "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"{name}.csv: {len(rows)} rows")
    from collections import Counter
    results = evaluate()
    print(Counter(r["class"] for r in results), Counter(r["action"] for r in results),
          Counter(r["condition"] for r in results), Counter(r["operational_status"] for r in results))
    print(f"Action cost: {sum(r['cost'] for r in results):,.0f} CAD, "
          f"replacement value {sum(r['replacement'] for r in results):,.0f} CAD, "
          f"overdue {sum(r['due'] < ANALYSIS_DATE for r in results)}")


if __name__ == "__main__":
    main()
