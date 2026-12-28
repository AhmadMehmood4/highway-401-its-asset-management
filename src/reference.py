"""Extract the corridor from the two MTO files in data/reference/downloads.

    python -m src.reference

The extracts are committed to Git, so this only needs to run when MTO updates a file.
"""

from __future__ import annotations

import csv

from openpyxl import load_workbook

from src.config import PROJECT_ROOT

REFERENCE = PROJECT_ROOT / "data" / "reference"
VOLUMES = REFERENCE / "downloads" / "Traffic_Volumes_1988-2024.csv"
FEATURES = REFERENCE / "downloads" / "lhrs_feature_points_july2015.xlsx"

# West to east. MTO's reference numbers run the other way, from east to west.
SECTIONS = [
    (47656, "Highway 400", 359, "Keele Street", 362), (47654, "Keele Street", 362, "Dufferin Street", 364),
    (47652, "Dufferin Street", 364, "Allen Road", 365), (47650, "Allen Road", 365, "Bathurst Street", 366),
    (47647, "Bathurst Street", 366, "Avenue Road", 367), (47643, "Avenue Road", 367, "Yonge Street", 369),
    (47642, "Yonge Street", 369, "Bayview Avenue", 371), (47640, "Bayview Avenue", 371, "Leslie Street", 373),
    (47635, "Leslie Street", 373, "Highway 404 / Don Valley Parkway", 375)]
YEAR = 2024


def number(text: str) -> int:
    """Convert '416,100' to 416100."""
    return int(text.replace(",", ""))


def write(name: str, rows: list[dict]) -> None:
    """Write one extract."""
    with open(REFERENCE / name, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def main() -> None:
    """Build the three extracts."""
    wanted = {str(item[0]) for item in SECTIONS}
    with open(VOLUMES, newline="", encoding="cp1252") as handle:  # not UTF-8
        rows = [row for row in csv.DictReader(handle) if row["LHRS"] in wanted]
    latest = {int(row["LHRS"]): row for row in rows if row["Year"] == str(YEAR)}
    write("corridor_sections.csv", [{
        "section_id": f"S{order}", "order_west_to_east": order, "lhrs": lhrs,
        "from_interchange": west, "from_exit": west_exit, "to_interchange": east, "to_exit": east_exit,
        "length_km": latest[lhrs]["Length"], "aadt": number(latest[lhrs]["AADT"]),
        "summer_adt": number(latest[lhrs]["SADT"]), "winter_adt": number(latest[lhrs]["WADT"]),
        "design_hour_pct": latest[lhrs]["DHV %"],
        "design_hour_direction_pct": latest[lhrs]["Design Hr. Dir Split %"],
        "truck_pct": latest[lhrs]["Truck %"], "volume_year": YEAR,
        "data_source": "MTO Traffic Volumes 1988-2024 CSV", "data_classification": "Official public data",
    } for order, (lhrs, west, west_exit, east, east_exit) in enumerate(SECTIONS, 1)])

    names = {lhrs: f"S{order}" for order, (lhrs, *_) in enumerate(SECTIONS, 1)}
    write("corridor_volume_history.csv", [{
        "section_id": names[int(row["LHRS"])], "lhrs": row["LHRS"], "year": row["Year"],
        "aadt": number(row["AADT"])} for row in sorted(rows, key=lambda r: (names[int(r["LHRS"])], r["Year"]))])

    sheet = load_workbook(FEATURES, read_only=True).active
    header, *body = sheet.iter_rows(values_only=True)
    records = [dict(zip(header, values)) for values in body]
    write("corridor_features.csv", [{
        "section_id": names[int(row["LHRS"])], "lhrs": row["LHRS"],
        "km_west_of_base_point": row["OFFSET"], "feature_type": row["FEATURE"],
        "description": (row["DESRIPTION"] or "").strip(),  # MTO's spelling
    } for row in records if str(row["LHRS"]) in wanted])


if __name__ == "__main__":
    main()
