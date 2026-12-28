"""Asset model tests, and an independent check of the Excel workbook."""

import shutil
import subprocess
import sys
from collections import Counter
from datetime import date

import pytest
from openpyxl import load_workbook

from src import assets as model
from src.config import PROJECT_ROOT
from src.database import create_database

EQUAL = {"safety": 3, "criticality": 3, "condition": 3, "likelihood": 3, "urgency": 3}


def test_score_limits_and_hand_calculation():
    assert model.priority_score({k: 1 for k in EQUAL}) == 0
    assert model.priority_score({k: 5 for k in EQUAL}) == 100
    assert model.priority_score(EQUAL) == 50
    # 0.30x5 + 0.25x4 + 0.25x5 + 0.15x5 + 0.05x1 = 4.55, so 100 x 3.55 / 4 = 88.75
    assert model.priority_score({"safety": 5, "criticality": 4, "condition": 5, "likelihood": 5, "urgency": 1}) == 88.75


def test_bad_inputs_are_rejected():
    for bad in (lambda: model.priority_score({**EQUAL, "safety": 6}),
                lambda: model.priority_score(EQUAL, {**model.WEIGHTS, "safety": 0.5}),
                lambda: model.likelihood_score(-1, 10), lambda: model.likelihood_score(1, 0)):
        with pytest.raises(ValueError):
            bad()


def test_class_boundaries():
    assert [model.priority_class(x) for x in (80, 79.99, 60, 59.99, 40, 39.99)] == [
        "Critical", "High", "High", "Medium", "Medium", "Low"]


def test_age_alone_never_triggers_replacement():
    assert model.recommended_action(5, -10) == "Service"
    assert model.recommended_action(2, 0) == "Replace" and model.recommended_action(2, 1) == "Repair"
    assert model.recommended_action(1, 20) == "Replace" and model.recommended_action(4, 5) == "Monitor"


def test_scores_by_age_and_urgency():
    assert [model.likelihood_score(a, 20) for a in (0, 5, 10, 15, 20)] == [1, 2, 3, 4, 5]
    assert [model.urgency_score(d) for d in (-91, -90, -1, 0, 30, 31, 90, 91)] == [5, 4, 4, 3, 3, 2, 2, 1]


def test_add_months_at_month_end():
    assert model.add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert model.add_months(date(2026, 10, 31), 2) == date(2026, 12, 31)
    assert model.add_months(date(2026, 3, 15), -6) == date(2025, 9, 15)


def test_inventory_is_reproducible_and_consistent():
    generated = model.generate()
    stored = [model.read(name) for name in ("assets", "inspections", "maintenance")]
    for new, old in zip(generated, stored):
        assert [{k: str(v) for k, v in row.items()} for row in new] == old
    rows = stored[0]
    ids = [row["asset_id"] for row in rows]
    assert len(ids) == len(set(ids)) == 50
    assert all(row["parent_asset_id"] in ids for row in rows if row["parent_asset_id"])
    assert {row["data_classification"] for row in rows} == {model.CONCEPT}
    lengths = {s.section_id: s.length_km for s in model.load_sections()}
    assert all(0 <= float(row["lhrs_offset_km"]) <= lengths[row["section_id"]] for row in rows)
    assert sum(float(row["length_km"] or 0) for row in rows) == pytest.approx(15.951)


def test_assets_load_into_database():
    db = create_database(":memory:")
    model.load_assets(db)
    assert db.execute("SELECT COUNT(*) FROM infrastructure_assets").fetchone()[0] == 50
    assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_asset_alerts_match_the_model():
    from datetime import datetime, timezone

    from src.analytics.alerts import create_asset_alerts
    db = create_database(":memory:")
    model.load_assets(db)
    rows = model.evaluate()
    expected = sum(r["due"] < model.ANALYSIS_DATE for r in rows) + sum(r["score"] >= 60 for r in rows)
    assert create_asset_alerts(db, datetime.now(timezone.utc)) == expected


def test_mto_extracts_agree():
    """Section lengths in the volume file add up to the exit spacing, and winter is below summer."""
    for item in model.load_sections():
        assert item.winter_adt < item.aadt <= item.summer_adt * 1.01


def fund(rows, budget, key):
    """Fund in order, skipping what does not fit."""
    left, chosen = budget, []
    order = sorted(range(len(rows)), key=lambda i: (-(key(rows[i]) if rows[i]["cost"] else -1), i))
    for i in order:
        if 0 < rows[i]["cost"] <= left + 1e-6:
            left -= rows[i]["cost"]
            chosen.append(rows[i])
    return chosen


@pytest.mark.skipif(not shutil.which("soffice"), reason="needs LibreOffice")
def test_workbook_matches_python(tmp_path):
    source, out = tmp_path / "check.xlsx", tmp_path / "out"
    subprocess.run([sys.executable, PROJECT_ROOT / "engineering/legacy/build_conceptual_workbook.py", "--check",
                    "--out", source], check=True, capture_output=True)
    # Tell LibreOffice to calculate every formula itself, not to trust stored values.
    profile = tmp_path / "profile" / "user"
    profile.mkdir(parents=True)
    (profile / "registrymodifications.xcu").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><oor:items xmlns:oor="http://openoffice.org/2001/registry" '
        'xmlns:xs="http://www.w3.org/2001/XMLSchema"><item oor:path="/org.openoffice.Office.Calc/Formula/Load">'
        '<prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item></oor:items>')
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/profile", "--headless",
                    "--convert-to", "xlsx", "--outdir", out, source], check=True, capture_output=True)
    book = load_workbook(out / "check.xlsx", data_only=True)
    rows = model.evaluate()

    register = {r[0]: r for r in book["Asset Register"].iter_rows(min_row=6, values_only=True) if r[0]}
    priority = {r[0]: r for r in book["Maintenance Priority Model"].iter_rows(min_row=16, values_only=True) if r[0]}
    assert len(register) == len(priority) == 50
    for row in rows:
        reg, pri = register[row["asset_id"]], priority[row["asset_id"]]
        assert (reg[11], reg[15], reg[17].date(), reg[19], reg[20]) == (
            row["age"], row["condition"], row["due"], row["class"], row["action"])
        assert reg[22] == pytest.approx(row["replacement"])
        assert list(pri[2:7]) == [row["scores"][k] for k in model.WEIGHTS]
        assert pri[7] == pytest.approx(row["score"]) and pri[8] == row["class"]
    assert sorted(r[9] for r in priority.values()) == list(range(1, 51))

    budget = book["Budget Planning"]
    need = sum(row["cost"] for row in rows)
    for column, share in (("B", 0.25), ("C", 0.5), ("D", 0.8)):
        chosen = fund(rows, share * need, lambda r: r["score"])
        assert budget[f"{column}9"].value == pytest.approx(share * need)
        assert budget[f"{column}10"].value == pytest.approx(sum(r["cost"] for r in chosen))
        assert budget[f"{column}13"].value == len(chosen)
        assert budget[f"{column}14"].value == sum(r["score"] >= 60 for r in chosen)
        assert budget[f"{column}16"].value == pytest.approx(
            sum(r["reduction"] for r in chosen) / sum(r["score"] for r in rows))

    lifecycle = {r[0]: r for r in book["Lifecycle Cost Analysis"].iter_rows(min_row=9, values_only=True) if r[0]}
    for name, info in model.load_types().items():
        quantity = lifecycle[name][1]
        initial = quantity * info.replacement_cad
        yearly = quantity * (info.power_w / 1000 * 8760 * 0.15 + info.maintenance_cad)
        for column, rate in ((9, 0.05), (10, 0.03), (11, 0.08)):  # year by year, not the closed formula
            value = initial + sum(yearly / (1 + rate) ** year for year in range(1, 26))
            value += sum(initial / (1 + rate) ** year for year in range(info.life, 25, info.life))
            assert lifecycle[name][column] == pytest.approx(value)

    dash = book["Executive Dashboard"]
    assert dash["B6"].value == 50
    assert dash["B9"].value == sum(row["score"] >= 60 for row in rows)
    assert dash["B10"].value == sum(row["due"] < model.ANALYSIS_DATE for row in rows)
    assert dash["I16"].value == "OK" and book["Lifecycle Cost Analysis"]["D20"].value == "OK"
    classes = Counter(row["class"] for row in rows)
    assert [dash[f"E{6 + i}"].value for i in range(4)] == [classes[c] for c in ("Critical", "High", "Medium", "Low")]
