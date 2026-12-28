"""Workbook tests.

The workbook is built from a fixed copy of the Dec 22, 2026 analysis outputs (tests/fixtures), so results do not
depend on what the collector has gathered since. Where LibreOffice is installed, the check build is recalculated
and every camera score and headline figure is compared with Python's own results.
"""

import csv
import json
import re
import shutil
from pathlib import Path

import pytest

from src import workbook

FIXTURE = Path(__file__).parent / "fixtures" / "analysis_2026-12-22"


@pytest.fixture
def fixture_data(monkeypatch):
    monkeypatch.setattr(workbook, "ANALYSIS", FIXTURE)


def test_builds_without_libreoffice(tmp_path, fixture_data):
    path = tmp_path / "book.xlsx"
    workbook.build(path)
    from openpyxl import load_workbook
    book = load_workbook(path)
    expected = {"Home", "Dashboard", "Corridor", "Assets", "Risk", "Maintenance", "Events", "Roadwork", "Road Conditions",
                "Data Quality", "Technology", "Tech Evidence", "Schedule", "Conceptual", "Assumptions", "Dictionary", "Sources"}
    assert expected <= set(book.sheetnames)
    assert book.sheetnames[0] == "Home"
    tables = {name for ws in book.worksheets for name in ws.tables}
    assert {"tblAssets", "tblEvents", "tblCorridor", "tblChecks", "tblMaint", "tblRoadwork"} <= tables
    # No physical condition is ever invented.
    ws = book["Assets"]
    cells = ws[ws.tables["tblAssets"].ref]
    header = [c.value for c in cells[0]]
    values = {row[header.index("Physical condition")].value for row in cells[1:]}
    assert values == {"Not assessed"} and len(cells) - 1 == 17


def test_user_inputs_survive_a_rebuild(tmp_path, fixture_data):
    first = tmp_path / "a.xlsx"
    camera = "CAM-511-337"
    workbook.build(first, keep={"names": {"W_Incidents": 0.4, "Detector_Spacing": 1.0}, "assets": {camera: {"Out of service": "Yes", "Likelihood": 4}}, "holidays": []})
    kept = workbook.previous_inputs(first)
    assert kept["names"]["W_Incidents"] == 0.4 and kept["names"]["Detector_Spacing"] == 1.0
    assert kept["assets"][camera] == {"Out of service": "Yes", "Likelihood": 4}
    second = tmp_path / "b.xlsx"
    workbook.build(second, keep=kept)
    assert workbook.previous_inputs(second)["assets"][camera]["Likelihood"] == 4


@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice")
def test_recalculated_workbook_matches_python(tmp_path, fixture_data):
    path = tmp_path / "check.xlsx"
    workbook.build(path, check=True)
    values = workbook.recalc_values(path)
    errors = [k for k, v in values.items() if isinstance(v, str) and v.startswith("#") and not re.match(r"Assets!A[KLM]\d+$", k)]
    assert not errors, errors[:10]
    from openpyxl import load_workbook
    from xlsxwriter.utility import xl_rowcol_to_cell
    rows = [list(r) for r in load_workbook(path, read_only=True)["Assets"].iter_rows(values_only=True)]
    hi = next(i for i, r in enumerate(rows) if r and "Asset ID" in r)
    head = rows[hi]
    python = {r["asset_id"]: r for r in csv.DictReader(open(FIXTURE / "camera_register.csv", encoding="utf-8-sig")) if r["in_corridor"] == "True"}
    assert len(python) == 17
    for i in range(hi + 1, hi + 1 + len(python)):
        p = python[rows[i][head.index("Asset ID")]]
        get = lambda name: values[f"Assets!{xl_rowcol_to_cell(i, head.index(name))}"]
        assert get("Criticality score") == pytest.approx(float(p["score"]))
        assert get("Criticality") == p["criticality"]
        assert get("Gap if fails km") == pytest.approx(float(p["gap_if_failed_km"]))
        assert get("Recommended action") == p["action"]
    summary = json.loads((FIXTURE / "summary.json").read_text())
    grid = {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in load_workbook(path, read_only=True).worksheets}

    def beside(sheet, label, dc=1, dr=0):
        i, j = next((i, j) for i, r in enumerate(grid[sheet]) for j, x in enumerate(r) if x == label)
        return values.get(f"{sheet}!{xl_rowcol_to_cell(i + dr, j + dc)}")

    assert round(beside("Data Quality", "Hours observed"), 2) == summary["coverage"]["hours_observed"]
    assert beside("Dashboard", "Unique corridor events", 0, 1) == summary["unique_events"]
    assert round(beside("Dashboard", "Mean camera spacing", 0, 1)) == round(summary["camera_spacing"]["mean_km"] * 1000)
    assert beside("Assets", "High / Medium / Low", 0, 1) == "{High} / {Medium} / {Low}".format(**summary["camera_criticality"])
    assert beside("Dashboard", "Best detection option", 0, 1) == "Microwave radar"
