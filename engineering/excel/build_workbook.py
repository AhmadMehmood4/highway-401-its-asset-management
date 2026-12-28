"""Build ITS_Asset_Management_and_Maintenance.xlsx.

    python engineering/excel/build_workbook.py

Every result is an Excel formula. Excel recalculates the file when it opens.
--cache FILE fills in previously calculated values, so previews are not blank.
--check swaps new functions (XLOOKUP and others) for older equivalents, so
LibreOffice can calculate the file independently for testing.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.assets import ANALYSIS_DATE, CAD_PER_USD, ESCALATION, REPAIR_SHARE, TYPES_FILE, WEIGHTS, read  # noqa: E402

NAME = "ITS_Asset_Management_and_Maintenance.xlsx"
LABEL = "CONCEPTUAL STUDENT INVENTORY. Not MTO data. Conditions, dates and costs are simulated or estimated."
NAVY, GREY, PALE, INPUT = "#1F3864", "#595959", "#EEF2F8", "#FFF9E5"
DASH, REG, INS, PRI, PM, LCC, BUD, TEC, REF = (
    "Executive Dashboard", "Asset Register", "Inspection Register", "Maintenance Priority Model",
    "Preventive Maintenance Schedule", "Lifecycle Cost Analysis", "Budget Planning",
    "Technology Evaluation", "Assumptions and References")
CLASSES = ["Critical", "High", "Medium", "Low"]
ACTIONS = ["Replace", "Repair", "Service", "Monitor"]
CRITERIA = [("Safety impact", "safety", "w_safety"), ("Operational criticality", "criticality", "w_criticality"),
            ("Condition deterioration", "condition", "w_condition"), ("Failure likelihood", "likelihood", "w_likelihood"),
            ("Maintenance urgency", "urgency", "w_urgency")]


# Text columns that follow a number get a small indent, so the two do not touch.
INDENT = {"Status", "Finding", "Class", "Action", "Compliance", "Timing", "Responsible", "Parent", "Priority class",
          "Inspection status", "Unit", "Capital source", "Life source", "O&M and inspection source", "Maintenance activity"}


class Builder:
    """Small layer over XlsxWriter for formats, cached values and tables."""

    def __init__(self, path: Path, cache: dict, check: bool):
        self.book = xlsxwriter.Workbook(path, {"use_future_functions": True})
        self.cache, self.check, self._formats = cache, check, {}
        self.book.set_calc_mode("auto")

    def fmt(self, **options):
        key = json.dumps(options, sort_keys=True)
        if key not in self._formats:
            base = {"font_name": "Arial", "font_size": 10, "valign": "vcenter"}
            self._formats[key] = self.book.add_format({**base, **options})
        return self._formats[key]

    def sheet(self, name: str, title: str, note: str, widths: list[float]):
        ws = self.book.add_worksheet(name)
        ws.hide_gridlines(2)
        for column, width in enumerate(widths):
            ws.set_column(column, column, width, self.fmt())
        ws.write(0, 0, title, self.fmt(bold=True, font_size=16, font_color=NAVY))
        ws.write(1, 0, note, self.fmt(font_color=GREY))
        ws.write(2, 0, LABEL, self.fmt(font_color="#9C0006", bold=True))
        ws.set_landscape()
        ws.fit_to_pages(1, 0)
        ws.set_paper(1)
        return ws

    def f(self, ws, row: int, col: int, formula: str, fmt=None, dynamic: list | None = None):
        """Write a formula with its cached value. dynamic = the values a spilled result shows."""
        value = self.cache.get(f"{ws.name}!{xl_rowcol_to_cell(row, col)}", 0)
        if dynamic is not None:
            if self.check:
                return
            last = row + max(len(dynamic), 1) - 1
            ws.write_dynamic_array_formula(row, col, last, col, formula, fmt, dynamic[0] if dynamic else "")
            for offset, item in enumerate(dynamic[1:], 1):
                ws.write(row + offset, col, item, fmt)
            return
        ws.write_formula(row, col, formula, fmt, "" if value is None else value)

    def lookup(self, key: str, keys: str, values: str, missing: str = '"Not found"') -> str:
        """XLOOKUP in the delivered file, INDEX/MATCH in the check file."""
        if self.check:
            return f"IFERROR(INDEX({values},MATCH({key},{keys},0)),{missing})"
        return f"XLOOKUP({key},{keys},{values},{missing})"

    def table(self, ws, row: int, name: str, columns: list[dict], rows: list[list]):
        """Write a table. A column is an input unless it has a formula. [@X] means this row."""
        last = row + len(rows)
        ws.add_table(row, 0, last, len(columns) - 1, {
            "name": name, "style": "Table Style Light 1", "columns": [
                {"header": c["h"], "header_format": self.fmt(
                    bold=True, font_color="white", bg_color=NAVY if "f" not in c else "#44546A",
                    text_wrap=True, border=1, border_color="#FFFFFF"),
                 # Lets Excel fill the formula down when a row is added.
                 **({"formula": expand(c["f"], name)} if c.get("f") and name != "tblBudget" else {})} for c in columns]})
        ws.set_row(row, 42)
        for r, values in enumerate(rows, row + 1):
            for c, column in enumerate(columns):
                number = {"num_format": column["n"]} if "n" in column else {}
                if column["h"] in INDENT or (name == "tblBudget" and column["h"] == "Asset ID"):
                    number["indent"] = 1
                if column.get("wrap"):
                    number["text_wrap"] = True
                if "f" in column:
                    formula = expand(column["f"], name)
                    self.f(ws, r, c, formula, self.fmt(**number))
                else:
                    style = self.fmt(font_color="#0000FF", **number)
                    value = values[c]
                    if isinstance(value, date):
                        ws.write_datetime(r, c, value, style)
                    elif value in ("", None):
                        ws.write_blank(r, c, None, style)
                    else:
                        ws.write(r, c, value, style)
        return row + 1, last


def expand(formula: str, table: str) -> str:
    """Turn [@Column] into Table[[#This Row],[Column]]."""
    out, rest = "=", formula
    while "[@" in rest:
        before, after = rest.split("[@", 1)
        column, rest = after.split("]", 1)
        out += f"{before}{table}[[#This Row],[{column}]]"
    return out + rest


def build(path: Path, cache: dict | None = None, check: bool = False) -> None:
    """Create the workbook."""
    cache = cache or {}
    b = Builder(path, cache, check)
    book, fmt = b.book, b.fmt
    with open(TYPES_FILE, newline="", encoding="utf-8") as handle:
        types = list(csv.DictReader(handle))
    assets, inspections = read("assets"), read("inspections")
    maintenance = {row["asset_id"]: row["last_maintenance"] for row in read("maintenance")}
    n = len(assets)
    money, date_f, pct, one = "$#,##0;($#,##0);-", "yyyy-mm-dd", "0.0%", "0.0"
    head = fmt(bold=True, font_color="white", bg_color=NAVY, text_wrap=True)
    head_right = fmt(bold=True, font_color="white", bg_color=NAVY, text_wrap=True, align="right")
    section = fmt(bold=True, font_size=12, font_color=NAVY)
    note = fmt(font_color=GREY, text_wrap=True, valign="top")

    def inp(**options):
        return fmt(font_color="#0000FF", bg_color=INPUT, border=1, border_color="#D9D9D9", **options)

    sheets = {
        DASH: b.sheet(DASH, "Executive dashboard", "All figures update from the other sheets.", [30, 13, 13, 13, 13, 13, 3, 24, 15, 15, 15, 15]),
        REG: b.sheet(REG, "Asset register", "Dark blue headers and blue text are inputs. Grey headers are calculated.",
                     [13, 25, 42, 9, 11, 8, 10, 12, 9, 9, 9, 8, 10, 10, 14, 11, 12, 12, 12, 11, 13, 13, 13]),
        INS: b.sheet(INS, "Inspection register", "Add new inspections at the bottom. The latest date for each asset sets its condition.",
                     [13, 25, 13, 11, 30, 18, 13, 13, 16]),
        PRI: b.sheet(PRI, "Maintenance priority model", "Score = 100 x (weighted average of five 1 to 5 scores - 1) / 4. Change the yellow weights to test them.",
                     [25, 25, 12, 12, 13, 12, 12, 11, 11, 8] + [13] * 10),
        PM: b.sheet(PM, "Preventive maintenance schedule", "One recurring activity per asset. Timing is calculated from the analysis date.",
                    [13, 25, 48, 11, 13, 13, 10, 12, 24, 13, 12]),
        LCC: b.sheet(LCC, "Lifecycle cost analysis", "Present value of owning each asset type over the study period. Change the yellow cells.",
                     [30, 10, 13, 13, 13, 13, 9, 12, 14, 14, 14, 14, 14]),
        BUD: b.sheet(BUD, "Budget planning", "Each scenario funds assets in order until the money runs out, skipping any that do not fit.",
                     [30, 14, 14, 14, 13, 13, 13, 13, 13, 13, 13]),
        TEC: b.sheet(TEC, "Technology evaluation", "Scores are entered in Phase 5, each with its evidence. Blank cells are not yet scored.",
                     [34, 12, 18, 18, 18, 18, 60]),
        REF: b.sheet(REF, "Assumptions and references", "Change values here and the whole workbook follows.",
                     [30, 8, 10, 15, 38, 13, 11, 34, 10, 10, 12, 34, 46, 9, 9, 14, 14]),
    }

    # ------------------------------------------------ Assumptions (written first, used everywhere)
    ws = sheets[REF]
    ws.write(4, 0, "Global inputs", section)
    globals_ = [
        ("Analysis date", "AnalysisDate", ANALYSIS_DATE, date_f, "Fixed, so results can be repeated. Enter =TODAY() for live use"),
        ("CAD per USD", "CadPerUsd", CAD_PER_USD, "0.00", "Assumed, not looked up. Check the current Bank of Canada rate"),
        ("Cost escalation, 2020 to 2026", "Escalation", ESCALATION, "0.00", "Assumed. Check against a Statistics Canada construction index"),
        ("Repair cost, share of replacement", "RepairShare", REPAIR_SHARE, "0%", "Judgement"),
        ("Electricity price, CAD per kWh", "EnergyPrice", 0.15, "0.00", "Assumed. Replace with a local utility rate"),
        ("Critical threshold", "T_Critical", 80, "0", "Conceptual band for this project"),
        ("High threshold", "T_High", 60, "0", "Conceptual band for this project"),
        ("Medium threshold", "T_Medium", 40, "0", "Conceptual band for this project"),
    ]
    for i, (label, name, value, style, why) in enumerate(globals_, 5):
        ws.write(i, 0, label, fmt())
        ws.merge_range(i, 1, i, 2, "", inp(num_format=style))
        if isinstance(value, date):
            ws.write_datetime(i, 1, value, inp(num_format=style))
        else:
            ws.write_number(i, 1, value, inp(num_format=style))
        ws.write(i, 3, why, fmt(font_color=GREY))
        book.define_name(name, f"='{REF}'!$B${i + 1}")
    ws.write(14, 0, "Unit values by asset type", section)
    columns = [{"h": "Type"}, {"h": "Code"}, {"h": "Service life"}, {"h": "Capital USD 2020", "n": "#,##0"},
               {"h": "Capital source", "wrap": 1}, {"h": "O&M USD per year", "n": "#,##0"}, {"h": "Average watts"},
               {"h": "Life source", "wrap": 1}, {"h": "Safety impact"}, {"h": "Inspection months"}, {"h": "Unit"},
               {"h": "O&M and inspection source", "wrap": 1}, {"h": "Maintenance activity", "wrap": 1},
               {"h": "Hours"}, {"h": "Visits per year"},
               {"h": "Replacement CAD", "n": money, "f": "[@Capital USD 2020]*CadPerUsd*Escalation"},
               {"h": "Maintenance CAD", "n": money, "f": "[@O&M USD per year]*CadPerUsd*Escalation"}]
    rows = [[t["asset_type"], t["code"], int(t["service_life_years"]), float(t["capital_usd2020"]), t["capital_basis"],
             float(t["om_usd"]), float(t["avg_power_w"]), t["life_basis"], int(t["safety_impact"]),
             int(t["inspection_months"]), t["unit"], f"O&M: {t['om_basis']}. Inspection: {t['inspection_basis']}",
             t["pm_activity"], float(t["pm_hours"]), 1, None, None] for t in types]
    first, last = b.table(ws, 15, "tblTypes", columns, rows)
    for r in range(first, last + 1):
        ws.set_row(r, 40)
    ws.data_validation(first, 8, last, 8, {"validate": "integer", "criteria": "between", "minimum": 1, "maximum": 5})
    r = last + 2
    blocks = [
        ("How each score is set", [
            "Safety impact: by asset type, from the table above. Judgement: how directly a failure could mislead or endanger drivers.",
            "Operational criticality: entered for each asset. One point is added where traffic exceeds 400,000 vehicles a day.",
            "Condition deterioration: 6 minus the latest condition score. Condition 5 is as new and 1 is failed.",
            "Failure likelihood: share of service life used. Under 25% = 1, under 50% = 2, under 75% = 3, under 100% = 4, otherwise 5.",
            "Maintenance urgency: next inspection more than 90 days overdue = 5, overdue = 4, due in 30 days = 3, in 90 days = 2, later = 1."]),
        ("How the action is chosen", [
            "Replace: condition 1, or condition 2 with no service life left.",
            "Repair: condition 2 with life remaining. Service: condition 3, or past its service life but still in fair condition.",
            "Monitor: everything else. Age alone never triggers replacement."]),
        ("Limitations", [
            "Every asset is conceptual. Conditions, dates and statuses are simulated from a fixed random seed.",
            "Condition and failure likelihood both worsen with age, so old assets are partly counted twice. The sensitivity test shows the effect.",
            "Costs are planning values. They exclude traffic control, engineering, taxes, sign structures and camera poles.",
            "Routine service lowers the score only through urgency, so the model understates its benefit. Some service work shows a reduction of zero.",
            "A lower risk score in the budget sheet is a change in this model. It is not a measured safety improvement.",
            "Ramp metering is left out, because no public source confirmed it in this corridor."]),
        ("Definitions", [
            "Availability: share of assets not marked Out of service.  High-risk: priority class Critical or High.",
            "AADT: average vehicles per day over a year.  LHRS: MTO's Linear Highway Referencing System.",
            "Position: kilometres west of the section's MTO base point."]),
        ("References", [
            "[R1] US DOT ITS Costs Database, roadside detection. https://www.itskrs.its.dot.gov/costs/adjusted/rsd",
            "[R2] US DOT ITS Costs Database, roadside information. https://www.itskrs.its.dot.gov/costs/adjusted/rsi",
            "[R3] US DOT ITS Costs Database, telecommunications. https://www.itskrs.its.dot.gov/costs/adjusted/rstc",
            "[R4] Caltrans, Replacing ITS Field Elements: survey of state practice, January 2016. https://dot.ca.gov/-/media/dot-media/programs/research-innovation-system-information/documents/preliminary-investigations/replacing-its-field-elements-pi-a11y.pdf",
            "[R5] FHWA, Maintenance Procedures for ITS Devices, Appendix B. https://ops.fhwa.dot.gov/docs/tmsmaintcptandplans/appendix-b.htm",
            "[R6] MTO Traffic Volumes 1988-2024 and Linear Highway Referencing System. Open Government Licence - Ontario for the Data Catalogue file."])]
    for title, lines in blocks:
        ws.write(r, 0, title, section)
        for line in lines:
            r += 1
            ws.write_string(r, 0, line, fmt())
        r += 2
    ws.freeze_panes(4, 1)

    # ------------------------------------------------ Inspection register
    ws = sheets[INS]
    columns = [{"h": "Asset ID"}, {"h": "Type", "f": b.lookup("[@Asset ID]", "tblAssets[Asset ID]", "tblAssets[Type]")},
               {"h": "Date", "n": date_f}, {"h": "Condition"}, {"h": "Finding"},
               {"h": "Action at inspection", "f": 'IFS([@Condition]=1,"Replace",[@Condition]=2,"Repair",[@Condition]=3,"Service",TRUE,"Monitor")'},
               {"h": "Next due", "n": date_f, "f": "EDATE([@Date]," + b.lookup("[@Type]", "tblTypes[Type]", "tblTypes[Inspection months]", "12") + ")"},
               {"h": "Previous", "n": f"{date_f};;-", "f": 'MAXIFS(tblInspections[Date],tblInspections[Asset ID],[@Asset ID],tblInspections[Date],"<"&[@Date])'},
               {"h": "Compliance", "f": 'IF([@Previous]=0,"First record",IF([@Date]<=EDATE([@Previous],' + b.lookup("[@Type]", "tblTypes[Type]", "tblTypes[Inspection months]", "12") + '),"On time","Late"))'}]
    rows = [[i["asset_id"], None, date.fromisoformat(i["inspection_date"]), int(i["condition_score"]), i["finding"], *[None] * 4]
            for i in inspections]
    first, last = b.table(ws, 4, "tblInspections", columns, rows)
    ws.freeze_panes(5, 1)
    ws.data_validation(first, 3, last + 200, 3, {"validate": "list", "source": [1, 2, 3, 4, 5]})
    ws.data_validation(first, 0, last + 200, 0, {"validate": "list", "source": "=AssetIDs"})
    ws.conditional_format(first, 3, last, 3, {"type": "3_color_scale", "min_color": "#F4B183", "mid_color": "#FFE699", "max_color": "#A9D18E"})
    ws.conditional_format(first, 8, last, 8, {"type": "cell", "criteria": "==", "value": '"Late"', "format": book.add_format({"font_color": "#9C0006", "bold": True})})

    # ------------------------------------------------ Asset register
    ws = sheets[REG]
    get = lambda col, default="0": b.lookup("[@Type]", "tblTypes[Type]", f"tblTypes[{col}]", default)
    columns = [{"h": "Asset ID"}, {"h": "Type"}, {"h": "Name"}, {"h": "Section"}, {"h": "Direction"}, {"h": "LHRS"},
               {"h": "Position (km)", "n": "0.00"}, {"h": "Parent"}, {"h": "Install year"}, {"h": "Length (km)", "n": "0.000"},
               {"h": "Criticality"},
               {"h": "Age", "f": "YEAR(AnalysisDate)-[@Install year]"},
               {"h": "Service life", "f": get("Service life")},
               {"h": "Remaining life", "n": "0;[Red]-0;0", "f": "[@Service life]-[@Age]"},
               {"h": "Status"},
               {"h": "Condition", "f": "SUMIFS(tblInspections[Condition],tblInspections[Asset ID],[@Asset ID],tblInspections[Date],[@Last inspection])"},
               {"h": "Last inspection", "n": date_f, "f": "MAXIFS(tblInspections[Date],tblInspections[Asset ID],[@Asset ID])"},
               {"h": "Next inspection", "n": date_f, "f": "EDATE([@Last inspection]," + get("Inspection months", "12") + ")"},
               {"h": "Inspection status", "f": 'IF([@Next inspection]<AnalysisDate,"Overdue",IF([@Next inspection]<=AnalysisDate+30,"Due soon","Current"))'},
               {"h": "Priority class", "f": b.lookup("[@Asset ID]", "tblPriority[Asset ID]", "tblPriority[Class]")},
               {"h": "Action", "f": 'IFS([@Condition]=1,"Replace",AND([@Condition]=2,[@Remaining life]<=0),"Replace",[@Condition]=2,"Repair",OR([@Condition]=3,[@Remaining life]<=0),"Service",TRUE,"Monitor")'},
               {"h": "Annual maintenance", "n": money, "f": get("Maintenance CAD") + "*IF([@Length (km)]=\"\",1,[@Length (km)])"},
               {"h": "Replacement cost", "n": money, "f": get("Replacement CAD") + "*IF([@Length (km)]=\"\",1,[@Length (km)])"}]
    # Parentheses are fine in table names, but not inside the [@...] shorthand used here.
    for column in columns:
        column["h"] = column["h"].replace("Length (km)", "Length km").replace("Position (km)", "Position km")
        if "f" in column:
            column["f"] = column["f"].replace("Length (km)", "Length km")
    rows = [[a["asset_id"], a["asset_type"], a["asset_name"], a["section_id"], a["direction"], int(a["lhrs"]),
             float(a["lhrs_offset_km"]), a["parent_asset_id"], int(a["install_year"]),
             float(a["length_km"]) if a["length_km"] else "", int(a["criticality"]), None, None, None,
             a["operational_status"], *[None] * 8] for a in assets]
    first, last = b.table(ws, 4, "tblAssets", columns, rows)
    book.define_name("AssetIDs", f"='{REG}'!$A${first + 1}:$A${last + 1}")
    book.define_name("TypeList", f"='{REF}'!$A$17:$A${16 + len(types)}")
    ws.freeze_panes(5, 1)
    for col, source in ((1, "=TypeList"), (3, [f"S{i}" for i in range(1, 10)]), (4, ["Eastbound", "Westbound", "Both"]),
                        (10, [1, 2, 3, 4, 5]), (14, ["Operational", "Degraded", "Out of service"])):
        ws.data_validation(first, col, last + 100, col, {"validate": "list", "source": source})
    ws.data_validation(first, 8, last + 100, 8, {"validate": "integer", "criteria": "between", "minimum": 1990, "maximum": 2035,
                                                "error_message": "Enter a year from 1990 to 2035"})
    shades = {"Critical": ("#F4B6B6", "#7F0000"), "High": ("#F8CBAD", "#833C0B"), "Medium": ("#FFE699", "#594300"), "Low": ("#C6E0B4", "#274E13")}

    def class_colours(sheet, r1, c, r2):
        for label, (back, front) in shades.items():
            sheet.conditional_format(r1, c, r2, c, {"type": "cell", "criteria": "==", "value": f'"{label}"',
                                                    "format": book.add_format({"bg_color": back, "font_color": front})})

    def flag(sheet, r1, c, r2, text):
        sheet.conditional_format(r1, c, r2, c, {"type": "cell", "criteria": "==", "value": f'"{text}"',
                                                "format": book.add_format({"font_color": "#9C0006", "bold": True})})
    class_colours(ws, first, 19, last)
    flag(ws, first, 18, last, "Overdue")
    flag(ws, first, 14, last, "Out of service")
    ws.conditional_format(first, 15, last, 15, {"type": "3_color_scale", "min_color": "#F4B183", "mid_color": "#FFE699", "max_color": "#A9D18E"})

    # ------------------------------------------------ Priority model
    ws = sheets[PRI]
    for c, title in enumerate(["Criterion", "How it is scored", "Weight"]):
        ws.write(4, c, title, head)
    how = ["By asset type", "Entered per asset", "6 - latest condition", "Share of life used", "Days to next inspection"]
    for i, (label, key, name) in enumerate(CRITERIA):
        ws.write(5 + i, 0, label, fmt())
        ws.write(5 + i, 1, how[i], fmt(font_color=GREY))
        ws.write(5 + i, 2, WEIGHTS[key], inp(num_format="0%"))
        book.define_name(name, f"='{PRI}'!$C${6 + i}")
    ws.write(10, 0, "Total", fmt(bold=True))
    b.f(ws, 10, 2, "=SUM(C6:C10)", fmt(bold=True, num_format="0%", top=1))
    b.f(ws, 10, 3, '=IF(ROUND(C11,6)=1,"OK","Weights must add to 100%")', fmt(bold=True, indent=1))
    book.define_name("Weights", f"='{PRI}'!$C$6:$C$10")

    # Sensitivity: each weight up or down 10 points, the others rescaled.
    top = 4
    ws.write(top, 4, "Sensitivity", head)
    scenario_names = [f"{label.split()[0]} {sign}10" for label, *_ in CRITERIA for sign in ("+", "-")]
    start_col = 10
    ws.write(3, start_col, "Weights used in each sensitivity test. The change is 10 percentage points, and no weight goes below zero.", fmt(font_color=GREY))
    for s, title in enumerate(scenario_names):
        col, letter = start_col + s, xl_col_to_name(start_col + s)
        target, sign = s // 2, 1 if s % 2 == 0 else -1
        ws.write(4, col, title, head)
        changed = f"MAX(0,$C${6 + target}{'+' if sign > 0 else '-'}0.1)"
        for i in range(5):
            formula = f"={changed}" if i == target else f"=$C${6 + i}*(1-{changed})/(1-$C${6 + target})"
            b.f(ws, 5 + i, col, formula, fmt(num_format="0.0%"))
        b.f(ws, 10, col, f"=SUM({letter}6:{letter}10)", fmt(num_format="0.0%", bold=True, top=1))
        b.f(ws, 11, col, f'=SUMPRODUCT((tblPriority[Rank]<=10)*(RANK(tblPriority[{title}],tblPriority[{title}])<=10))',
            fmt(bold=True))
        b.f(ws, 12, col, f'=SUMPRODUCT(--(tblPriority[{title}]>=T_High))', fmt(bold=True))
    ws.write(11, 4, "Base top 10 still in the top 10", fmt())
    ws.write(12, 4, "Assets scored High or Critical", fmt())
    ws.write(4, 8, "Base", head_right)
    b.f(ws, 12, 8, "=COUNTIFS(tblPriority[Score],\">=\"&T_High)", fmt(bold=True))
    ws.write(13, 0, "Scores for every asset", section)
    used = "([@Age]/[@Life])"
    columns = [{"h": "Asset ID", "f": None}, {"h": "Type", "f": b.lookup("[@Asset ID]", "tblAssets[Asset ID]", "tblAssets[Type]")},
               {"h": "Safety", "f": b.lookup("[@Type]", "tblTypes[Type]", "tblTypes[Safety impact]", "0")},
               {"h": "Criticality", "f": b.lookup("[@Asset ID]", "tblAssets[Asset ID]", "tblAssets[Criticality]", "0")},
               {"h": "Deterioration", "f": "6-" + b.lookup("[@Asset ID]", "tblAssets[Asset ID]", "tblAssets[Condition]", "0")},
               {"h": "Likelihood", "f": ""}, {"h": "Urgency", "f": ""},
               {"h": "Score", "n": one, "f": "ROUND(100*(SUMPRODUCT(TRANSPOSE(Weights),tblPriority[[#This Row],[Safety]:[Urgency]])-1)/4,2)"},
               {"h": "Class", "f": 'IFS([@Score]>=T_Critical,"Critical",[@Score]>=T_High,"High",[@Score]>=T_Medium,"Medium",TRUE,"Low")'},
               {"h": "Rank", "f": "RANK([@Score],tblPriority[Score])+COUNTIFS(INDEX(tblPriority[Score],1):[@Score],[@Score])-1"}]
    row_of = "MATCH([@Asset ID],tblAssets[Asset ID],0)"
    ratio = f"INDEX(tblAssets[Age],{row_of})/INDEX(tblAssets[Service life],{row_of})"
    days = f"INDEX(tblAssets[Next inspection],{row_of})-AnalysisDate"
    columns[5]["f"] = f"IFS({ratio}<0.25,1,{ratio}<0.5,2,{ratio}<0.75,3,{ratio}<1,4,TRUE,5)"
    columns[6]["f"] = f"IFS({days}<-90,5,{days}<0,4,{days}<=30,3,{days}<=90,2,TRUE,1)"
    # Plain products are easier to audit than array tricks, and need no Ctrl+Shift+Enter.
    parts = ["Safety", "Criticality", "Deterioration", "Likelihood", "Urgency"]
    columns[7]["f"] = "ROUND(100*(" + "+".join(f"[@{p}]*{name}" for p, (_, _, name) in zip(parts, CRITERIA)) + "-1)/4,2)"
    columns[0] = {"h": "Asset ID", "f": "INDEX(tblAssets[Asset ID],ROW()-ROW(tblPriority[[#Headers],[Asset ID]]))"}
    for s, title in enumerate(scenario_names):
        letter = xl_col_to_name(start_col + s)
        columns.append({"h": title, "n": one, "f": "ROUND(100*(" + "+".join(
            f"[@{p}]*{letter}${6 + i}" for i, p in enumerate(parts)) + "-1)/4,2)"})
    first, last = b.table(ws, 14, "tblPriority", columns, [[None] * len(columns)] * n)
    class_colours(ws, first, 8, last)
    ws.conditional_format(first, 7, last, 7, {"type": "data_bar", "bar_color": "#8FAADC", "bar_solid": True, "min_type": "num", "min_value": 0, "max_type": "num", "max_value": 100})
    ws.freeze_panes(15, 1)

    # ------------------------------------------------ Preventive maintenance
    ws = sheets[PM]
    t = lambda col, default="0": b.lookup("[@Type]", "tblTypes[Type]", f"tblTypes[{col}]", default)
    columns = [{"h": "Asset ID"}, {"h": "Type", "f": b.lookup("[@Asset ID]", "tblAssets[Asset ID]", "tblAssets[Type]")},
               {"h": "Activity", "wrap": 1, "f": t("Maintenance activity", '""')},
               {"h": "Every (months)".replace("(", "").replace(")", ""), "f": "12/" + t("Visits per year", "1")},
               {"h": "Last done", "n": date_f}, {"h": "Next due", "n": date_f, "f": "EDATE([@Last done],[@Every months])"},
               {"h": "Hours", "n": one, "f": t("Hours")},
               {"h": "Cost per visit", "n": money, "f": b.lookup("[@Asset ID]", "tblAssets[Asset ID]", "tblAssets[Annual maintenance]", "0") + "*[@Every months]/12"},
               {"h": "Responsible"}, {"h": "Completion"},
               {"h": "Timing", "f": 'IF([@Completion]="Complete","Complete",IF([@Next due]<AnalysisDate,"Overdue",IF([@Next due]<=AnalysisDate+30,"Due soon","Scheduled")))'}]
    role = {"FOC": "Fibre contractor", "NSW": "Network technician", "PWR": "Electrical contractor", "UPS": "Electrical contractor"}
    rows = [[a["asset_id"], None, None, None, date.fromisoformat(maintenance[a["asset_id"]]), None, None, None,
             role.get(a["asset_id"][:3], "ITS maintenance contractor"), "Open", None] for a in assets]
    first, last = b.table(ws, 4, "tblPM", columns, rows)
    for r in range(first, last + 1):
        ws.set_row(r, 27)
    ws.freeze_panes(5, 1)
    ws.data_validation(first, 9, last + 100, 9, {"validate": "list", "source": ["Open", "In progress", "Complete"]})
    ws.conditional_format(first, 0, last, 10, {"type": "formula", "criteria": f'=$K{first + 1}="Overdue"', "format": book.add_format({"bg_color": "#FBE5E5"})})

    # ------------------------------------------------ Lifecycle cost
    ws = sheets[LCC]
    for i, (label, name, value, style) in enumerate([("Discount rate", "DiscountRate", 0.05, "0.0%"), ("Study period (years)", "StudyYears", 25, "0")]):
        ws.write(4 + i, 0, label, fmt())
        ws.write(4 + i, 1, value, inp(num_format=style))
        book.define_name(name, f"='{LCC}'!$B${5 + i}")
    ws.write(4, 2, "Assumed real rate, before inflation", fmt(font_color=GREY))
    ws.write(5, 2, "Replacement happens at the end of each service life. No salvage value.", fmt(font_color=GREY))
    growth = "(1+{r})^-[@Service life]"

    def present_value(rate: str) -> str:
        yearly = f"IF({rate}=0,StudyYears,(1-(1+{rate})^-StudyYears)/{rate})"
        q = f"(1+{rate})^-[@Service life]"
        repl = f"IF([@Replacements]=0,0,IF({rate}=0,[@Replacements],{q}*(1-({q})^[@Replacements])/(1-{q})))"
        return f"[@Initial cost]+([@Operating per year]+[@Maintenance per year])*{yearly}+[@Initial cost]*{repl}"

    columns = [{"h": "Type", "f": "INDEX(tblTypes[Type],ROW()-ROW(tblLCC[[#Headers],[Type]]))"},
               {"h": "Quantity", "n": "0.0", "f": 'IF(' + t("Unit", '""') + '="per km",SUMIFS(tblAssets[Length km],tblAssets[Type],[@Type]),COUNTIFS(tblAssets[Type],[@Type]))'},
               {"h": "Unit cost", "n": money, "f": t("Replacement CAD")},
               {"h": "Initial cost", "n": money, "f": "[@Quantity]*[@Unit cost]"},
               {"h": "Operating per year", "n": money, "f": "[@Quantity]*" + t("Average watts") + "/1000*8760*EnergyPrice"},
               {"h": "Maintenance per year", "n": money, "f": "[@Quantity]*" + t("Maintenance CAD")},
               {"h": "Service life", "f": t("Service life")},
               {"h": "Replacements", "f": "ROUNDUP(StudyYears/[@Service life],0)-1"},
               {"h": "Undiscounted total", "n": money, "f": "[@Initial cost]*(1+[@Replacements])+([@Operating per year]+[@Maintenance per year])*StudyYears"},
               {"h": "Present value", "n": money, "f": present_value("DiscountRate")},
               {"h": "PV at 3%", "n": money, "f": present_value("0.03")},
               {"h": "PV at 8%", "n": money, "f": present_value("0.08")},
               {"h": "Present value per year", "n": money, "f": "[@Present value]*IF(DiscountRate=0,1/StudyYears,DiscountRate/(1-(1+DiscountRate)^-StudyYears))"}]
    first, last = b.table(ws, 7, "tblLCC", columns, [[None] * len(columns)] * len(types))
    ws.write(last + 1, 0, "Total", fmt(bold=True, top=1))
    for c in range(1, len(columns)):
        title = columns[c]["h"]
        if title in ("Quantity", "Unit cost", "Service life", "Replacements"):
            ws.write_blank(last + 1, c, None, fmt(top=1))
        else:
            b.f(ws, last + 1, c, f"=SUM(tblLCC[{title}])", fmt(bold=True, top=1, num_format=money))
    ws.write(last + 3, 0, "Check: initial cost equals register replacement cost", fmt())
    b.f(ws, last + 3, 3, '=IF(ABS(SUM(tblLCC[Initial cost])-SUM(tblAssets[Replacement cost]))<1,"OK","Does not match")', fmt(bold=True))
    chart = book.add_chart({"type": "bar"})
    chart.add_series({"name": "Present value (CAD)", "categories": [LCC, first, 0, last, 0], "values": [LCC, first, 9, last, 9], "fill": {"color": "#2F5597"}, "gap": 60})
    chart.set_title({"name": "Present value by asset type (CAD)", "name_font": {"name": "Arial", "size": 12}, "overlay": False})
    chart.set_legend({"none": True})
    chart.set_y_axis({"reverse": True, "num_font": {"name": "Arial"}})
    chart.set_x_axis({"num_format": "$#,##0", "major_gridlines": {"visible": True, "line": {"color": "#E0E0E0"}}, "num_font": {"name": "Arial"}})
    chart.set_size({"width": 760, "height": 320})
    ws.insert_chart(last + 5, 0, chart)

    # ------------------------------------------------ Budget
    ws = sheets[BUD]
    ws.write(4, 0, "Fund assets in order of", fmt())
    ws.write(4, 1, "Priority", inp())
    ws.data_validation(4, 1, 4, 1, {"validate": "list", "source": ["Priority", "Value"]})
    ws.write(4, 2, "Priority = highest score first. Value = most score reduction per dollar first.", fmt(font_color=GREY))
    book.define_name("BudgetMethod", f"='{BUD}'!$B$5")
    for c, title in enumerate(["", "Limited", "Baseline", "Enhanced"]):
        ws.write(6, c, title, head_right)
    names = ["Share of total need", "Available budget", "Cost of funded work", "Remaining budget", "Unfunded backlog",
             "Assets funded", "High-risk assets funded", "High-risk assets needing work", "Reduction in total risk score"]
    hdr = 18
    first, last = hdr + 1, hdr + n
    for i, label in enumerate(names):
        ws.write(7 + i, 0, label, fmt(bold=i in (2, 4, 8)))
    for s, share in enumerate((0.25, 0.5, 0.8)):
        c, letter = 1 + s, xl_col_to_name(1 + s)
        fund = f"tblBudget[{['Limited', 'Baseline', 'Enhanced'][s]}]"
        ws.write(7, c, share, inp(num_format="0%"))
        lines = [(f"={letter}8*SUM(tblBudget[Cost])", money), (f"=SUM({fund})", money), (f"={letter}9-{letter}10", money),
                 (f"=SUM(tblBudget[Cost])-{letter}10", money), (f'=COUNTIFS({fund},">0")', "0"),
                 (f'=SUMPRODUCT(({fund}>0)*(tblBudget[Score]>=T_High))', "0"),
                 ('=SUMPRODUCT((tblBudget[Cost]>0)*(tblBudget[Score]>=T_High))', "0"),
                 (f"=SUMPRODUCT(({fund}>0)*tblBudget[Reduction])/SUM(tblBudget[Score])", pct)]
        for i, (formula, style) in enumerate(lines):
            b.f(ws, 8 + i, c, formula, fmt(num_format=style, bold=i in (1, 3, 7)))
    ws.write(17, 0, "Funding order. Amounts under each scenario show the work that is funded.", section)
    look = lambda col: b.lookup("[@Asset ID]", "tblPriority[Asset ID]", f"tblPriority[{col}]", "0")
    reg = lambda col: b.lookup("[@Asset ID]", "tblAssets[Asset ID]", f"tblAssets[{col}]", "0")
    columns = [{"h": "Order", "f": "ROW()-ROW(tblBudget[[#Headers],[Order]])"}]
    columns += [{"h": s, "n": money, "f": f"IF(AND([@Cost]>0,[@Cost]<={xl_col_to_name(1 + i)}$9-SUM({xl_col_to_name(1 + i)}${hdr + 1}:{xl_col_to_name(1 + i)}@PREV@)),[@Cost],0)"}
                for i, s in enumerate(("Limited", "Baseline", "Enhanced"))]
    columns += [{"h": "Asset ID", "f": "INDEX(tblWork[Asset ID],MATCH([@Order],tblWork[Order],0))"},
                {"h": "Score", "n": one, "f": look("Score")}, {"h": "Class", "f": look("Class")},
                {"h": "Action", "f": reg("Action")},
                {"h": "Cost", "n": money, "f": "INDEX(tblWork[Cost],MATCH([@Order],tblWork[Order],0))"},
                {"h": "Reduction", "n": one, "f": "INDEX(tblWork[Reduction],MATCH([@Order],tblWork[Order],0))"}]
    write_budget(b, ws, hdr, columns, n)
    class_colours(ws, first, 6, last)
    ws.freeze_panes(hdr + 1, 0)
    for c in (1, 2, 3):
        ws.conditional_format(first, c, last, c, {"type": "cell", "criteria": ">", "value": 0, "format": book.add_format({"bg_color": "#DDEBF7"})})

    # Working table, to the right of the funding order.
    work_col = 12
    ws.write(17, work_col, "Working: cost, score reduction and funding key for each asset", section)
    ws.set_column(work_col, work_col + 6, 12, fmt())
    heads = ["Asset ID", "Action", "Cost", "Score after", "Reduction", "Key", "Order"]
    ws.add_table(hdr, work_col, last, work_col + 6, {"name": "tblWork", "style": "Table Style Light 1", "columns": [
        {"header": h, "header_format": fmt(bold=True, font_color="white", bg_color="#44546A", text_wrap=True)} for h in heads]})
    wreg = lambda col: b.lookup("[@Asset ID]", "tblAssets[Asset ID]", f"tblAssets[{col}]", "0")
    p = lambda col: f"INDEX(tblPriority[{col}],MATCH([@Asset ID],tblPriority[Asset ID],0))"
    after = ("ROUND(100*(" + f"{p('Safety')}*w_safety+{p('Criticality')}*w_criticality"
             f"+IFS([@Action]=\"Replace\",1,[@Action]=\"Repair\",2,TRUE,{p('Deterioration')})*w_condition"
             f"+IF([@Action]=\"Replace\",1,{p('Likelihood')})*w_likelihood"
             f"+IF([@Action]=\"Monitor\",{p('Urgency')},1)*w_urgency-1)/4,2)")
    formulas = ["INDEX(tblAssets[Asset ID],ROW()-ROW(tblWork[[#Headers],[Asset ID]]))", wreg("Action"),
                f'IFS([@Action]="Replace",{wreg("Replacement cost")},[@Action]="Repair",RepairShare*{wreg("Replacement cost")},[@Action]="Service",{wreg("Annual maintenance")},TRUE,0)',
                after, p("Score") + "-[@Score after]",
                'IF([@Cost]=0,-1,IF(BudgetMethod="Value",[@Reduction]/[@Cost],' + p("Score") + "))",
                "RANK([@Key],tblWork[Key])+COUNTIFS(INDEX(tblWork[Key],1):[@Key],[@Key])-1"]
    styles = [None, None, money, one, one, "0.0000", "0"]
    for r in range(first, last + 1):
        for c, formula in enumerate(formulas):
            b.f(ws, r, work_col + c, expand(formula, "tblWork"), fmt(**({"num_format": styles[c]} if styles[c] else {})))

    # ------------------------------------------------ Technology evaluation
    ws = sheets[TEC]
    criteria = [("Reliability", 0.25), ("Safety and operational suitability", 0.20), ("Lifecycle cost", 0.20),
                ("Maintainability", 0.15), ("Environmental suitability", 0.10), ("Infrastructure compatibility", 0.10)]
    r = 4
    for title, options in (("Vehicle detection", ["Inductive loop", "Microwave radar", "Video", "LiDAR"]),
                           ("Communication media", ["Fibre", "Cellular", "Point-to-point wireless"])):
        ws.write(r, 0, title, section)
        for c, text in enumerate(["Criterion", "Weight", *options]):
            ws.write(r + 1, c, text, head)
        ws.write(r + 1, 6, "Evidence (add in Phase 5)", head)
        for i, (name, weight) in enumerate(criteria):
            ws.write(r + 2 + i, 0, name, fmt())
            ws.write(r + 2 + i, 1, weight, inp(num_format="0%"))
            for c in range(len(options)):
                ws.write_blank(r + 2 + i, 2 + c, None, inp())
            ws.write_blank(r + 2 + i, 6, None, inp(text_wrap=True))
        ws.data_validation(r + 2, 2, r + 7, 1 + len(options), {"validate": "list", "source": [1, 2, 3, 4, 5]})
        ws.write(r + 8, 0, "Weighted score out of 5", fmt(bold=True, top=1))
        b.f(ws, r + 8, 1, f"=SUM(B{r + 3}:B{r + 8})", fmt(num_format="0%", top=1, bold=True))
        for c in range(len(options)):
            col = xl_col_to_name(2 + c)
            rng = f"{col}{r + 3}:{col}{r + 8}"
            b.f(ws, r + 8, 2 + c, f'=IF(COUNT({rng})<6,"Not scored",SUMPRODUCT($B${r + 3}:$B${r + 8},{rng}))', fmt(num_format="0.00", top=1, bold=True))
        r += 12
    ws.write(r, 0, "Industrial Ethernet is not listed as a rival to fibre. It is the networking standard used by the switches, and it can run over fibre or copper.", fmt(font_color=GREY))

    # ------------------------------------------------ Dashboard
    ws = sheets[DASH]
    kpis = [("Total assets", "=ROWS(tblAssets[Asset ID])", "0"),
            ("Availability", '=1-COUNTIFS(tblAssets[Status],"Out of service")/ROWS(tblAssets[Asset ID])', pct),
            ("Average condition (1 to 5)", "=AVERAGE(tblAssets[Condition])", "0.00"),
            ("High-risk assets (Critical or High)", '=SUM(COUNTIFS(tblPriority[Class],"Critical"),COUNTIFS(tblPriority[Class],"High"))', "0"),
            ("Overdue inspections", '=COUNTIFS(tblAssets[Inspection status],"Overdue")', "0"),
            ("Overdue maintenance", '=COUNTIFS(tblPM[Timing],"Overdue")', "0"),
            ("Annual maintenance cost", "=SUM(tblAssets[Annual maintenance])", money),
            ("Recommended replacement spending", '=SUMIFS(tblAssets[Replacement cost],tblAssets[Action],"Replace")', money),
            ("Replacement value of all assets", "=SUM(tblAssets[Replacement cost])", money)]
    ws.write(4, 0, "Key figures", head)
    ws.write(4, 1, "Value", head_right)
    for i, (label, formula, style) in enumerate(kpis):
        ws.write(5 + i, 0, label, fmt(bottom=1, bottom_color="#D9D9D9"))
        b.f(ws, 5 + i, 1, formula, fmt(bold=True, font_size=11, num_format=style, bottom=1, bottom_color="#D9D9D9"))
    for c, title in enumerate(["Priority", "Assets", "Work cost"]):
        ws.write(4, 3 + c, title, head_right if c else head)
    for i, label in enumerate(CLASSES):
        ws.write(5 + i, 3, label, fmt())
        b.f(ws, 5 + i, 4, f"=COUNTIFS(tblPriority[Class],D{6 + i})", fmt())
        b.f(ws, 5 + i, 5, f"=SUMIFS(tblBudget[Cost],tblBudget[Class],D{6 + i})", fmt(num_format=money))
    ws.write(10, 3, "Condition", head)
    ws.write(10, 4, "Assets", head_right)
    for i in range(5):
        ws.write(11 + i, 3, 5 - i, fmt(align="left"))
        b.f(ws, 11 + i, 4, f"=COUNTIFS(tblAssets[Condition],D{12 + i})", fmt())
    for c, title in enumerate(["Asset type", "Assets", "Avg condition", "High-risk", "Replacement value"]):
        ws.write(4, 7 + c, title, head_right if c else head)
    for i, row in enumerate(types):
        b.f(ws, 5 + i, 7, f"=INDEX(tblTypes[Type],{i + 1})", fmt())
        b.f(ws, 5 + i, 8, f"=COUNTIFS(tblAssets[Type],H{6 + i})", fmt())
        b.f(ws, 5 + i, 9, f'=IFERROR(AVERAGEIFS(tblAssets[Condition],tblAssets[Type],H{6 + i}),"-")', fmt(num_format="0.0"))
        b.f(ws, 5 + i, 10, f'=COUNTIFS(tblPriority[Type],H{6 + i},tblPriority[Score],">="&T_High)', fmt())
        b.f(ws, 5 + i, 11, f"=SUMIFS(tblAssets[Replacement cost],tblAssets[Type],H{6 + i})", fmt(num_format=money))
    end = 5 + len(types)
    ws.write(end, 7, "Total", fmt(bold=True, top=1))
    for c, style in ((8, "0"), (10, "0"), (11, money)):
        letter = xl_col_to_name(c)
        b.f(ws, end, c, f"=SUM({letter}6:{letter}{end})", fmt(bold=True, top=1, num_format=style))
    ws.write_blank(end, 9, None, fmt(top=1))
    ws.write(end + 1, 7, "Totals match the register", fmt())
    b.f(ws, end + 1, 8, f'=IF(AND(I{end + 1}=B6,ROUND(L{end + 1}-B14,0)=0,SUM(E6:E9)=B6,SUM(E12:E16)=B6),"OK","Check")', fmt(bold=True))

    def column_chart(title, cats, vals, colours, number="0", kind="column"):
        chart = book.add_chart({"type": kind})
        chart.add_series({"name": title, "categories": cats, "values": vals, "gap": 60, "fill": {"color": "#2F5597"},
                          "data_labels": {"value": True, "num_format": number, "font": {"name": "Arial", "size": 9}},
                          "points": [{"fill": {"color": colour}} for colour in colours] if colours else None})
        chart.set_title({"name": title, "name_font": {"name": "Arial", "size": 11}, "overlay": False})
        chart.set_legend({"none": True})
        value, category = ("set_x_axis", "set_y_axis") if kind == "bar" else ("set_y_axis", "set_x_axis")
        getattr(chart, value)({"visible": False, "major_gridlines": {"visible": False}})
        getattr(chart, category)({"num_font": {"name": "Arial", "size": 9}, **({"reverse": True} if kind == "bar" else {})})
        return chart

    c1 = column_chart("Assets by priority class", [DASH, 5, 3, 8, 3], [DASH, 5, 4, 8, 4], ["#A61C1C", "#E07B39", "#E3B505", "#6A994E"])
    c2 = column_chart("Assets by condition (5 = as new)", [DASH, 11, 3, 15, 3], [DASH, 11, 4, 15, 4], None)
    c3 = column_chart("Assets by type", [DASH, 5, 7, end - 1, 7], [DASH, 5, 8, end - 1, 8], None, kind="bar")
    c4 = book.add_chart({"type": "column", "subtype": "stacked"})
    for row, label, colour in ((9, "Funded", "#2F5597"), (11, "Unfunded", "#BFBFBF")):
        c4.add_series({"name": label, "categories": [BUD, 6, 1, 6, 3], "values": [BUD, row, 1, row, 3], "fill": {"color": colour}, "gap": 60})
    c4.set_title({"name": "Recommended work by budget scenario (CAD)", "name_font": {"name": "Arial", "size": 11}, "overlay": False})
    c4.set_legend({"position": "bottom", "font": {"name": "Arial"}})
    c4.set_y_axis({"num_format": "$#,##0", "major_gridlines": {"visible": True, "line": {"color": "#E0E0E0"}}, "num_font": {"name": "Arial", "size": 9}})
    for chart, cell, width in ((c1, "A19", 385), (c2, "D19", 300), (c3, "H19", 560), (c4, "A35", 690)):
        chart.set_size({"width": width, "height": 300})
        ws.insert_chart(cell, chart, {"object_position": 2})
    # Assets by category, chosen by the reader.
    ws.write(35, 7, "List assets of type", head)
    ws.write(35, 8, "Queue warning sign", inp())
    ws.merge_range(35, 8, 35, 10, "Queue warning sign", inp())
    ws.data_validation(35, 8, 35, 10, {"validate": "list", "source": "=TypeList"})
    for c, title in enumerate(["Asset ID", "Score", "Class", "Action", "Install year"]):
        ws.write(36, 7 + c, title, head_right if title == "Score" else head)
    ranked = cache.get("_ranked", {}).get("Queue warning sign", [])
    key = "SORTBY(FILTER({v},tblAssets[Type]=$I$36,\"None\"),FILTER(tblPriority[Score],tblPriority[Type]=$I$36,0),-1)"
    for c, values in enumerate(("tblAssets[Asset ID]", "tblPriority[Score]", "tblPriority[Class]", "tblAssets[Action]", "tblAssets[Install year]")):
        b.f(ws, 37, 7 + c, "=" + key.format(v=values), fmt(num_format=one) if c == 1 else fmt(align="left", indent=1 if c else 0),
            dynamic=[item[c] for item in ranked] or [""])
    ws.write(47, 7, "Sections with high-risk assets", head)
    b.f(ws, 48, 7, '=SORT(UNIQUE(FILTER(tblAssets[Section],(tblAssets[Priority class]="Critical")+(tblAssets[Priority class]="High"),"None")))',
        fmt(), dynamic=cache.get("_sections", [""]))
    ws.write(47, 8, "Top 10", head)
    for c, title in enumerate(["Score", "Action"]):
        ws.write(47, 9 + c, title, head_right if title == "Score" else head)
    for i in range(10):
        b.f(ws, 48 + i, 8, f"=INDEX(tblPriority[Asset ID],MATCH({i + 1},tblPriority[Rank],0))", fmt())
        b.f(ws, 48 + i, 9, f"=INDEX(tblPriority[Score],MATCH({i + 1},tblPriority[Rank],0))", fmt(num_format=one))
        b.f(ws, 48 + i, 10, f"=INDEX(tblAssets[Action],MATCH(I{49 + i},tblAssets[Asset ID],0))", fmt(indent=1))
    sheets[DASH].fit_to_pages(1, 1)
    sheets[DASH].activate()
    for name, colour in ((DASH, NAVY), (REF, "#BF9000"), (TEC, "#7F7F7F")):
        sheets[name].set_tab_color(colour)
    book.close()


def write_budget(b: Builder, ws, hdr: int, columns: list[dict], n: int) -> None:
    """The budget table needs the row above, so each row's formula is slightly different."""
    b.table(ws, hdr, "tblBudget", [{**c, "f": "0"} for c in columns], [[None] * len(columns)] * n)
    for r in range(hdr + 1, hdr + n + 1):
        for c, column in enumerate(columns):
            style = b.fmt(**({"num_format": column["n"]} if "n" in column else {}),
                          **({"indent": 1} if column["h"] in ("Asset ID", "Class", "Action") else {}))
            b.f(ws, r, c, expand(column["f"].replace("@PREV@", str(r)), "tblBudget"), style)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=Path(__file__).with_name(NAME))
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    build(args.out, json.loads(args.cache.read_text()) if args.cache else None, args.check)
    print(f"Wrote {args.out}")
