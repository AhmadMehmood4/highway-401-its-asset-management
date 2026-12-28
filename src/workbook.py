"""Build the ITS asset management workbook from the latest analysis outputs.

    python -m src.workbook            build engineering/excel/ITS_Highway401_Asset_Management.xlsx
    python -m src.workbook --check    build a copy with XLOOKUP replaced by INDEX/MATCH (for LibreOffice checks)

Python supplies observations and geometry. Every score, classification, total, check and schedule date
in the workbook is an Excel formula, so the user can change an input and see the effect.
Inputs the user has edited (weights, likelihoods, outage scenario, holidays, plan start) are read from
the existing workbook before it is rebuilt and carried over.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell

from src import schedule as schedule_model
from src import technology
from src.config import PROJECT_ROOT

ANALYSIS = PROJECT_ROOT / "outputs" / "analysis"
SECTIONS_CSV = PROJECT_ROOT / "data" / "reference" / "corridor_sections.csv"
RESEARCH = PROJECT_ROOT / "engineering" / "research" / "technology_review_sources.md"
REGISTERS = PROJECT_ROOT / "engineering" / "registers" / "registers.xlsx"
OUT = PROJECT_ROOT / "engineering" / "excel"
NAME = "ITS_Highway401_Asset_Management.xlsx"
TORONTO = ZoneInfo("America/Toronto")
INCIDENT, ROADWORK = "accidentsAndIncidents", "roadwork"

# ---------------------------------------------------------------- look
NAVY, INK, GREY, LINE, PAPER = "#1F3864", "#262626", "#6B6B6B", "#D9D9D9", "#F7F7F7"
CLASSES = {  # code: (name, header colour, light fill, meaning)
    "o": ("Observed", "#1F4E79", "#DDEBF7", "Official public data as published (Ontario 511, MTO). Not altered."),
    "d": ("Derived", "#375623", "#E2EFDA", "Calculated from observations by a documented method."),
    "a": ("Assumption", "#C55A11", "#FCE4D6", "Engineering judgement or a parameter chosen for this study."),
    "c": ("Conceptual", "#7030A0", "#EADCF4", "Proposed for study only. Not an existing or approved MTO asset."),
    "i": ("Input", "#7F6000", "#FFF2CC", "Editable cell. Change it and the workbook recalculates."),
}
INPUT_FONT = "#0000FF"
# Short counts, flags and codes are centred so they never run into the next text column.
CENTER = {"Order", "Views", "Views enabled", "Freeway interchange", "Out of service", "Section", "Cameras", "High criticality",
          "Events touching", "Incidents", "Roadwork in effect", "Roadwork scheduled later", "Roadwork other status", "Full closures",
          "Incident rate", "Exposure score", "Coverage score", "Interchange score", "Section incidents", "Incident score", "Criticality",
          "Priority rank", "Consequence", "Likelihood", "Risk score", "Risk level", "Inspection months", "Status", "Began before collection",
          "Active at end", "Full closure", "Located by", "Primary section", "Interval", "Visits in 24 months", "Covers corridor", "ID",
          "Score", "Basis", "Result", "In corridor", "Direction", "Feed", "HTTP", "Attempts", "Records kept", "Records received", "Value",
          "Incidents listed", "Roadwork listed", "Existing cameras", "Proposed detector stations", "Completeness %", "Class"}
CRIT_FILL = {"High": ("#F8CBAD", "#843C0C"), "Medium": ("#FFE699", "#7F6000"), "Low": ("#C6E0B4", "#375623")}


# ---------------------------------------------------------------- data
def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    return [] if rows and list(rows[0]) == ["no rows"] else rows


def num(value, default=None):
    try:
        return float(value) if value not in ("", None) else default
    except ValueError:
        return default


def truth(value) -> bool:
    return str(value).strip().lower() in ("true", "1", "yes")


def local(utc: str | None) -> datetime | None:
    """ISO UTC text to a naive Toronto datetime for Excel."""
    if not utc:
        return None
    moment = datetime.fromisoformat(utc.replace("Z", "+00:00"))
    return moment.astimezone(TORONTO).replace(tzinfo=None)


def research_sources() -> list[dict]:
    """T01 to T31 from the research file's markdown table."""
    rows = []
    if RESEARCH.exists():
        for line in RESEARCH.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 6 and re.fullmatch(r"T\d\d", cells[0]):
                rows.append({"id": cells[0], "title": cells[1], "publisher": cells[2], "date": cells[3],
                             "url": cells[4].split(" ")[0], "use": cells[5]})
    return rows


def register_sources() -> list[dict]:
    """S01 to S17 from the registers workbook."""
    if not REGISTERS.exists():
        return []
    from openpyxl import load_workbook
    rows = []
    for r in load_workbook(REGISTERS, read_only=True)["Sources"].iter_rows(min_row=5, values_only=True):
        if r[0] and str(r[0]).startswith("S"):
            rows.append({"id": r[0], "title": r[1] or "", "publisher": r[2] or "", "date": str(r[4] or ""),
                         "url": r[3] or "", "use": r[7] or r[6] or ""})
    return rows


def load_data() -> dict:
    summary_path = ANALYSIS / "summary.json"
    if not summary_path.exists():
        raise SystemExit("No analysis outputs yet. Run: python -m src.refresh")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    cameras = read_csv(ANALYSIS / "camera_register.csv")
    events = read_csv(ANALYSIS / "corridor_events.csv")
    return {
        "summary": summary,
        "sections": read_csv(SECTIONS_CSV),
        "cameras": cameras,
        "assets": sorted((c for c in cameras if truth(c["in_corridor"])), key=lambda c: num(c["chainage_km"], 0)),
        "events": events,
        "polls": read_csv(ANALYSIS / "poll_log.csv"),
        "gaps": read_csv(ANALYSIS / "polling_gaps.csv"),
        "active": read_csv(ANALYSIS / "active_events_by_poll.csv"),
        "road": read_csv(ANALYSIS / "road_conditions.csv"),
        "schedule": schedule_model.schedule(),
        "sources": register_sources() + research_sources(),
    }


# ---------------------------------------------------------------- carry over user inputs
def previous_inputs(path: Path) -> dict:
    """Read the user's edits from an existing workbook so a refresh does not erase them.

    Every editable parameter has an Excel name; per-camera inputs are read from the Assets table by Asset ID.
    """
    keep = {"names": {}, "assets": {}, "holidays": []}
    if not path.exists():
        return keep
    from openpyxl import load_workbook
    try:
        book = load_workbook(path, data_only=False)
    except Exception:  # unreadable: fall back to defaults
        return keep
    for name, defined in book.defined_names.items():
        try:
            destinations = list(defined.destinations)
        except Exception:
            continue
        for title, coord in destinations:
            if title not in book.sheetnames:
                continue
            if name == "Holidays":
                cells = book[title][coord.replace("$", "")]
                keep["holidays"] = [c.value for row in cells for c in row if c.value is not None]
            elif ":" not in coord:
                value = book[title][coord.replace("$", "")].value
                if value is not None and not (isinstance(value, str) and value.startswith("=")):
                    keep["names"][name] = value
    if "Assets" in book.sheetnames and "tblAssets" in book["Assets"].tables:
        ws = book["Assets"]
        cells = ws[ws.tables["tblAssets"].ref]
        header = [c.value for c in cells[0]]
        for row in cells[1:]:
            record = dict(zip(header, (c.value for c in row)))
            if record.get("Asset ID"):
                keep["assets"][record["Asset ID"]] = {k: record.get(k) for k in ("Out of service", "Likelihood")
                                                      if record.get(k) not in (None, "")}
    return keep


# ---------------------------------------------------------------- writer
class Book:
    """XlsxWriter with formats, cached values, classification-coloured tables and a data dictionary."""

    def __init__(self, path: Path, cache: dict, check: bool):
        self.wb = xlsxwriter.Workbook(path, {"use_future_functions": True, "strings_to_urls": False})
        self.cache, self.check, self._f = cache, check, {}
        self.dictionary: list[list] = []
        self.wb.set_calc_mode("auto")
        self.wb.set_properties({"title": "Highway 401 ITS Asset Management (student portfolio project)",
                                "author": "Ahmad (student)", "company": "Student portfolio project, not MTO",
                                "comments": "Built by src/workbook.py from Ontario 511 observations."})

    def fmt(self, **o):
        o = {k: v for k, v in o.items() if v is not None}
        key = json.dumps(o, sort_keys=True, default=str)
        if key not in self._f:
            self._f[key] = self.wb.add_format({"font_name": "Arial", "font_size": 10, "valign": "vcenter", "font_color": INK, **o})
        return self._f[key]

    def lookup(self, key: str, keys: str, values: str, missing: str = '""') -> str:
        if self.check:
            return f"IFERROR(INDEX({values},MATCH({key},{keys},0)),{missing})"
        return f"XLOOKUP({key},{keys},{values},{missing})"

    def formula(self, ws, row: int, col: int, text: str, style=None):
        key = f"{ws.name}!{xl_rowcol_to_cell(row, col)}"
        # With a recalculated cache, a missing key means the formula returned an empty string.
        value = self.cache.get(key, "" if self.cache else 0)
        text = text if text.startswith("=") else "=" + text
        ws.write_formula(row, col, text, style, "" if value is None else value)

    def sheet(self, name: str, title: str, subtitle: str, cls: str, widths: dict | None = None):
        ws = self.wb.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.set_tab_color(CLASSES[cls][1] if cls in CLASSES else NAVY)
        ws.set_column(0, 0, 2.5)
        ws.set_column(1, 40, 12, self.fmt())
        for col, width in (widths or {}).items():
            ws.set_column(col, col, width)
        ws.set_row(0, 8)
        ws.write(1, 1, title, self.fmt(bold=True, font_size=18, font_color=NAVY))
        ws.write(2, 1, subtitle, self.fmt(font_color=GREY, font_size=10))
        ws.write(3, 1, "STUDENT PORTFOLIO PROJECT. Not an MTO product, design or operational system.",
                 self.fmt(font_color="#9C0006", bold=True, font_size=8))
        ws.write_url(1, 14, "internal:Home!A1", self.fmt(font_color="#2F5597", underline=1, align="right"), string="Back to Home")
        ws.set_landscape()
        ws.set_paper(9)  # A4
        ws.fit_to_pages(1, 0)
        ws.set_margins(0.4, 0.4, 0.6, 0.6)
        ws.set_footer("&L&8Highway 401 ITS study (student project)&C&8&A&R&8Page &P of &N")
        return ws

    def section_title(self, ws, row: int, col: int, text: str, note: str = "", width: int = 12):
        ws.merge_range(row, col, row, col + width - 1, text, self.fmt(bold=True, font_size=12, font_color=NAVY, bottom=2, bottom_color=NAVY))
        if note:
            ws.merge_range(row + 1, col, row + 1, col + width - 1, note, self.fmt(font_color=GREY, font_size=9, text_wrap=True))
            ws.set_row(row + 1, 26 if len(note) > 140 else 15)

    def note(self, ws, row: int, col: int, text: str, width: int = 12, height: int = 30, cls: str | None = None):
        fill = CLASSES[cls][2] if cls else PAPER
        ws.merge_range(row, col, row, col + width - 1, text, self.fmt(text_wrap=True, font_size=9, bg_color=fill,
                                                                      border=1, border_color=LINE, valign="top"))
        ws.set_row(row, height)

    def table(self, ws, row: int, col: int, name: str, columns: list[dict], rows: list[dict],
              style: str = "Table Style Light 15", total: bool = False) -> tuple[int, int]:
        """Columns: h header, k row key, f formula ([@X] = this row), n number format, c class, w width,
        d description for the dictionary, u unit, v validation list. Returns (first data row, last data row)."""
        n = max(len(rows), 1)
        last = row + n
        spec = []
        for j, c in enumerate(columns):
            cls = c.get("c", "o")
            header = self.fmt(bold=True, font_color="white", bg_color=CLASSES[cls][1], text_wrap=True,
                              valign="vcenter", border=1, border_color="#FFFFFF", font_size=9)
            item = {"header": c["h"], "header_format": header}
            if c.get("f"):
                item["formula"] = expand(c["f"], name)
            spec.append(item)
            if c.get("w"):
                ws.set_column(col + j, col + j, c["w"])
            self.dictionary.append([ws.name, name, c["h"], CLASSES[cls][0], c.get("u", ""), c.get("d", "")])
        ws.add_table(row, col, last, col + len(columns) - 1, {"name": name, "style": style, "columns": spec})
        ws.set_row(row, 34)
        for r in range(n):
            data = rows[r] if rows else {}
            for j, c in enumerate(columns):
                cls = c.get("c", "o")
                options = {"num_format": c["n"]} if c.get("n") else {}
                if c.get("wrap"):
                    options["text_wrap"] = True
                if c.get("align"):
                    options["align"] = c["align"]
                elif c["h"] in CENTER:
                    options["align"] = "center"
                if cls == "i":
                    options.update(font_color=INPUT_FONT, bg_color=CLASSES["i"][2])
                style = self.fmt(**options)
                at = (row + 1 + r, col + j)
                if c.get("f"):
                    self.formula(ws, *at, expand(c["f"], name), style)
                    continue
                value = data.get(c["k"]) if c.get("k") else None
                if isinstance(value, str) and value.startswith("="):
                    self.formula(ws, *at, expand(value, name), style)
                elif isinstance(value, datetime):
                    ws.write_datetime(*at, value, style)
                elif isinstance(value, date):
                    ws.write_datetime(*at, datetime(value.year, value.month, value.day), style)
                elif value in (None, ""):
                    ws.write_blank(*at, None, style)
                elif isinstance(value, bool):
                    ws.write_boolean(*at, value, style)
                else:
                    ws.write(*at, value, style)
        for j, c in enumerate(columns):
            if c.get("v"):
                ws.data_validation(row + 1, col + j, last, col + j, {"validate": "list", "source": c["v"]})
        if total:  # a plain row under the table, with fully qualified references (works in Excel and LibreOffice)
            line = {"bold": True, "top": 2, "top_color": NAVY, "bg_color": "#F2F2F2"}
            for j, c in enumerate(columns):
                at = (last + 1, col + j)
                if j == 0:
                    ws.write(*at, "Total", self.fmt(**line))
                elif c.get("t") == "sum":
                    options = {**line, **({"num_format": c["n"]} if c.get("n") else {}), **({"align": c["align"]} if c.get("align") else {})}
                    self.formula(ws, *at, f"=SUBTOTAL(109,{name}[{c['h']}])", self.fmt(**options))
                else:
                    ws.write_blank(*at, None, self.fmt(**line))
        return row + 1, last

    def kpi(self, ws, row: int, col: int, label: str, formula: str, num_format: str, foot: str, cls: str, width: int = 3):
        light, dark = CLASSES[cls][2], CLASSES[cls][1]
        ws.merge_range(row, col, row, col + width - 1, label, self.fmt(font_size=9, font_color=GREY, bg_color="white",
                                                                         top=5, top_color=dark, left=1, right=1, left_color=LINE, right_color=LINE))
        ws.merge_range(row + 1, col, row + 1, col + width - 1, "", self.fmt(bg_color="white", left=1, right=1, left_color=LINE, right_color=LINE))
        self.formula(ws, row + 1, col, formula, self.fmt(bold=True, font_size=20, font_color=NAVY, num_format=num_format, bg_color="white",
                                                         align="left", left=1, left_color=LINE))
        ws.merge_range(row + 2, col, row + 2, col + width - 1, f"{foot}", self.fmt(font_size=8, font_color=dark, bg_color=light,
                                                                                   left=1, right=1, bottom=1, border_color=LINE, italic=True))

    def finish(self):
        self.wb.close()


def expand(formula: str, table: str) -> str:
    """[@Column] becomes Table[[#This Row],[Column]]; formulas always start with '='."""
    out, rest = "", formula.lstrip("=")
    while "[@" in rest:
        before, after = rest.split("[@", 1)
        column, rest = after.split("]", 1)
        out += f"{before}{table}[[#This Row],[{column}]]"
    return "=" + out + rest


# ---------------------------------------------------------------- parameters
# name, label, default, unit, class, basis, used in
PARAMS = [
    ("Criticality weights", None),
    ("W_Exposure", "Weight: traffic exposure", 0.30, "share", "a", "Study method (judgement). Tested in the Risk sheet by changing it.", "Assets"),
    ("W_Coverage", "Weight: coverage gap if the camera fails", 0.30, "share", "a", "Study method (judgement).", "Assets"),
    ("W_Interchange", "Weight: interchange role", 0.25, "share", "a", "Study method (judgement).", "Assets"),
    ("W_Incidents", "Weight: observed incidents in the section", 0.15, "share", "a", "Kept lowest: the observation period is short.", "Assets"),
    ("Scoring bands", None),
    ("Gap_B1", "Coverage gap band 1 (score 2 from)", 0.8, "km", "a", "Judgement: one interchange spacing is about 1 to 2 km in this corridor.", "Assets"),
    ("Gap_B2", "Coverage gap band 2 (score 3 from)", 1.6, "km", "a", "Judgement", "Assets"),
    ("Gap_B3", "Coverage gap band 3 (score 4 from)", 2.4, "km", "a", "Judgement", "Assets"),
    ("Gap_B4", "Coverage gap band 4 (score 5 from); also the coverage review trigger", 3.2, "km", "a", "Judgement", "Assets, Conceptual"),
    ("Inc_B1", "Incident band 1 (score 2 from)", 1, "count", "a", "Judgement", "Assets"),
    ("Inc_B2", "Incident band 2 (score 3 from)", 2, "count", "a", "Judgement", "Assets"),
    ("Inc_B3", "Incident band 3 (score 4 from)", 4, "count", "a", "Judgement", "Assets"),
    ("Inc_B4", "Incident band 4 (score 5 from)", 6, "count", "a", "Judgement", "Assets"),
    ("Near_Km", "Camera counts as 'at' an interchange within", 0.5, "km", "a", "Judgement", "Assets"),
    ("Score_Freeway", "Interchange score: freeway-to-freeway (400, Allen, 404/DVP)", 5, "score", "a", "Judgement: system interchanges carry the most turning traffic.", "Assets"),
    ("Score_Other", "Interchange score: arterial interchange", 3, "score", "a", "Judgement", "Assets"),
    ("Score_None", "Interchange score: between interchanges", 2, "score", "a", "Judgement", "Assets"),
    ("Thr_High", "Criticality High from score", 60, "0-100", "a", "Judgement", "Assets"),
    ("Thr_Medium", "Criticality Medium from score", 40, "0-100", "a", "Judgement", "Assets"),
    ("Maintenance and risk", None),
    ("Insp_High", "Inspection interval, High criticality", 6, "months", "a", "FHWA ITS device maintenance procedures (S17) list semi-annual camera checks; applied to High only.", "Assets, Maintenance"),
    ("Insp_Std", "Inspection interval, Medium and Low", 12, "months", "a", "Judgement: annual.", "Assets, Maintenance"),
    ("Cons_E1", "Consequence 2 from criticality score", 20, "0-100", "a", "Judgement: five equal bands.", "Assets, Risk"),
    ("Cons_E2", "Consequence 3 from", 40, "0-100", "a", "Judgement", "Assets, Risk"),
    ("Cons_E3", "Consequence 4 from", 60, "0-100", "a", "Judgement", "Assets, Risk"),
    ("Cons_E4", "Consequence 5 from", 80, "0-100", "a", "Judgement", "Assets, Risk"),
    ("Default_Likelihood", "Likelihood of failure when no condition data exists", 3, "1-5", "a", "Not assessed. 3 means unknown, not average. Replace per camera when inspection data exists.", "Assets, Risk"),
    ("Risk_Medium", "Risk Medium from (consequence x likelihood)", 8, "1-25", "a", "Judgement", "Assets, Risk"),
    ("Risk_High", "Risk High from", 15, "1-25", "a", "Judgement", "Assets, Risk"),
    ("Plan_Start", "Planning start date (maintenance and schedule)", date(2027, 5, 3), "date", "a", "Aligned with the co-op term start, for illustration.", "Maintenance, Schedule"),
    ("Analysis rules", None),
    ("Min_Incidents", "Minimum incidents before exposure rates are shown", 20, "count", "a", "Even at 20 the exact 95% Poisson interval is about -40% to +54% of the estimate; below it a rate says almost nothing.", "Corridor, Events"),
    ("Min_Durations", "Minimum completed incidents before duration statistics are shown", 10, "count", "a", "Judgement", "Events"),
    ("Poll_Minutes", "Event feed polling interval", 5, "minutes", "a", "Collector configuration (config/settings.toml).", "Data quality"),
    ("Misses_To_End", "Polls an event must be missing from to count as ended", 2, "polls", "a", "Assumption A04.", "Events"),
    ("Max_Offset", "Camera counts as on the corridor within", 0.6, "km", "a", "Judgement: the carriageways and ramps fit within this.", "Assets"),
    ("Extent_Min_Km", "Event line must overlap the corridor by at least", 0.5, "km", "a", "Or by half its length (next row). Avoids counting lines that only touch an end.", "Events"),
    ("Extent_Share", "...or this share of its own length", 0.5, "share", "a", "For short ramp closures.", "Events"),
    ("Span_Km", "Section listed as crossed by an event from", 0.2, "km", "a", "Judgement", "Events, Corridor"),
    ("Corridor geometry", None),
    ("Official_Length", "Corridor length, MTO sections", 15.951, "km", "o", "MTO Traffic Volumes CSV (S04), sum of nine sections.", "Corridor"),
    ("Line_Length", "Corridor line length estimated from camera positions", None, "km", "d", "Straight lines between interchange points; shorter than the road because it cuts curves. Used only for chainage and spacing.", "Assets"),
    ("Conceptual planning", None),
    ("Detector_Spacing", "Scenario: spacing of proposed detector stations", 0.8, "km", "c", "Scenario input only. Not an MTO standard; verify against MTO practice.", "Conceptual"),
]


def tech_name(matrix: str, index: int) -> str:
    return f"TW_{matrix}_{index}"


# ---------------------------------------------------------------- sheets
def build(path: Path, cache: dict | None = None, check: bool = False, keep: dict | None = None) -> None:
    data = load_data()
    keep = keep or {"names": {}, "assets": {}, "holidays": []}
    b = Book(path, cache or {}, check)
    order = [("Home", "o"), ("Dashboard", "d"), ("Corridor", "d"), ("Assets", "d"), ("Risk", "d"), ("Maintenance", "a"),
             ("Events", "o"), ("Roadwork", "o"), ("Road Conditions", "o"), ("Data Quality", "d"), ("Technology", "a"), ("Tech Evidence", "a"),
             ("Schedule", "c"), ("Conceptual", "c"), ("Assumptions", "a"), ("Dictionary", "o"), ("Sources", "o"),
             ("Data Cameras", "o"), ("Data Polls", "o"), ("Data Active", "d"), ("Windows", "d")]
    ctx = {"b": b, "data": data, "keep": keep}
    write_assumptions(ctx)
    write_corridor(ctx)
    write_assets(ctx)
    write_events(ctx)
    write_data_sheets(ctx)
    write_quality(ctx)
    write_risk(ctx)
    write_maintenance(ctx)
    write_roadwork(ctx)
    write_road(ctx)
    write_technology(ctx)
    write_schedule(ctx)
    write_conceptual(ctx)
    write_sources(ctx)
    write_dashboard(ctx)
    write_home(ctx, order)
    from src.analysis.windows401 import sheet
    sheet(b,data)
    write_dictionary(ctx)
    names = [n for n, _ in order]
    b.wb.worksheets_objs.sort(key=lambda w: names.index(w.name))
    for i, w in enumerate(b.wb.worksheets_objs):
        w.index = i
    b.wb.worksheets_objs[0].activate()
    b.finish()


def write_assumptions(ctx):
    b, data, keep = ctx["b"], ctx["data"], ctx["keep"]
    ws = b.sheet("Assumptions", "Assumptions and parameters",
                 "Every parameter used by a formula lives here, under an Excel name. Blue on yellow cells are inputs: change one and the workbook recalculates.",
                 "a", {1: 18, 2: 52, 3: 12, 4: 9, 5: 12, 6: 70, 7: 22})
    row = 5
    heads = ["Name", "Parameter", "Value", "Unit", "Class", "Basis or source", "Used in"]
    for j, h in enumerate(heads):
        ws.write(row, 1 + j, h, b.fmt(bold=True, font_color="white", bg_color=NAVY, border=1, border_color="white"))
    row += 1
    ctx["param_rows"] = {}
    for item in PARAMS:
        if item[1] is None:
            ws.merge_range(row, 1, row, 7, item[0], b.fmt(bold=True, font_color=NAVY, bg_color="#EDEDED"))
            row += 1
            continue
        name, label, default, unit, cls, basis, used = item
        if name == "Line_Length":
            default = data["summary"].get("line_length_km")
        editable = cls in ("a", "c")
        value = keep["names"].get(name, default) if editable else default  # derived values always come from the new data
        if isinstance(value, datetime):
            value = value.date()
        style = {"font_color": INPUT_FONT, "bg_color": CLASSES["i"][2]} if editable else {"bg_color": CLASSES[cls][2]}
        number = "yyyy-mm-dd" if unit == "date" else "0.00" if unit in ("share",) else "0.000" if unit == "km" else "General"
        ws.write(row, 1, name, b.fmt(font_name="Consolas", font_size=9, font_color=GREY))
        ws.write(row, 2, label, b.fmt(text_wrap=True))
        cell_style = b.fmt(num_format=number, border=1, border_color=LINE, **style)
        if isinstance(value, date):
            ws.write_datetime(row, 3, datetime(value.year, value.month, value.day), cell_style)
        else:
            ws.write(row, 3, value, cell_style)
        ws.write(row, 4, unit, b.fmt(font_color=GREY))
        ws.write(row, 5, CLASSES[cls][0], b.fmt(font_color=CLASSES[cls][1], bold=True))
        ws.write(row, 6, basis, b.fmt(text_wrap=True, font_size=9))
        ws.write(row, 7, used, b.fmt(font_size=9, font_color=GREY))
        b.wb.define_name(name, f"=Assumptions!$D${row + 1}")
        ctx["param_rows"][name] = row
        b.dictionary.append(["Assumptions", name, label, CLASSES[cls][0], unit, basis])
        row += 1
    ws.data_validation(ctx["param_rows"]["Default_Likelihood"], 3, ctx["param_rows"]["Default_Likelihood"], 3,
                       {"validate": "integer", "criteria": "between", "minimum": 1, "maximum": 5})
    for name in ("W_Exposure", "W_Coverage", "W_Interchange", "W_Incidents"):
        r = ctx["param_rows"][name]
        ws.data_validation(r, 3, r, 3, {"validate": "decimal", "criteria": "between", "minimum": 0, "maximum": 1,
                                        "input_title": "Weight", "input_message": "0 to 1. Weights are divided by their sum, so they need not add to 1."})
    r = ctx["param_rows"]["W_Incidents"] + 1
    ws.write(r - 5, 8, "Sum of weights", b.fmt(font_color=GREY, font_size=9))
    b.formula(ws, r - 4, 8, "=W_Exposure+W_Coverage+W_Interchange+W_Incidents", b.fmt(num_format="0.00", bold=True))
    ws.set_column(8, 8, 14)

    row += 2
    b.section_title(ws, row, 1, "Assumption register", "Statements the analysis relies on. 'Open' means not yet confirmed with MTO or the data owner.", 7)
    row += 3
    register = [
        ("A01", "The corridor is the nine MTO sections from Highway 400 to Highway 404/DVP, 15.951 km.", "S04", "Supported"),
        ("A03", "MTO's 2024 winter ADT represents traffic during the December observation period.", "S04", "Supported"),
        ("A04", "An event ends when it is missing from two successful polls in a row.", "S06", "Open"),
        ("A05", "Failed polls and empty event lists are gaps in the record, not cleared roads.", "S06", "Adopted"),
        ("A06", "511 events do not say whether lanes are express or collector, unless the description does.", "S06", "Open"),
        ("A07", "Reported events are not all events, and their rate is not collision risk.", "S06", "Adopted"),
        ("A11", "Public 511 cameras are recorded by location and published status only. No condition or cost is assigned.", "S06", "Adopted"),
        ("A12", "1999 and 2008 COMPASS descriptions explain principles, not today's equipment.", "S02, S03", "Open"),
        ("A13", "Storing 511 incident and roadwork history is permitted (511 team email, Dec 2026).", "S07, S09", "Supported"),
        ("A27", "Only Highway 401 records are saved by the collector.", "Judgement", "Adopted"),
        ("A28", "A camera exactly at an interchange belongs to the section that ends there (same result on every computer).", "Judgement", "Adopted"),
        ("A29", "An event is located by its full line (polyline), not its single point; it counts once in each section it crosses.", "Judgement; finding F02", "Adopted"),
        ("A30", "An event listed in the feed is not necessarily in effect: its own start and end dates are compared with the observation window.", "S06; finding F03", "Adopted"),
        ("A31", "Observed duration (first seen to last seen) is not clearance time.", "Judgement", "Adopted"),
        ("A32", "Likelihood of camera failure is unknown without inspection or fault records; risk scores use 3 (unknown) until such data exists.", "Judgement", "Adopted"),
    ]
    rows = [{"id": a, "text": t, "src": s_, "status": st} for a, t, s_, st in register]
    b.table(ws, row, 1, "tblAssumptions", [
        {"h": "ID", "k": "id", "c": "a", "d": "Assumption identifier"},
        {"h": "Assumption", "k": "text", "c": "a", "wrap": True, "d": "What is assumed"},
        {"h": "Source", "k": "src", "c": "a", "d": "Supporting source IDs (Sources sheet)"},
        {"h": "Status", "k": "status", "c": "a", "d": "Supported, Adopted or Open"},
    ], rows)
    for r in range(row + 1, row + 1 + len(rows)):
        ws.set_row(r, 28)
    ws.freeze_panes(6, 0)


def write_corridor(ctx):
    b, data = ctx["b"], ctx["data"]
    ws = b.sheet("Corridor", "Corridor summary by section",
                 "Nine MTO sections, Highway 400 to Highway 404/DVP. Traffic volumes are MTO data; every other column is a live formula over the event and asset tables.",
                 "d", {1: 7, 2: 16, 3: 16})
    rows = [{"sec": s["section_id"], "order": int(s["order_west_to_east"]), "from": s["from_interchange"], "to": s["to_interchange"],
             "len": num(s["length_km"]), "aadt": num(s["aadt"]), "wadt": num(s["winter_adt"]), "truck": num(s["truck_pct"]) / 100,
             "year": int(s["volume_year"])} for s in data["sections"]]
    sp = '"*"&[@Section]&"*"'
    cols = [
        {"h": "Section", "k": "sec", "c": "o", "w": 8, "d": "MTO section, west to east", "t": None},
        {"h": "Order", "k": "order", "c": "o", "w": 6, "d": "Position west to east"},
        {"h": "From", "k": "from", "c": "o", "w": 15, "d": "Western interchange"},
        {"h": "To", "k": "to", "c": "o", "w": 15, "d": "Eastern interchange"},
        {"h": "Length km", "k": "len", "c": "o", "n": "0.000", "w": 8, "u": "km", "d": "MTO section length (S04)", "t": "sum"},
        {"h": "AADT", "k": "aadt", "c": "o", "n": "#,##0", "w": 9, "u": "veh/day", "d": "Annual average daily traffic, 2024 (S04)"},
        {"h": "Winter ADT", "k": "wadt", "c": "o", "n": "#,##0", "w": 9, "u": "veh/day", "d": "Winter average daily traffic, 2024 (S04). Used for exposure."},
        {"h": "Truck %", "k": "truck", "c": "o", "n": "0.0%", "w": 7, "d": "Share of trucks (S04)"},
        {"h": "Start km", "f": "=SUMIFS(tblCorridor[Length km],tblCorridor[Order],\"<\"&[@Order])", "c": "d", "n": "0.000", "w": 8, "u": "km", "d": "Cumulative distance from Highway 400 at the section start"},
        {"h": "Daily veh-km M", "f": "=[@Winter ADT]*[@Length km]/1000000", "c": "d", "n": "0.00", "w": 9, "u": "million veh-km/day", "d": "Winter ADT x length: the daily travel exposed to the section", "t": "sum"},
        {"h": "Cameras", "f": "=COUNTIFS(tblAssets[Section],[@Section])", "c": "d", "w": 8, "d": "511 cameras placed in the section", "t": "sum"},
        {"h": "Cameras per km", "f": "=IFERROR([@Cameras]/[@Length km],0)", "c": "d", "n": "0.00", "w": 8, "u": "per km", "d": "Camera density"},
        {"h": "High criticality", "f": "=COUNTIFS(tblAssets[Section],[@Section],tblAssets[Criticality],\"High\")", "c": "d", "w": 9, "d": "Cameras scored High", "t": "sum"},
        {"h": "Max gap if one fails km", "f": "=IF([@Cameras]=0,\"No camera\",MAXIFS(tblAssets[Gap if fails km],tblAssets[Section],[@Section]))", "c": "d", "n": "0.000", "w": 10, "u": "km", "d": "Largest unmonitored stretch if one camera in the section fails"},
        {"h": "Events touching", "f": f"=COUNTIFS(tblEvents[Sections spanned],{sp})", "c": "d", "w": 9, "d": "Unique events whose extent crosses the section. A long closure counts in every section, so these do not add up to the unique total."},
        {"h": "Incidents", "f": f"=COUNTIFS(tblEvents[Sections spanned],{sp},tblEvents[Event type],\"{INCIDENT}\")", "c": "d", "w": 8, "d": "511 accidents-and-incidents events crossing the section"},
        {"h": "Roadwork in effect", "f": f"=COUNTIFS(tblEvents[Sections spanned],{sp},tblEvents[Event type],\"{ROADWORK}\",tblEvents[Schedule status],\"Within stated dates\")", "c": "d", "w": 9, "d": "Roadwork whose own dates cover the observation window"},
        {"h": "Roadwork scheduled later", "f": f"=COUNTIFS(tblEvents[Sections spanned],{sp},tblEvents[Event type],\"{ROADWORK}\",tblEvents[Schedule status],\"Scheduled after window\")", "c": "d", "w": 9, "d": "Roadwork listed in the feed but starting after the window"},
        {"h": "Roadwork other status", "f": f"=COUNTIFS(tblEvents[Sections spanned],{sp},tblEvents[Event type],\"{ROADWORK}\")-[@Roadwork in effect]-[@Roadwork scheduled later]", "c": "d", "w": 9, "d": "Roadwork past its planned end or with implausible dates, still listed"},
        {"h": "Full closures", "f": f"=COUNTIFS(tblEvents[Sections spanned],{sp},tblEvents[Full closure],TRUE)", "c": "d", "w": 8, "d": "Events flagged as full closures (may be a single ramp)"},
        {"h": "Incident rate", "f": "=IF(OR(Gap_Count>0,COUNTIF(tblEvents[Event type],\"accidentsAndIncidents\")<Min_Incidents,Obs_Hours<=0),\"Withheld\",[@Incidents]*1000000/([@Winter ADT]*[@Length km]*Obs_Hours/24))", "c": "d", "n": "0.00", "w": 10, "u": "per million veh-km", "d": "Shown only when the corridor has at least Min_Incidents incidents"},
    ]
    first, last = b.table(ws, 6, 1, "tblCorridor", cols, rows, total=True)
    ctx["corridor_rows"] = (first, last)
    col_of = {c["h"]: 1 + j for j, c in enumerate(cols)}
    ctx["corridor_cols"] = col_of
    crit = col_of["Max gap if one fails km"]
    ws.conditional_format(first, crit, last, crit, {"type": "cell", "criteria": ">=", "value": "Gap_B4",
                                                   "format": b.fmt(bg_color="#F8CBAD", font_color="#843C0C")})
    ws.conditional_format(first, col_of["Daily veh-km M"], last, col_of["Daily veh-km M"], {"type": "data_bar", "bar_color": "#9DC3E6", "bar_solid": True})
    b.note(ws, last + 3, 1,
           "How to read this: section counts include an event in every section its extent crosses, so they do not sum to the unique event total. "
           "Rates are withheld until the corridor has at least 20 incidents (Min_Incidents, Assumptions sheet); gaps also suppress rates. "
           "Corridor total length here is MTO's 15.951 km; camera spacing uses the 15.332 km line estimated from camera positions.", 20, 42, "d")
    chart = b.wb.add_chart({"type": "column", "subtype": "stacked"})
    cats = f"=Corridor!${xl_col_to_name(1)}${first + 1}:${xl_col_to_name(1)}${last + 1}"
    for header, colour in (("Incidents", "#C00000"), ("Roadwork in effect", "#2F5597"), ("Roadwork scheduled later", "#9DC3E6"), ("Roadwork other status", "#BFBFBF")):
        c = col_of[header]
        chart.add_series({"name": header, "categories": cats,
                          "values": f"=Corridor!${xl_col_to_name(c)}${first + 1}:${xl_col_to_name(c)}${last + 1}",
                          "fill": {"color": colour}, "gap": 60})
    style_chart(chart, "Events touching each section, by type and schedule status", "Events")
    ws.insert_chart(last + 6, 1, chart, {"x_scale": 1.6, "y_scale": 1.1})
    ctx["corridor_chart_cats"] = cats
    ws.freeze_panes(7, 3)


def style_chart(chart, title: str, y: str | None = None, x: str | None = None, legend: str = "bottom"):
    chart.set_title({"name": title, "name_font": {"name": "Arial", "size": 11, "bold": True, "color": NAVY}, "overlay": False})
    chart.set_legend({"position": legend, "font": {"name": "Arial", "size": 8}} if legend != "none" else {"none": True})
    chart.set_chartarea({"border": {"none": True}})
    chart.set_plotarea({"border": {"none": True}})
    if hasattr(chart, "set_y_axis"):
        chart.set_y_axis({"name": y, "name_font": {"name": "Arial", "size": 8, "bold": False}, "num_font": {"name": "Arial", "size": 8},
                          "major_gridlines": {"visible": True, "line": {"color": "#E7E6E6"}}, "line": {"none": True}})
        chart.set_x_axis({"name": x, "name_font": {"name": "Arial", "size": 8, "bold": False}, "num_font": {"name": "Arial", "size": 8},
                          "line": {"color": "#BFBFBF"}})


def write_assets(ctx):
    b, data, keep = ctx["b"], ctx["data"], ctx["keep"]
    ws = b.sheet("Assets", "ITS asset register: corridor cameras",
                 "The 17 Ontario 511 cameras placed in the corridor from their published coordinates. Scores, classes and actions are live formulas using the Assumptions sheet.",
                 "d")
    default_l = keep["names"].get("Default_Likelihood", 3)
    rows = []
    for c in data["assets"]:
        inputs = keep["assets"].get(f"CAM-511-{c['asset_id'].split('-')[-1]}", keep["assets"].get(c["asset_id"], {}))
        rows.append({"id": c["asset_id"], "loc": c["location"], "dir": c["direction"], "sec": c["section_id"],
                     "km": num(c["chainage_km"]), "views": int(num(c["views"], 0)), "on": int(num(c["views_enabled"], 0)),
                     "near": c["nearest_interchange"], "near_km": num(c["nearest_interchange_km"]),
                     "freeway": truth(c["freeway_interchange"]), "oos": inputs.get("Out of service", "No"),
                     "lik": inputs.get("Likelihood", default_l), "cond": "Not assessed"})
    T = "tblAssets"
    later = f'COUNTIFS({T}[Chainage km],">"&[@Chainage km],{T}[Out of service],"No")'
    wsum = "(W_Exposure+W_Coverage+W_Interchange+W_Incidents)"
    cols = [
        {"h": "Asset ID", "k": "id", "c": "o", "w": 13, "d": "CAM-511- plus the 511 camera ID"},
        {"h": "Location", "k": "loc", "c": "o", "w": 38, "d": "Location text as published by 511"},
        {"h": "Direction", "k": "dir", "c": "o", "w": 9, "d": "Direction as published (often Unknown)"},
        {"h": "Section", "k": "sec", "c": "d", "w": 7, "d": "Section from the camera's coordinates (rule A28 at boundaries)"},
        {"h": "Chainage km", "k": "km", "c": "d", "n": "0.000", "w": 8, "u": "km", "d": "Distance from Highway 400 along the estimated corridor line"},
        {"h": "Views", "k": "views", "c": "o", "w": 6, "d": "Number of camera views published"},
        {"h": "Views enabled", "k": "on", "c": "o", "w": 7, "d": "Views published with status Enabled"},
        {"h": "Nearest interchange", "k": "near", "c": "d", "w": 15, "d": "Closest interchange point on the corridor line"},
        {"h": "Interchange distance km", "k": "near_km", "c": "d", "n": "0.000", "w": 9, "u": "km", "d": "Distance to that interchange along the line"},
        {"h": "Freeway interchange", "k": "freeway", "c": "d", "w": 9, "d": "TRUE if the nearest interchange is Highway 400, Allen Road or Highway 404/DVP"},
        {"h": "Out of service", "k": "oos", "c": "i", "w": 8, "v": ["No", "Yes"], "d": "Scenario input. Yes removes the camera from coverage, to test the effect of an outage."},
        {"h": "Previous in-service km", "f": f'=MAXIFS({T}[Chainage km],{T}[Chainage km],"<"&[@Chainage km],{T}[Out of service],"No")', "c": "d", "n": "0.000", "w": 9, "u": "km", "d": "Chainage of the previous camera in service (0 = corridor start)"},
        {"h": "Next in-service km", "f": f'=IF({later}=0,Line_Length,MINIFS({T}[Chainage km],{T}[Chainage km],">"&[@Chainage km],{T}[Out of service],"No"))', "c": "d", "n": "0.000", "w": 9, "u": "km", "d": "Chainage of the next camera in service (line length = corridor end)"},
        {"h": "Gap if fails km", "f": "=ROUND([@Next in-service km]-[@Previous in-service km],3)", "c": "d", "n": "0.000", "w": 8, "u": "km", "d": "Unmonitored stretch if this camera fails: next minus previous camera in service"},
        {"h": "Spacing to next km", "f": f'=IF(OR([@Out of service]="Yes",{later}=0),"",ROUND([@Next in-service km]-[@Chainage km],3))', "c": "d", "n": "0.000", "w": 8, "u": "km", "d": "Distance to the next camera in service (blank for the last camera)"},
        {"h": "Winter ADT", "f": "=" + b.lookup("[@Section]", "tblCorridor[Section]", "tblCorridor[Winter ADT]", "0"), "c": "o", "n": "#,##0", "w": 9, "u": "veh/day", "d": "Winter ADT of the camera's section (S04)"},
        {"h": "Exposure score", "f": "=1+ROUND(4*([@Winter ADT]-MIN(tblCorridor[Winter ADT]))/(MAX(tblCorridor[Winter ADT])-MIN(tblCorridor[Winter ADT])),0)", "c": "d", "w": 8, "u": "1-5", "d": "Winter ADT scaled from 1 (lowest section) to 5 (highest)"},
        {"h": "Coverage score", "f": "=1+([@Gap if fails km]>=Gap_B1)+([@Gap if fails km]>=Gap_B2)+([@Gap if fails km]>=Gap_B3)+([@Gap if fails km]>=Gap_B4)", "c": "d", "w": 8, "u": "1-5", "d": "Gap if fails, banded by Gap_B1 to Gap_B4"},
        {"h": "Interchange score", "f": "=IF([@Interchange distance km]<=Near_Km,IF([@Freeway interchange],Score_Freeway,Score_Other),Score_None)", "c": "d", "w": 8, "u": "1-5", "d": "Role of the location: freeway interchange, other interchange, or between"},
        {"h": "Section incidents", "f": f'=COUNTIFS(tblEvents[Sections spanned],"*"&[@Section]&"*",tblEvents[Event type],"{INCIDENT}")', "c": "d", "w": 8, "d": "511 incidents observed in the camera's section"},
        {"h": "Incident score", "f": "=1+([@Section incidents]>=Inc_B1)+([@Section incidents]>=Inc_B2)+([@Section incidents]>=Inc_B3)+([@Section incidents]>=Inc_B4)", "c": "d", "w": 8, "u": "1-5", "d": "Section incidents banded by Inc_B1 to Inc_B4"},
        {"h": "Criticality score", "f": f"=ROUND(100*((W_Exposure*[@Exposure score]+W_Coverage*[@Coverage score]+W_Interchange*[@Interchange score]+W_Incidents*[@Incident score])/{wsum}-1)/4,2)", "c": "d", "n": "0.0", "w": 9, "u": "0-100", "d": "100 x (weighted mean score - 1) / 4. Consequence of losing the camera, not its condition."},
        {"h": "Criticality", "f": '=IF([@Criticality score]>=Thr_High,"High",IF([@Criticality score]>=Thr_Medium,"Medium","Low"))', "c": "d", "w": 9, "d": "High, Medium or Low from Thr_High and Thr_Medium"},
        {"h": "Priority rank", "f": f'=RANK([@Criticality score],{T}[Criticality score],0)+COUNTIFS({T}[Criticality score],[@Criticality score],{T}[Chainage km],"<"&[@Chainage km])', "c": "d", "w": 7, "d": "1 = most critical. Ties broken west to east."},
        {"h": "Consequence", "f": "=1+([@Criticality score]>=Cons_E1)+([@Criticality score]>=Cons_E2)+([@Criticality score]>=Cons_E3)+([@Criticality score]>=Cons_E4)", "c": "d", "w": 9, "u": "1-5", "d": "Criticality score in five bands, for the risk matrix"},
        {"h": "Likelihood", "k": "lik", "c": "i", "w": 8, "u": "1-5", "d": "Likelihood of failure. Input. 3 = unknown: no inspection or fault data exists."},
        {"h": "Risk score", "f": "=[@Consequence]*[@Likelihood]", "c": "d", "w": 7, "u": "1-25", "d": "Consequence x likelihood"},
        {"h": "Risk level", "f": '=IF([@Risk score]>=Risk_High,"High",IF([@Risk score]>=Risk_Medium,"Medium","Low"))', "c": "d", "w": 8, "d": "From Risk_Medium and Risk_High"},
        {"h": "Physical condition", "k": "cond", "c": "o", "w": 11, "d": "Not assessed: 511 records say nothing about physical condition"},
        {"h": "Recommended action", "f": '=IF([@Out of service]="Yes","Restore service (scenario)",IF(AND([@Views]>0,[@Views enabled]=0),"Verify status: no view published as enabled",IF([@Gap if fails km]>=Gap_B4,"Review coverage: large gap if this camera fails","Routine preventive maintenance")))', "c": "d", "w": 30, "d": "First matching rule: outage scenario, no enabled view, large gap, otherwise routine"},
        {"h": "Inspection months", "f": '=IF([@Criticality]="High",Insp_High,Insp_Std)', "c": "a", "w": 8, "u": "months", "d": "Planned inspection interval"},
        {"h": "Exposure pts", "f": f"=100*W_Exposure*([@Exposure score]-1)/(4*{wsum})", "c": "d", "n": "0.0", "w": 7, "d": "Points of the criticality score from exposure (the four pts columns add up to the score)"},
        {"h": "Coverage pts", "f": f"=100*W_Coverage*([@Coverage score]-1)/(4*{wsum})", "c": "d", "n": "0.0", "w": 7, "d": "Points from the coverage gap"},
        {"h": "Interchange pts", "f": f"=100*W_Interchange*([@Interchange score]-1)/(4*{wsum})", "c": "d", "n": "0.0", "w": 7, "d": "Points from interchange role"},
        {"h": "Incident pts", "f": f"=100*W_Incidents*([@Incident score]-1)/(4*{wsum})", "c": "d", "n": "0.0", "w": 7, "d": "Points from observed incidents"},
        {"h": "Chart High", "f": '=IF([@Criticality]="High",[@Criticality score],NA())', "c": "d", "n": "0.0", "w": 6, "d": "Chart helper"},
        {"h": "Chart Medium", "f": '=IF([@Criticality]="Medium",[@Criticality score],NA())', "c": "d", "n": "0.0", "w": 6, "d": "Chart helper"},
        {"h": "Chart Low", "f": '=IF([@Criticality]="Low",[@Criticality score],NA())', "c": "d", "n": "0.0", "w": 6, "d": "Chart helper"},
    ]
    top = 8
    b.note(ws, 5, 1,
           "What is real: ID, location text, direction, coordinates, number of views and each view's published status (Ontario 511, Open Government Licence - Ontario). "
           "What is derived: section, chainage, spacing, gaps. What is a study method: the criticality score, risk and actions. Physical condition is not known from 511 records, "
           "so none is assigned. Blue on yellow columns are inputs: mark a camera 'Out of service' to see the coverage gap and scores change.", 22, 44)
    first, last = b.table(ws, top, 1, "tblAssets", cols, rows)
    ctx["asset_rows"] = (first, last)
    col_of = {c["h"]: 1 + j for j, c in enumerate(cols)}
    ctx["asset_cols"] = col_of
    cc = col_of["Criticality"]
    for level, (fill, font) in CRIT_FILL.items():
        for column in (cc, col_of["Risk level"]):
            ws.conditional_format(first, column, last, column, {"type": "cell", "criteria": "==", "value": f'"{level}"',
                                                               "format": b.fmt(bg_color=fill, font_color=font, bold=True)})
    sc = col_of["Criticality score"]
    ws.conditional_format(first, sc, last, sc, {"type": "data_bar", "bar_color": "#8FAADC", "bar_solid": True, "min_type": "num", "min_value": 0, "max_type": "num", "max_value": 100})
    gc = col_of["Gap if fails km"]
    ws.conditional_format(first, gc, last, gc, {"type": "cell", "criteria": ">=", "value": "Gap_B4", "format": b.fmt(bg_color="#F8CBAD")})
    oc = col_of["Out of service"]
    ws.conditional_format(first, 1, last, col_of["Chart Low"], {"type": "formula", "criteria": f'=${xl_col_to_name(oc)}{first + 1}="Yes"',
                                                                "format": b.fmt(font_color="#A6A6A6", italic=True)})
    ws.data_validation(first, col_of["Likelihood"], last, col_of["Likelihood"], {"validate": "integer", "criteria": "between", "minimum": 1, "maximum": 5,
                                                                              "input_title": "Likelihood 1-5", "input_message": "3 = unknown. Enter a value only from inspection or fault records."})
    ws.freeze_panes(top + 1, 2)
    ws.fit_to_pages(2, 0)
    ws.repeat_columns(1, 2)
    ws.conditional_format(first, col_of["Chart High"], last, col_of["Chart Low"], {"type": "errors", "format": b.fmt(font_color="#D9D9D9")})

    # summary strip under the table
    r = last + 2
    b.section_title(ws, r, 1, "Register summary (live)", "", 12)
    items = [
        ("Corridor cameras", f"=ROWS({T}[Asset ID])", "0"),
        ("In service (scenario)", f'=COUNTIFS({T}[Out of service],"No")', "0"),
        ("Mean spacing km", f"=AVERAGE({T}[Spacing to next km])", "0.000"),
        ("Max spacing km", f"=MAX({T}[Spacing to next km])", "0.000"),
        ("Min spacing km", f"=MIN({T}[Spacing to next km])", "0.000"),
        ("High / Medium / Low", f'=COUNTIFS({T}[Criticality],"High")&" / "&COUNTIFS({T}[Criticality],"Medium")&" / "&COUNTIFS({T}[Criticality],"Low")', "@"),
    ]
    for j, (label, formula, fmt_) in enumerate(items):
        ws.write(r + 2, 1 + 2 * j, label, b.fmt(font_color=GREY, font_size=9))
        b.formula(ws, r + 3, 1 + 2 * j, formula, b.fmt(bold=True, font_size=13, font_color=NAVY, num_format=fmt_, align="left"))


def write_events(ctx):
    b, data = ctx["b"], ctx["data"]
    ws = b.sheet("Events", "Corridor events: incidents and roadwork",
                 "One row per unique Ontario 511 event whose extent lies in the corridor. Times are Toronto local. Durations are observed listing times, not clearance times.",
                 "o")
    rows = []
    for e in data["events"]:
        rows.append({"id": e["event_id"], "feed": e["feed"], "type": e["event_type"], "dir": e["direction"],
                     "sec": e["section_id"], "span": e["sections_spanned"] or e["section_id"],
                     "ext": num(e.get("corridor_extent_km")), "how": e["location_method"],
                     "closure": truth(e["full_closure"]), "lanes": e["lanes_affected"],
                     "start": local(e["start_utc"]), "end": local(e.get("planned_end_utc")),
                     "first": local(e["first_seen_utc"]), "last": local(e["last_seen_utc"]), "status": e["status"],
                     "left": truth(e["started_before_collection"]), "right": truth(e["still_active_at_end"]),
                     "obs": num(e["observed_min"]), "gap": truth(e.get("gap_affected","False")), "sched": e["schedule_status"],
                     "desc": " ".join((e["description"] or "").split())})
    T = "tblEvents"
    top = 24
    cols = [
        {"h": "Event ID", "k": "id", "c": "o", "w": 9, "d": "511 event or construction project ID"},
        {"h": "Feed", "k": "feed", "c": "o", "w": 11, "d": "511 feed: events or construction"},
        {"h": "Event type", "k": "type", "c": "o", "w": 15, "d": "511 EventType"},
        {"h": "Direction", "k": "dir", "c": "o", "w": 10, "d": "511 DirectionOfTravel"},
        {"h": "Primary section", "k": "sec", "c": "d", "w": 8, "d": "Section holding most of the event's extent"},
        {"h": "Sections spanned", "k": "span", "c": "d", "w": 17, "d": "Every section the extent crosses by at least Span_Km (rule A29)"},
        {"h": "Extent in corridor km", "k": "ext", "c": "d", "n": "0.00", "w": 9, "u": "km", "d": "Length of the event's polyline inside the corridor (blank: no polyline published)"},
        {"h": "Located by", "k": "how", "c": "d", "w": 10, "d": "polyline (full extent) or coordinates (single point)"},
        {"h": "Full closure", "k": "closure", "c": "o", "w": 8, "d": "511 IsFullClosure (a closed ramp counts)"},
        {"h": "Lanes affected", "k": "lanes", "c": "o", "w": 18, "wrap": True, "d": "511 LanesAffected"},
        {"h": "Start", "k": "start", "c": "o", "n": "yyyy-mm-dd hh:mm", "w": 15, "d": "511 StartDate, Toronto time"},
        {"h": "Planned end", "k": "end", "c": "o", "n": "yyyy-mm-dd hh:mm", "w": 15, "d": "511 PlannedEndDate, Toronto time"},
        {"h": "First seen", "k": "first", "c": "d", "n": "yyyy-mm-dd hh:mm", "w": 15, "d": "First successful poll that listed the event"},
        {"h": "Last seen", "k": "last", "c": "d", "n": "yyyy-mm-dd hh:mm", "w": 15, "d": "Last successful poll that listed the event"},
        {"h": "Status", "k": "status", "c": "d", "w": 7, "d": "ended (missing from Misses_To_End polls) or active"},
        {"h": "Began before collection", "k": "left", "c": "d", "w": 9, "d": "Listed in the first poll: true start not observed (left-censored)"},
        {"h": "Active at end", "k": "right", "c": "d", "w": 8, "d": "Still listed in the last poll: true end not observed (right-censored)"},
        {"h": "Observed min", "k": "obs", "c": "d", "n": "0.0", "w": 8, "u": "minutes", "d": "First seen to the midpoint between last seen and first missing. Not clearance time."},
        {"h": "Schedule status", "k": "sched", "c": "d", "w": 19, "d": "Event's own dates against the observation window (rule A30)"},
        {"h": "Type check", "f": f'=IF(AND([@Event type]="{INCIDENT}",ISNUMBER(SEARCH("maintenance",[@Description]))),"Text describes maintenance","")', "c": "d", "w": 16, "d": "Flags an incident whose description reads as maintenance"},
        {"h":"Gap affected","k":"gap","c":"d","w":11,"d":"Overlaps a polling gap or listed at restart"},
        {"h": "Description", "k": "desc", "c": "o", "w": 70, "wrap": True, "d": "511 description text, whitespace tidied"},
    ]
    first, last = b.table(ws, top, 1, T, cols, rows)
    for r in range(first, last + 1):
        ws.set_row(r, 30)
    col_of = {c["h"]: 1 + j for j, c in enumerate(cols)}
    ctx["event_cols"] = col_of
    sc = col_of["Schedule status"]
    for value, fill in (("Scheduled after window", "#DDEBF7"), ("Past planned end, still listed", "#FCE4D6"), ("Start date implausible", "#F8CBAD")):
        ws.conditional_format(first, sc, last, sc, {"type": "cell", "criteria": "==", "value": f'"{value}"', "format": b.fmt(bg_color=fill)})
    ws.conditional_format(first, col_of["Type check"], last, col_of["Type check"], {"type": "no_blanks", "format": b.fmt(bg_color="#FFE699", bold=True)})

    # summary panel
    b.section_title(ws, 5, 1, "Summary (live counts from the table below)", "", 4)
    labels = [("Unique corridor events", f"=ROWS({T}[Event ID])"),
              ("Incidents (511 type)", f'=COUNTIFS({T}[Event type],"{INCIDENT}")'),
              ("Roadwork", f'=COUNTIFS({T}[Event type],"{ROADWORK}")'),
              ("Full closures", f"=COUNTIFS({T}[Full closure],TRUE)"),
              ("Located by full extent", f'=COUNTIFS({T}[Located by],"polyline")'),
              ("Located by single point", f'=COUNTIFS({T}[Located by],"coordinates")')]
    for i, (label, formula) in enumerate(labels):
        ws.write(7 + i, 1, label, b.fmt())
        b.formula(ws, 7 + i, 3, formula, b.fmt(bold=True, align="right"))
    ws.write(14, 1, "Schedule status", b.fmt(bold=True, font_color="white", bg_color=NAVY))
    ws.write(14, 2, "", b.fmt(bg_color=NAVY))
    ws.write(14, 3, "Roadwork", b.fmt(bold=True, font_color="white", bg_color=NAVY, align="right"))
    ws.write(14, 4, "Incidents", b.fmt(bold=True, font_color="white", bg_color=NAVY, align="right"))
    for i, status in enumerate(("Within stated dates", "Scheduled after window", "Past planned end, still listed", "Start date implausible")):
        ws.write(15 + i, 1, status, b.fmt())
        b.formula(ws, 15 + i, 3, f'=COUNTIFS({T}[Schedule status],"{status}",{T}[Event type],"{ROADWORK}")', b.fmt(align="right"))
        b.formula(ws, 15 + i, 4, f'=COUNTIFS({T}[Schedule status],"{status}",{T}[Event type],"{INCIDENT}")', b.fmt(align="right"))

    b.section_title(ws, 5, 6, "Incident durations", "", 7)
    done = f'{T}[Gap affected],FALSE,{T}[Event type],"{INCIDENT}",{T}[Status],"ended",{T}[Began before collection],FALSE'
    items = [("Completed listings without gap flags (n)", f"=COUNTIFS({done})", "0"),
             ("Incidents still active at the end", f'=COUNTIFS({T}[Event type],"{INCIDENT}",{T}[Active at end],TRUE)', "0"),
             ("Incidents that began before collection", f'=COUNTIFS({T}[Event type],"{INCIDENT}",{T}[Began before collection],TRUE)', "0"),
             ("Observed duration, mean of completed (min)", f'=IFERROR(AVERAGEIFS({T}[Observed min],{done}),"none")', "0.0"),
             ("Statistics", f'=IF(COUNTIFS({done})<Min_Durations,"Not shown: n="&COUNTIFS({done})&", fewer than "&Min_Durations,"See median and spread")', "@")]
    for i, (label, formula, f_) in enumerate(items):
        ws.merge_range(7 + i, 6, 7 + i, 10, label, b.fmt())
        b.formula(ws, 7 + i, 11, formula, b.fmt(bold=True, num_format=f_, align="right"))
    b.note(ws, 13, 6, "Observed duration runs from the first poll that listed the event to the midpoint between the last poll that listed it and the first that did not. "
                      "It measures how long 511 listed the event, not how long the road was blocked. With one completed incident the mean is that single value and supports no conclusion.", 7, 54, "d")
    b.note(ws, 15, 6, "Check Type check for maintenance descriptions. Counts retain the published 511 classification. Duration summaries exclude records affected by gaps.", 7, 40, "o")
    b.section_title(ws, top - 2, 1, "Event table", "", 12)
    ws.freeze_panes(top + 1, 2)


def write_data_sheets(ctx):
    b, data = ctx["b"], ctx["data"]
    ws = b.sheet("Data Cameras", "Data: all Highway 401 cameras (Ontario 511)",
                 "Every camera on Highway 401 in the latest camera poll, with its placement. The Assets sheet scores the ones in the corridor.", "o")
    rows = [{"id": c["asset_id"], "loc": c["location"], "dir": c["direction"], "lat": num(c["latitude"]), "lon": num(c["longitude"]),
             "views": int(num(c["views"], 0)), "on": int(num(c["views_enabled"], 0)), "inc": truth(c["in_corridor"]),
             "sec": c["section_id"], "km": num(c["chainage_km"]), "off": num(c["offset_km"]), "how": c["method"],
             "comp": num(c["completeness_pct"]), "src": c["source"]} for c in data["cameras"]]
    b.table(ws, 5, 1, "tblCameras", [
        {"h": "Asset ID", "k": "id", "c": "o", "w": 13, "d": "CAM-511- plus the 511 ID"},
        {"h": "Location", "k": "loc", "c": "o", "w": 40, "d": "511 location text"},
        {"h": "Direction", "k": "dir", "c": "o", "w": 10, "d": "511 direction"},
        {"h": "Latitude", "k": "lat", "c": "o", "n": "0.000000", "w": 11, "d": "511 latitude"},
        {"h": "Longitude", "k": "lon", "c": "o", "n": "0.000000", "w": 11, "d": "511 longitude"},
        {"h": "Views", "k": "views", "c": "o", "w": 6, "d": "Views published"},
        {"h": "Views enabled", "k": "on", "c": "o", "w": 7, "d": "Views with status Enabled"},
        {"h": "In corridor", "k": "inc", "c": "d", "w": 8, "d": "Within Max_Offset of the corridor line and between its ends"},
        {"h": "Section", "k": "sec", "c": "d", "w": 7, "d": "Section, if in the corridor"},
        {"h": "Chainage km", "k": "km", "c": "d", "n": "0.000", "w": 9, "u": "km", "d": "Position along the corridor line (negative or beyond the length = outside)"},
        {"h": "Offset km", "k": "off", "c": "d", "n": "0.000", "w": 8, "u": "km", "d": "Distance from the corridor line"},
        {"h": "Method", "k": "how", "c": "d", "w": 11, "d": "How the camera was placed"},
        {"h": "Completeness %", "k": "comp", "c": "d", "w": 9, "u": "%", "d": "Share of ID, location, direction, latitude, longitude present"},
        {"h": "Source", "k": "src", "c": "o", "w": 10, "d": "511 Source field"},
    ], rows)
    ws.freeze_panes(6, 2)

    ws = b.sheet("Data Polls", "Data: collector poll log",
                 "Every poll the collector made in the snapshot. 'unchanged' polls succeeded and confirm the previous data; only 'failed' and 'empty' polls are gaps.", "o")
    rows = [{"t": local(p["poll_time_utc"]), "ep": p["endpoint"], "st": p["status"], "http": num(p["http_status"]),
             "att": num(p["attempts"]), "kept": num(p["record_count"]), "recv": num(p["records_received"]), "err": p.get("error", "")}
            for p in data["polls"]]
    b.table(ws, 5, 1, "tblPolls", [
        {"h": "Poll time", "k": "t", "c": "o", "n": "yyyy-mm-dd hh:mm:ss", "w": 19, "d": "Poll time, Toronto local"},
        {"h": "Endpoint", "k": "ep", "c": "o", "w": 15, "d": "511 endpoint"},
        {"h": "Status", "k": "st", "c": "o", "w": 11, "d": "saved, unchanged, empty or failed"},
        {"h": "HTTP", "k": "http", "c": "o", "w": 7, "d": "HTTP status"},
        {"h": "Attempts", "k": "att", "c": "o", "w": 8, "d": "Requests needed, including retries"},
        {"h": "Records kept", "k": "kept", "c": "o", "w": 9, "d": "Highway 401 records kept"},
        {"h": "Records received", "k": "recv", "c": "o", "w": 9, "d": "Records the API returned (province-wide)"},
        {"h": "Error", "k": "err", "c": "o", "w": 40, "d": "Error text for failed polls (no key or values are logged)"},
    ], rows)
    ws.freeze_panes(6, 0)

    ws = b.sheet("Data Active", "Data: events listed in each poll",
                 "For each successful event poll, how many corridor incidents and roadwork events were listed. Listed is not the same as in effect.", "d")
    rows = [{"t": local(a["poll_utc"]), "inc": num(a["active_incidents"]), "work": num(a["active_work"])} for a in data["active"]]
    first, last = b.table(ws, 5, 1, "tblActive", [
        {"h": "Poll time", "k": "t", "c": "d", "n": "mmm d hh:mm", "w": 16, "d": "Poll time, Toronto local"},
        {"h": "Incidents listed", "k": "inc", "c": "d", "w": 10, "d": "Corridor incidents listed in the poll"},
        {"h": "Roadwork listed", "k": "work", "c": "d", "w": 10, "d": "Corridor roadwork listed in the poll"},
    ], rows)
    ctx["active_rows"] = (first, last)


def write_quality(ctx):
    b, data = ctx["b"], ctx["data"]
    s = data["summary"]
    ws = b.sheet("Data Quality", "Data quality and collection coverage",
                 "Is the record complete and trustworthy enough for what the workbook says? Each check is a live formula with a stated rule.", "d",
                 {1: 40, 2: 17, 3: 24, 4: 11, 5: 74, 6: 3, 7: 15, 8: 8, 9: 8, 10: 10, 11: 8, 12: 8, 13: 9, 14: 10})
    P = "tblPolls"
    good = f'{P}[Endpoint],"events",{P}[Status],"saved"'
    unchanged = f'{P}[Endpoint],"events",{P}[Status],"unchanged"'
    b.section_title(ws, 5, 1, "Observation window (event feed)", "", 3)
    window = [("First successful event poll", f'=MINIFS({P}[Poll time],{good})', "yyyy-mm-dd hh:mm", "Obs_First"),
              ("Last successful event poll", f'=MAX(MAXIFS({P}[Poll time],{good}),MAXIFS({P}[Poll time],{unchanged}))', "yyyy-mm-dd hh:mm", "Obs_Last"),
              ("Elapsed hours", "=(Obs_Last-Obs_First)*24", "0.00", "Obs_Hours"),
              ("Expected polls at Poll_Minutes", "=INT(ROUND(Obs_Hours*3600,0)/(60*Poll_Minutes))+1", "0", "Exp_Polls"),
              ("Successful polls (saved + unchanged)", f"=COUNTIFS({good})+COUNTIFS({unchanged})", "0", "Good_Polls"),
              ("Collection coverage", "=IFERROR(MIN(1,Good_Polls/Exp_Polls),0)", "0.0%", "Coverage"),
              ("Polling gaps (more than 1.5 intervals)", f"={len(data['gaps'])}", "0", "Gap_Count"),
              ("Target for Release 2 (hours)", "=168", "0", "Target_Hours"),
              ("Progress toward 7 days", "=MIN(1,Obs_Hours/Target_Hours)", "0%", "Progress")]
    for i, (label, formula, f_, name) in enumerate(window):
        r = 7 + i
        ws.write(r, 1, label, b.fmt())
        b.formula(ws, r, 2, formula, b.fmt(bold=True, num_format=f_, align="right"))
        b.wb.define_name(name, f"='Data Quality'!$C${r + 1}")
    ws.conditional_format(7 + 8, 2, 7 + 8, 2, {"type": "data_bar", "bar_color": "#A9D08E", "min_type": "num", "min_value": 0, "max_type": "num", "max_value": 1})
    ws.write(7 + 6, 3, "From polling_gaps.csv (Python)", b.fmt(font_color=GREY, font_size=8, italic=True))

    # polls by endpoint, to the right of the window (columns H to O)
    x = 7
    b.section_title(ws, 5, x, "Polls by endpoint", "", 8)
    heads = ["Endpoint", "Polls", "Saved", "Unchanged", "Empty", "Failed", "Success", "Latest kept"]
    for j, h in enumerate(heads):
        ws.write(7, x + j, h, b.fmt(bold=True, font_color="white", bg_color=NAVY, align="center" if j else "left", text_wrap=True))
    endpoints = ["events", "construction", "road_conditions", "cameras", "alerts"]
    E_, Pc = xl_col_to_name(x), lambda k: xl_col_to_name(x + k)
    for i, ep in enumerate(endpoints):
        r = 8 + i
        ws.write(r, x, ep, b.fmt())
        b.formula(ws, r, x + 1, f'=COUNTIFS({P}[Endpoint],${E_}{r + 1})', b.fmt(align="center"))
        for j, st in enumerate(("saved", "unchanged", "empty", "failed")):
            b.formula(ws, r, x + 2 + j, f'=COUNTIFS({P}[Endpoint],${E_}{r + 1},{P}[Status],"{st}")', b.fmt(align="center"))
        b.formula(ws, r, x + 6, f"=IFERROR(({Pc(2)}{r + 1}+{Pc(3)}{r + 1})/{Pc(1)}{r + 1},0)", b.fmt(num_format="0%", align="center"))
        last_kept = (f'=IFERROR(INDEX({P}[Records kept],MATCH(MAXIFS({P}[Poll time],{P}[Endpoint],${E_}{r + 1},{P}[Status],"saved"),{P}[Poll time],0)),"")')
        b.formula(ws, r, x + 7, last_kept, b.fmt(align="center"))
    ws.write(13, x, "Success = (saved + unchanged) / polls. Latest kept = Highway 401 records in the latest saved poll.", b.fmt(font_color=GREY, font_size=8, italic=True))
    chart = b.wb.add_chart({"type": "bar", "subtype": "stacked"})
    for j, (st, colour) in enumerate((("Saved", "#2F5597"), ("Unchanged", "#9DC3E6"), ("Empty", "#FFC000"), ("Failed", "#C00000"))):
        col = Pc(2 + j)
        chart.add_series({"name": st, "categories": f"='Data Quality'!${E_}$9:${E_}$13", "values": f"='Data Quality'!${col}$9:${col}$13",
                          "fill": {"color": colour}, "gap": 50})
    style_chart(chart, "Polls by endpoint and outcome", None, "Polls")
    chart.set_y_axis({"reverse": True, "num_font": {"name": "Arial", "size": 8}})
    ws.insert_chart(15, x, chart, {"x_scale": 1.0, "y_scale": 0.8})

    b.section_title(ws, 28, 1, "Checks", "PASS = meets the rule. REVIEW = read before relying on the related numbers. INFO = context, not a fault.", 5)
    A, E = "tblAssets", "tblEvents"
    checks = [
        ("Failed event polls", f'=COUNTIFS({P}[Endpoint],"events",{P}[Status],"failed")', "0 failures", '=IF([@Value]=0,"PASS","REVIEW")',
         "Failed polls are gaps; events could start and end unseen."),
        ("Event feed coverage", "=Coverage", "at least 95%", '=IF([@Value]>=0.95,"PASS","REVIEW")', "Below this, counts understate activity."),
        ("Polling gaps", "=Gap_Count", "0 gaps", '=IF([@Value]=0,"PASS","REVIEW")', "Each gap is listed in outputs/analysis/polling_gaps.csv."),
        ("Observation hours", "=Obs_Hours", "at least 168 h for Release 2", '=IF([@Value]>=168,"PASS","INFO")', "A few evening hours cannot show daily or weekly patterns."),
        ("Camera records with all key fields", f'=COUNTIFS(tblCameras[Completeness %],100)/ROWS(tblCameras[Asset ID])', "100%", '=IF([@Value]>=1,"PASS","REVIEW")', "ID, location, direction, latitude and longitude."),
        ("Corridor cameras with no view published as enabled", f"=COUNTIFS({A}[Views enabled],0)", "0", '=IF([@Value]=0,"PASS","REVIEW")', "Could be offline or unpublished; verify before field work."),
        ("Corridor cameras with direction Unknown", f'=COUNTIFS({A}[Direction],"Unknown")', "context", '="INFO"', "511 often omits direction; coverage is assessed for both directions together."),
        ("Corridor line within 13-19 km and points west to east", f'=IF(Line_Length="","no line",Line_Length)', "13 to 19 km", '=IF(AND(ISNUMBER([@Value]),[@Value]>=13,[@Value]<=19),"PASS","REVIEW")', "Checks the camera-based geometry estimate."),
        ("Estimated line vs MTO length", "=IFERROR(Line_Length/Official_Length-1,0)", "within 10%", '=IF(ABS([@Value])<=0.1,"PASS","REVIEW")', "The estimate cuts curves, so it is expected to be a few percent short."),
        ("Events located by single point only", f'=COUNTIFS({E}[Located by],"coordinates")', "context", '="INFO"', "No polyline published; location is less certain."),
        ("Roadwork listed but scheduled after the window", f'=COUNTIFS({E}[Schedule status],"Scheduled after window")', "context", '="INFO"', "Listed in the feed is not in effect."),
        ("Records past their planned end, still listed", f'=COUNTIFS({E}[Schedule status],"Past planned end, still listed")', "0", '=IF([@Value]=0,"PASS","REVIEW")', "Stale or extended records; read the description."),
        ("Incidents whose text describes maintenance", f'=COUNTIFS({E}[Type check],"?*")', "0", '=IF([@Value]=0,"PASS","REVIEW")', "511 type kept as published."),
        ("Incidents available for rates", f'=COUNTIFS({E}[Event type],"{INCIDENT}")', "at least Min_Incidents", '=IF([@Value]>=Min_Incidents,"PASS","INFO")', "Rates are withheld below the minimum."),
    ]
    rows = [{"chk": c, "val": v, "rule": r_, "res": res, "why": w} for c, v, r_, res, w in checks]
    first, last = b.table(ws, 31, 1, "tblChecks", [
        {"h": "Check", "k": "chk", "c": "d", "d": "What is checked"},
        {"h": "Value", "k": "val", "c": "d", "n": "0.00", "d": "Live result"},
        {"h": "Rule", "k": "rule", "c": "a", "d": "Pass condition"},
        {"h": "Result", "k": "res", "c": "d", "d": "PASS, REVIEW or INFO"},
        {"h": "Why it matters", "k": "why", "c": "d", "wrap": True, "d": "Consequence for the analysis"},
    ], rows)
    for value, fill, font in (("PASS", "#C6E0B4", "#375623"), ("REVIEW", "#F8CBAD", "#843C0C"), ("INFO", "#DDEBF7", "#1F4E79")):
        ws.conditional_format(first, 4, last, 4, {"type": "cell", "criteria": "==", "value": f'"{value}"', "format": b.fmt(bg_color=fill, font_color=font, bold=True)})
    for r, (c, *_rest) in zip(range(first, last + 1), checks):
        if "coverage" in c.lower() or "all key fields" in c or "vs MTO" in c:
            ws.write_formula(r, 2, rows[r - first]["val"], b.fmt(num_format="0.0%"), b.cache.get(f"Data Quality!{xl_rowcol_to_cell(r, 2)}", 0))
    ctx["checks_rows"] = (first, last)

    r = last + 3
    b.section_title(ws, r, 1, "Findings log", "Issues found while validating the data, and what was done.", 5)
    relocated = s.get("relocated_by_extent") or {}
    findings = [
        ("F01", "Camera boundary tie", "CAM-511-337 (Bathurst) sits exactly on the S4/S5 boundary; floating-point noise put it in S4 on Windows and S5 on Linux, changing one Medium/Low class.",
         "Rule A28: a camera exactly at an interchange belongs to the section ending there. Same result on every computer."),
        ("F02", "Point location misplaced events", f"Locating by single point included {relocated.get('removed', 0)} record(s) outside the corridor and missed {relocated.get('added', 0)} inside it (extent checked for {relocated.get('checked', 0)} records with polylines).",
         "Rule A29: events located by their full polyline; counted in every section crossed."),
        ("F03", "Construction 263034: point and text disagree", "Point at the Highway 400 end, polyline running west toward Highway 427, description 'White Road to Nelson Road ... Pickering', start date 2005.",
         "Excluded by the extent rule (0.21 km overlap at the corridor end). Reported as a source data quality issue."),
        ("F04", "Construction 396 past planned end", "Planned end Nov 30, 2026 but still listed; description gives Dec 18 to 25, 2026.", "Kept; flagged 'Past planned end, still listed'."),
        ("F05", "Incident 359340 text reads as maintenance", "511 type accidentsAndIncidents; description 'Highway Maintenance on HWY 401 Westbound EXPRESS at KEELE ST'.", "Kept as published; flagged in Type check."),
        ("F06", "Events listed before they start", "Five roadwork events were listed before their start; four start at 11 PM on Dec 29 (Toronto time).", "Rule A30: schedule status compares each event's dates with the window."),
    ]
    outcome = {"F01": "Fixed", "F02": "Fixed", "F03": "Excluded", "F04": "Flagged", "F05": "Flagged", "F06": "Flagged"}
    rows = [{"id": a, "issue": i_, "detail": d_, "action": a_, "out": outcome[a]} for a, i_, d_, a_ in findings]
    f1, f2 = b.table(ws, r + 3, 1, "tblFindings", [
        {"h": "Issue", "k": "issue", "c": "d", "wrap": True, "d": "Short name"},
        {"h": "ID", "k": "id", "c": "d", "align": "center", "d": "Finding ID"},
        {"h": "Action taken", "k": "action", "c": "d", "wrap": True, "d": "How the analysis handles it"},
        {"h": "Outcome", "k": "out", "c": "d", "align": "center", "d": "Fixed, Excluded or Flagged"},
        {"h": "Evidence", "k": "detail", "c": "o", "wrap": True, "d": "What the data shows"},
    ], rows)
    for rr in range(f1, f2 + 1):
        ws.set_row(rr, 48)
    ws.freeze_panes(5, 0)


def write_risk(ctx):
    b = ctx["b"]
    ws = b.sheet("Risk", "Criticality and risk",
                 "How the criticality score is built, which cameras matter most, and a consequence x likelihood matrix. Likelihood is not known from 511 data.", "d",
                 {1: 22, 2: 13, 3: 11, 4: 11, 5: 11, 6: 11, 7: 18, 8: 30})
    A = "tblAssets"
    hdr = b.fmt(bold=True, font_color="white", bg_color=NAVY, text_wrap=True, align="center")
    b.section_title(ws, 5, 1, "Method", "Score = 100 x (weighted mean of four 1-5 factor scores - 1) / 4. It measures the consequence of losing a camera, not its condition.", 8)
    for j, h in enumerate(["Factor", "Weight", "Score 1", "Score 3", "Score 5"]):
        ws.write(8, 1 + j, h, hdr)
    ws.merge_range(8, 6, 8, 8, "Measured by", hdr)
    method = [("Traffic exposure", "=W_Exposure", "lowest section", "middle", "highest section", "Section winter ADT (MTO), scaled across the nine sections"),
              ("Coverage gap if it fails", "=W_Coverage", '="under "&Gap_B1&" km"', '=Gap_B2&" km +"', '=Gap_B4&" km +"', "Distance between the neighbouring cameras in service"),
              ("Interchange role", "=W_Interchange", "not used", '="arterial, "&Near_Km&" km"', "freeway", "Nearest interchange point on the corridor line"),
              ("Observed incidents", "=W_Incidents", "0", '=Inc_B2&" +"', '=Inc_B4&" +"', "511 incidents in the section during the observation window")]
    for i, row in enumerate(method):
        r = 9 + i
        ws.set_row(r, 28)
        for j, value in enumerate(row[:5]):
            style = b.fmt(num_format="0%", bold=True, font_color="#00B050", align="center") if j == 1 else b.fmt(text_wrap=True, align="center" if j else "left")
            if isinstance(value, str) and value.startswith("="):
                b.formula(ws, r, 1 + j, value, style)
            else:
                ws.write(r, 1 + j, value, style)
        ws.merge_range(r, 6, r, 8, row[5], b.fmt(text_wrap=True, font_size=9))
    ws.write(13, 1, "Weights link to the Assumptions sheet (green = link). Change them there.", b.fmt(font_color=GREY, font_size=8, italic=True))

    b.section_title(ws, 15, 1, "Most critical cameras", "", 8)
    for j, h in enumerate(["Rank", "Asset ID", "Section", "Score", "Criticality", "Gap if fails km"]):
        ws.write(17, 1 + j, h, hdr)
    ws.merge_range(17, 7, 17, 8, "Recommended action", hdr)
    fields = ["Asset ID", "Section", "Criticality score", "Criticality", "Gap if fails km"]
    for k in range(1, 6):
        r = 17 + k
        ws.write(r, 1, k, b.fmt(align="center", bold=True))
        for j, field in enumerate(fields, 2):
            f_ = "0.0" if field == "Criticality score" else "0.000" if "km" in field else "General"
            b.formula(ws, r, j, "=" + b.lookup(f"$B{r + 1}", f"{A}[Priority rank]", f"{A}[{field}]"), b.fmt(num_format=f_, align="center"))
        ws.merge_range(r, 7, r, 8, "", b.fmt())
        b.formula(ws, r, 7, "=" + b.lookup(f"$B{r + 1}", f"{A}[Priority rank]", f"{A}[Recommended action]"), b.fmt())
    for level, (fill, font) in CRIT_FILL.items():
        ws.conditional_format(18, 5, 22, 5, {"type": "cell", "criteria": "==", "value": f'"{level}"', "format": b.fmt(bg_color=fill, font_color=font, bold=True)})

    b.section_title(ws, 24, 1, "Risk matrix: number of cameras in each cell",
                    "Consequence comes from the criticality score. Likelihood is an input on the Assets sheet; with no inspection or fault data every camera is 3 (unknown).", 8)
    ws.write(27, 1, "Likelihood (rows), consequence (columns)", b.fmt(bold=True, font_size=8, text_wrap=True))
    ws.set_row(27, 24)
    for c in range(1, 6):
        ws.write(27, 1 + c, c, b.fmt(bold=True, align="center", bg_color="#EDEDED"))
    for l in range(5, 0, -1):
        r = 28 + (5 - l)
        ws.write(r, 1, l, b.fmt(bold=True, align="center", bg_color="#EDEDED"))
        for c in range(1, 6):
            product = c * l
            fill = "#C6E0B4" if product < 8 else "#FFE699" if product < 15 else "#F8CBAD"
            b.formula(ws, r, 1 + c, f"=COUNTIFS({A}[Consequence],{c},{A}[Likelihood],{l})",
                      b.fmt(align="center", bold=True, font_size=12, bg_color=fill, border=1, border_color="white", num_format='0;-0;""'))
        ws.set_row(r, 26)
    ws.write(34, 1, "Cell colours use the default thresholds (8 and 15); the Risk level column on Assets follows the Assumptions sheet.", b.fmt(font_color=GREY, font_size=8, italic=True))
    ws.write(35, 1, "All cameras sit in one row because likelihood is unknown (3). The matrix becomes informative once inspection or fault records exist.", b.fmt(font_color=GREY, font_size=8, italic=True))

    first, last = ctx["asset_rows"]
    cols = ctx["asset_cols"]
    chart = b.wb.add_chart({"type": "bar", "subtype": "stacked"})
    cats = f"=Assets!${xl_col_to_name(cols['Asset ID'])}${first + 1}:${xl_col_to_name(cols['Asset ID'])}${last + 1}"
    for header, colour in (("Exposure pts", "#2F5597"), ("Coverage pts", "#ED7D31"), ("Interchange pts", "#7F7F7F"), ("Incident pts", "#C00000")):
        c = xl_col_to_name(cols[header])
        chart.add_series({"name": header.replace(" pts", ""), "categories": cats, "values": f"=Assets!${c}${first + 1}:${c}${last + 1}",
                          "fill": {"color": colour}, "gap": 40})
    style_chart(chart, "What drives each camera's criticality score (points out of 100)", None, "Score points")
    chart.set_y_axis({"reverse": True, "num_font": {"name": "Arial", "size": 7}})
    ws.insert_chart(5, 10, chart, {"x_scale": 1.25, "y_scale": 1.6})
    ws.freeze_panes(5, 0)


def write_maintenance(ctx):
    b, data = ctx["b"], ctx["data"]
    ws = b.sheet("Maintenance", "Preventive maintenance plan (24 months)",
                 "Baseline inspection of every corridor camera in month 1 (no inspection history exists), then repeat at the interval set by criticality. Starts at Plan_Start (Assumptions).", "a",
                 {1: 13, 2: 8, 3: 9, 4: 7, 5: 30, 6: 11, 7: 11, 8: 8})
    A = "tblAssets"
    rows = [{"id": c["asset_id"]} for c in data["assets"]]
    months = 24
    cols = [
        {"h": "Asset ID", "k": "id", "c": "o", "w": 13, "d": "Camera"},
        {"h": "Section", "f": "=" + b.lookup("[@Asset ID]", f"{A}[Asset ID]", f"{A}[Section]"), "c": "d", "w": 7, "d": "From Assets"},
        {"h": "Criticality", "f": "=" + b.lookup("[@Asset ID]", f"{A}[Asset ID]", f"{A}[Criticality]"), "c": "d", "w": 9, "d": "From Assets"},
        {"h": "Interval", "f": "=" + b.lookup("[@Asset ID]", f"{A}[Asset ID]", f"{A}[Inspection months]", "12"), "c": "a", "w": 7, "u": "months", "d": "Inspection interval from Assets"},
        {"h": "First task", "f": "=" + b.lookup("[@Asset ID]", f"{A}[Asset ID]", f"{A}[Recommended action]"), "c": "d", "w": 30, "d": "Recommended action, done at the baseline visit"},
        {"h": "Baseline visit", "f": "=Plan_Start", "c": "a", "n": "yyyy-mm-dd", "w": 11, "d": "Month 1 baseline inspection"},
        {"h": "Next routine", "f": "=EDATE(Plan_Start,[@Interval])", "c": "a", "n": "yyyy-mm-dd", "w": 11, "d": "First repeat inspection"},
        {"h": "Visits in 24 months", "f": f"=INT(({months}-1)/[@Interval])+1", "c": "a", "w": 8, "d": "Baseline plus repeats within 24 months"},
    ]
    for m in range(1, months + 1):
        cols.append({"h": f"M{m:02d}", "f": f'=IF(MOD({m}-1,[@Interval])=0,1,"")', "c": "a", "w": 3.6, "align": "center",
                     "t": "sum", "d": f"1 = inspection planned in month {m}"})
    top = 9
    b.note(ws, 5, 1, "Scope of a visit: the preventive maintenance inspection for CCTV described in FHWA's ITS device maintenance procedures (S17). MTO's own procedures were not available to this study. "
                     "Costs and labour hours are not shown: no verified Ontario unit costs exist in this study's sources. Month headers start at Plan_Start.", 32, 32, "a")
    for m in range(months):
        b.formula(ws, top - 1, 9 + m, f"=EDATE(Plan_Start,{m})", b.fmt(num_format="mmm yy", rotation=90, font_size=8, align="center"))
    ws.set_row(top - 1, 42)
    first, last = b.table(ws, top, 1, "tblMaint", cols, rows, total=True)
    ws.conditional_format(first, 9, last, 9 + months - 1, {"type": "cell", "criteria": "==", "value": 1,
                                                          "format": b.fmt(bg_color="#2F5597", font_color="#2F5597")})
    for level, (fill, font) in CRIT_FILL.items():
        ws.conditional_format(first, 3, last, 3, {"type": "cell", "criteria": "==", "value": f'"{level}"', "format": b.fmt(bg_color=fill, font_color=font, bold=True)})
    total_row = last + 1
    chart = b.wb.add_chart({"type": "column"})
    chart.add_series({"name": "Inspections",
                      "categories": f"=Maintenance!${xl_col_to_name(9)}${top}:${xl_col_to_name(9 + months - 1)}${top}",
                      "values": f"=Maintenance!${xl_col_to_name(9)}${total_row + 1}:${xl_col_to_name(9 + months - 1)}${total_row + 1}",
                      "fill": {"color": "#2F5597"}, "gap": 40})
    style_chart(chart, "Planned camera inspections per month", "Inspections", None, "none")
    chart.set_x_axis({"num_format": "mmm yy", "num_font": {"name": "Arial", "size": 7, "rotation": -45}})
    ws.insert_chart(total_row + 3, 1, chart, {"x_scale": 1.7, "y_scale": 0.9})
    r = total_row + 3
    kpis = [("Inspections in 24 months", f"=SUM(tblMaint[Visits in 24 months])", "0"),
            ("High-criticality cameras (6-monthly)", f'=COUNTIFS(tblMaint[Criticality],"High")', "0"),
            ("Cameras needing status verification first", f'=COUNTIFS(tblMaint[First task],"Verify*")', "0"),
            ("Busiest month (inspections)", f"=MAX({xl_col_to_name(9)}{total_row + 1}:{xl_col_to_name(9 + months - 1)}{total_row + 1})", "0")]
    for i, (label, formula, f_) in enumerate(kpis):
        ws.merge_range(r + i * 2, 13, r + i * 2, 20, label, b.fmt(font_color=GREY, font_size=9))
        b.formula(ws, r + i * 2 + 1, 13, formula, b.fmt(bold=True, font_size=14, font_color=NAVY, num_format=f_, align="left"))
    ws.freeze_panes(top + 1, 2)


def write_roadwork(ctx):
    b, data = ctx["b"], ctx["data"]
    ws = b.sheet("Roadwork", "Roadwork extent by section",
                 "Which sections each roadwork event covers, from its full polyline. 1 = the event crosses the section. Schedule status separates work in effect from work only announced.", "o",
                 {1: 9, 2: 10, 3: 24, 4: 8, 5: 9})
    work = [e for e in data["events"] if e["event_type"] == ROADWORK]
    rows = [{"id": e["event_id"], "dir": e["direction"], "sched": e["schedule_status"], "closure": truth(e["full_closure"]),
             "ext": num(e.get("corridor_extent_km")), "span": e["sections_spanned"] or e["section_id"],
             "desc": " ".join((e["description"] or "").split())[:160]} for e in work]
    cols = [
        {"h": "Event ID", "k": "id", "c": "o", "w": 9, "d": "511 ID"},
        {"h": "Direction", "k": "dir", "c": "o", "w": 10, "d": "511 direction"},
        {"h": "Schedule status", "k": "sched", "c": "d", "w": 24, "d": "Event dates against the window"},
        {"h": "Full closure", "k": "closure", "c": "o", "w": 8, "d": "511 IsFullClosure"},
        {"h": "Extent km", "k": "ext", "c": "d", "n": "0.00", "w": 8, "u": "km", "d": "Polyline length inside the corridor", "t": "sum"},
        {"h": "Sections spanned", "k": "span", "c": "d", "w": 22, "d": "Sections crossed"},
    ]
    for i in range(1, 10):
        cols.append({"h": f"S{i}", "f": f'=IF(ISNUMBER(SEARCH("S{i},",[@Sections spanned]&",")),1,"")', "c": "d", "w": 4.5, "align": "center", "t": "sum",
                     "d": f"1 if the event crosses section S{i}"})
    cols.append({"h": "Description", "k": "desc", "c": "o", "w": 70, "wrap": True, "d": "511 description (first 160 characters)"})
    first, last = b.table(ws, 6, 1, "tblRoadwork", cols, rows, total=True)
    for r in range(first, last + 1):
        ws.set_row(r, 28)
    ws.conditional_format(first, 7, last, 15, {"type": "cell", "criteria": "==", "value": 1, "format": b.fmt(bg_color="#2F5597", font_color="white", bold=True)})
    for value, fill in (("Scheduled after window", "#DDEBF7"), ("Past planned end, still listed", "#FCE4D6")):
        ws.conditional_format(first, 3, last, 3, {"type": "cell", "criteria": "==", "value": f'"{value}"', "format": b.fmt(bg_color=fill)})
    b.note(ws, last + 3, 1, "Eight 'Nightly Moving Maintenance Closure' events run from Highway 400 to Morningside Avenue and cover the whole corridor. Their single points lay outside "
                            "the corridor, so point-based location missed them (finding F02). Four of them start at 11 PM on Dec 29 (Toronto time) and were only announced during the window.", 16, 40, "d")
    chart = b.wb.add_chart({"type": "column", "subtype": "stacked"})
    cols_c = ctx["corridor_cols"]
    f1, f2 = ctx["corridor_rows"]
    for header, colour in (("Roadwork in effect", "#2F5597"), ("Roadwork scheduled later", "#9DC3E6"), ("Roadwork other status", "#BFBFBF")):
        c = xl_col_to_name(cols_c[header])
        chart.add_series({"name": header.replace("Roadwork scheduled later","Later").replace("Roadwork in effect","In effect").replace("Roadwork other status","Other"), "categories": ctx["corridor_chart_cats"], "values": f"=Corridor!${c}${f1 + 1}:${c}${f2 + 1}",
                          "fill": {"color": colour}, "gap": 60})
    style_chart(chart, "Roadwork events covering each section", "Events")
    ws.insert_chart(last + 6, 1, chart, {"x_scale": 1.5, "y_scale": 1.0})
    ws.freeze_panes(7, 2)


def write_road(ctx):
    b, data = ctx["b"], ctx["data"]
    ws = b.sheet("Road Conditions", "Road conditions on Highway 401 (latest only)",
                 "Ontario 511 publishes road conditions for long stretches of Highway 401. The collector keeps only the latest set, so there is no history to analyse.", "o",
                 {1: 44, 2: 20, 3: 18, 4: 10, 5: 9, 6: 16, 7: 9, 8: 9})
    rows = [{"loc": r["location"], "reg": r["region"], "cond": r["condition"], "vis": r["visibility"], "drift": r["drifting"],
             "upd": local(r["last_updated_utc"]), "km": num(r["corridor_km"]), "cov": truth(r["covers_corridor"])} for r in data["road"]]
    R = "tblRoad"
    b.section_title(ws, 5, 1, "In the corridor", "", 8)
    labels = [("Record covering the corridor", "Location"), ("Condition", "Condition"), ("Visibility", "Visibility"), ("Last updated by 511", "Last updated")]
    for i, (label, field) in enumerate(labels):
        ws.write(7 + i, 1, label, b.fmt())
        f_ = "yyyy-mm-dd hh:mm" if field == "Last updated" else "General"
        b.formula(ws, 7 + i, 2, "=" + b.lookup("TRUE", f"{R}[Covers corridor]", f"{R}[{field}]", '"No record"'), b.fmt(bold=True, num_format=f_))
    first, last = b.table(ws, 13, 1, R, [
        {"h": "Location", "k": "loc", "c": "o", "d": "511 LocationDescription"},
        {"h": "Region", "k": "reg", "c": "o", "d": "511 Region"},
        {"h": "Condition", "k": "cond", "c": "o", "d": "511 Condition"},
        {"h": "Visibility", "k": "vis", "c": "o", "d": "511 Visibility"},
        {"h": "Drifting", "k": "drift", "c": "o", "d": "511 Drifting"},
        {"h": "Last updated", "k": "upd", "c": "o", "n": "yyyy-mm-dd hh:mm", "d": "511 LastUpdated, Toronto time"},
        {"h": "Corridor km", "k": "km", "c": "d", "n": "0.00", "u": "km", "d": "Length of the record's polyline inside the corridor"},
        {"h": "Covers corridor", "k": "cov", "c": "d", "d": "TRUE if at least Extent_Min_Km lies in the corridor"},
    ], rows)
    ws.conditional_format(first, 1, last, 8, {"type": "formula", "criteria": f"=$I{first + 1}=TRUE", "format": b.fmt(bold=True, bg_color="#E2EFDA")})
    conditions = sorted({r["condition"] for r in data["road"]})
    r = last + 3
    ws.write(r, 1, "Condition across all Highway 401 records", b.fmt(bold=True, font_color="white", bg_color=NAVY))
    ws.write(r, 2, "Records", b.fmt(bold=True, font_color="white", bg_color=NAVY))
    for i, cond in enumerate(conditions):
        ws.write(r + 1 + i, 1, cond, b.fmt())
        b.formula(ws, r + 1 + i, 2, f'=COUNTIFS({R}[Condition],B{r + 2 + i})', b.fmt(align="center"))
    b.note(ws, r + 2 + len(conditions), 1, "A single snapshot of an evening with bare, dry pavement cannot support any conclusion about winter operations. "
                                           "To study conditions, the collector would need to keep road condition history (a config change after Release 2, not made now to avoid touching the live collector).", 8, 40, "o")


def write_technology(ctx):
    b, keep = ctx["b"], ctx["keep"]
    ws = b.sheet("Technology", "Technology evaluation: weighted decision matrices",
                 "Scores 1 (poor) to 5 (best) with evidence from 31 checked sources (Sources sheet). Weights are inputs. Orange score = engineering judgement; blue = sourced.", "a",
                 {1: 34, 2: 9})
    blocks = [("Det", "Vehicle detection", technology.DETECTION, technology.DETECTION_CRITERIA),
              ("Com", "Field communications", technology.COMMS, technology.COMMS_CRITERIA)]
    row = 5
    ctx["tech_winner"] = {}
    evidence = []
    for key, title, options, criteria in blocks:
        names = list(options)
        n_opt, n_crit = len(names), len(criteria)
        b.section_title(ws, row, 1, title, "", 3 + n_opt + 4)
        hr = row + 2
        ws.write(hr, 1, "Criterion", b.fmt(bold=True, font_color="white", bg_color=NAVY))
        ws.write(hr, 2, "Weight", b.fmt(bold=True, font_color="white", bg_color=CLASSES["i"][1], align="center"))
        for j, name in enumerate(names):
            ws.write(hr, 3 + j, name, b.fmt(bold=True, font_color="white", bg_color=NAVY, align="center", text_wrap=True))
            ws.set_column(3 + j, 3 + j, 13)
        ws.write(hr, 4 + n_opt, "Test weight", b.fmt(bold=True, font_color="white", bg_color=CLASSES["d"][1], align="center", text_wrap=True))
        ws.set_row(hr, 30)
        r0 = hr + 1
        for i, (criterion, (weight, why)) in enumerate(criteria.items()):
            r = r0 + i
            name = tech_name(key, i + 1)
            ws.write(r, 1, criterion, b.fmt())
            ws.write(r, 2, keep["names"].get(name, weight), b.fmt(num_format="0%", font_color=INPUT_FONT, bg_color=CLASSES["i"][2], align="center", border=1, border_color=LINE))
            b.wb.define_name(name, f"=Technology!$C${r + 1}")
            for j, opt in enumerate(names):
                score, ev, judgement = options[opt][criterion]
                ws.write(r, 3 + j, score, b.fmt(align="center", bg_color=CLASSES["a"][2] if judgement else CLASSES["o"][2], border=1, border_color="white"))
                evidence.append({"m": title, "o": opt, "c": criterion, "s": score, "b": "Judgement" if judgement else "Sourced", "e": ev})
        rl = r0 + n_crit - 1
        wr = f"$C${r0 + 1}:$C${rl + 1}"
        tr = f"${xl_col_to_name(4 + n_opt)}${r0 + 1}:${xl_col_to_name(4 + n_opt)}${rl + 1}"
        sel, chg = f"Sel_{key}", f"Chg_{key}"
        for i in range(n_crit):
            r = r0 + i
            this = f"$C{r + 1}"
            selw = f"INDEX({wr},MATCH({sel},$B${r0 + 1}:$B${rl + 1},0))"
            b.formula(ws, r, 4 + n_opt, f"=IFERROR(IF($B{r + 1}={sel},MAX(0,{this}+{chg}/100),{this}*(SUM({wr})-MAX(0,{selw}+{chg}/100))/(SUM({wr})-{selw})),{this})",
                      b.fmt(num_format="0.0%", align="center", bg_color=CLASSES["d"][2]))
        total_r = rl + 1
        ws.write(total_r, 1, "Weighted score (out of 5)", b.fmt(bold=True, top=1))
        b.formula(ws, total_r, 2, f"=SUM({wr})", b.fmt(num_format="0%", align="center", top=1, font_color=GREY))
        for j in range(n_opt):
            col = xl_col_to_name(3 + j)
            b.formula(ws, total_r, 3 + j, f"=SUMPRODUCT({wr},{col}${r0 + 1}:{col}${rl + 1})/SUM({wr})", b.fmt(num_format="0.00", bold=True, align="center", top=1, font_size=11))
            b.formula(ws, total_r + 1, 3 + j, f"=RANK({col}{total_r + 1},${xl_col_to_name(3)}${total_r + 1}:${xl_col_to_name(2 + n_opt)}${total_r + 1},0)", b.fmt(align="center", font_color=GREY))
            b.formula(ws, total_r + 2, 3 + j, f"=SUMPRODUCT({tr},{col}${r0 + 1}:{col}${rl + 1})/SUM({tr})", b.fmt(num_format="0.00", align="center", bg_color=CLASSES["d"][2]))
        ws.write(total_r + 1, 1, "Rank", b.fmt(font_color=GREY))
        ws.write(total_r + 2, 1, "Score with test weights", b.fmt(italic=True))
        span = f"${xl_col_to_name(3)}${total_r + 1}:${xl_col_to_name(2 + n_opt)}${total_r + 1}"
        test_span = f"${xl_col_to_name(3)}${total_r + 3}:${xl_col_to_name(2 + n_opt)}${total_r + 3}"
        heads_span = f"${xl_col_to_name(3)}${hr + 1}:${xl_col_to_name(2 + n_opt)}${hr + 1}"
        ws.write(total_r + 4, 1, "Highest score", b.fmt(bold=True))
        b.formula(ws, total_r + 4, 3, f"=INDEX({heads_span},MATCH(MAX({span}),{span},0))", b.fmt(bold=True, font_color="#375623", font_size=12))
        b.wb.define_name(f"Winner_{key}", f"=Technology!$D${total_r + 5}")
        ctx["tech_winner"][key] = f"Winner_{key}"
        ws.write(total_r + 5, 1, "Highest with test weights", b.fmt(italic=True))
        b.formula(ws, total_r + 5, 3, f"=INDEX({heads_span},MATCH(MAX({test_span}),{test_span},0))", b.fmt(italic=True, font_color="#375623"))
        # sensitivity inputs
        sc = 6 + n_opt
        ws.write(hr, sc, "Sensitivity test", b.fmt(bold=True, font_color=NAVY))
        ws.write(hr + 1, sc, "Criterion to change", b.fmt(font_color=GREY))
        ws.write(hr + 2, sc, list(criteria)[0], b.fmt(font_color=INPUT_FONT, bg_color=CLASSES["i"][2], border=1, border_color=LINE))
        ws.data_validation(hr + 2, sc, hr + 2, sc, {"validate": "list", "source": f"=$B${r0 + 1}:$B${rl + 1}"})
        ws.write(hr + 3, sc, "Change in weight (points)", b.fmt(font_color=GREY))
        ws.write(hr + 4, sc, 10, b.fmt(font_color=INPUT_FONT, bg_color=CLASSES["i"][2], border=1, border_color=LINE, align="center"))
        ws.data_validation(hr + 4, sc, hr + 4, sc, {"validate": "integer", "criteria": "between", "minimum": -30, "maximum": 30})
        b.wb.define_name(sel, f"=Technology!${xl_col_to_name(sc)}${hr + 3}")
        b.wb.define_name(chg, f"=Technology!${xl_col_to_name(sc)}${hr + 5}")
        ws.write(hr + 5, sc, "Other weights are rescaled so the total stays the same.", b.fmt(font_color=GREY, font_size=8, italic=True))
        ws.set_column(sc, sc, 26)
        # static 18-case table
        cases = technology.sensitivity(options, criteria)
        stable = sum(c["winner"] == cases[0]["winner"] for c in cases) if cases else 0
        ws.write(hr + 7, sc, f"All +/-10 point cases (Python): same winner in {stable} of {len(cases)}", b.fmt(bold=True, font_size=9))
        ws.write(hr + 8, sc, f"Smallest winning margin: {min(c['margin'] for c in cases):.2f}", b.fmt(font_size=9))
        chart = b.wb.add_chart({"type": "bar"})
        chart.add_series({"name": "Weighted score", "categories": f"=Technology!{heads_span}", "values": f"=Technology!{span}",
                          "fill": {"color": "#2F5597"}, "data_labels": {"value": True, "num_format": "0.00", "font": {"name": "Arial", "size": 8}}, "gap": 50})
        style_chart(chart, f"{title}: weighted score", None, "Score out of 5", "none")
        chart.set_x_axis({"min": 0, "max": 5, "num_font": {"name": "Arial", "size": 8}, "major_gridlines": {"visible": True, "line": {"color": "#E7E6E6"}}})
        chart.set_y_axis({"reverse": True, "num_font": {"name": "Arial", "size": 8}})
        ws.insert_chart(hr + 10, sc, chart, {"x_scale": 0.9, "y_scale": 0.75})
        row = total_r + 9
    ws.write(row, 1, "Evidence for every score: Tech Evidence sheet.", b.fmt(font_color=GREY, italic=True))
    ws.write_url(row + 1, 1, "internal:'Tech Evidence'!A1", b.fmt(font_color="#2F5597", underline=1), string="Open Tech Evidence")
    ws.freeze_panes(5, 0)
    ws = b.sheet("Tech Evidence", "Technology evaluation: evidence for every score",
                 "Source IDs in brackets refer to the Sources sheet. Judgement scores have no direct source; the sensitivity test on the Technology sheet shows they do not change the ranking.", "a")
    first, last = b.table(ws, 5, 1, "tblTechEvidence", [
        {"h": "Matrix", "k": "m", "c": "a", "w": 20, "d": "Which comparison"},
        {"h": "Option", "k": "o", "c": "a", "w": 20, "d": "Technology"},
        {"h": "Criterion", "k": "c", "c": "a", "w": 32, "d": "Criterion"},
        {"h": "Score", "k": "s", "c": "a", "w": 7, "d": "1 to 5"},
        {"h": "Basis", "k": "b", "c": "a", "w": 11, "d": "Sourced or Judgement"},
        {"h": "Evidence", "k": "e", "c": "o", "w": 90, "wrap": True, "d": "Evidence and source IDs"},
    ], evidence)
    ws.conditional_format(first, 5, last, 5, {"type": "cell", "criteria": "==", "value": '"Judgement"', "format": b.fmt(bg_color=CLASSES["a"][2])})
    ws.freeze_panes(6, 0)


def write_schedule(ctx):
    b, data, keep = ctx["b"], ctx["data"], ctx["keep"]
    ws = b.sheet("Schedule", "Conceptual implementation schedule",
                 "Hypothetical deployment of the conceptual ITS upgrade. Not the student project timeline. Dates are WORKDAY formulas from Plan_Start and the holiday list.", "c",
                 {1: 5, 2: 6, 3: 44, 4: 6, 5: 7, 6: 17, 7: 11, 8: 11, 9: 7, 10: 8})
    tasks = data["schedule"]
    top = 7
    row_of = {t["id"]: top + 1 + i for i, t in enumerate(tasks)}
    heads = ["ID", "WBS", "Task", "Days", "Preds", "Responsible", "Start", "Finish", "Slack", "Critical"]
    for j, h in enumerate(heads):
        cls = "a" if h in ("Days", "Preds") else "c" if h in ("Task", "Responsible", "WBS", "ID") else "d"
        ws.write(top, 1 + j, h, b.fmt(bold=True, font_color="white", bg_color=CLASSES[cls][1], align="center", text_wrap=True))
        b.dictionary.append(["Schedule", "Schedule grid", h, CLASSES[cls][0], "", {
            "Days": "Working days (planning assumption)", "Preds": "Finish-to-start predecessors", "Start": "WORKDAY formula from predecessors",
            "Finish": "WORKDAY formula", "Slack": "Total float from the Python critical path calculation (baseline)",
            "Critical": "On the baseline critical path"}.get(h, "")])
    ws.set_row(top, 30)
    # holidays
    hol_col = 13 + 48 + 2
    ws.write(top - 2, hol_col, "Holiday", b.fmt(bold=True, font_color="white", bg_color=CLASSES["i"][1]))
    for i in range(15):
        value = keep["holidays"][i] if i < len(keep["holidays"]) else None
        style = b.fmt(num_format="yyyy-mm-dd", font_color=INPUT_FONT, bg_color=CLASSES["i"][2], border=1, border_color=LINE)
        if isinstance(value, (datetime, date)):
            ws.write_datetime(top - 1 + i, hol_col, value if isinstance(value, datetime) else datetime(value.year, value.month, value.day), style)
        else:
            ws.write_blank(top - 1 + i, hol_col, None, style)
    b.wb.define_name("Holidays", f"=Schedule!${xl_col_to_name(hol_col)}${top}:${xl_col_to_name(hol_col)}${top + 14}")
    ws.set_column(hol_col, hol_col, 11)
    ws.write(top + 14, hol_col, "Add Ontario statutory holidays here; all dates move.", b.fmt(font_size=8, font_color=GREY, italic=True))
    nxt = 11 + 48 + 1  # hidden helper column: next free working day after each task
    for t in tasks:
        r = row_of[t["id"]]
        summary = t["summary"]
        base = b.fmt(bold=summary, bg_color="#EDEDED" if summary else None)
        ws.write(r, 1, t["id"], b.fmt(align="center", bold=summary, bg_color="#EDEDED" if summary else None))
        ws.write(r, 2, t["wbs"], base)
        ws.write(r, 3, ("" if summary else "   ") + t["name"], base)
        if summary:
            kids = [k for k in tasks if not k["summary"] and k["wbs"].split(".")[0] == t["wbs"]]
            a, z = row_of[kids[0]["id"]] + 1, row_of[kids[-1]["id"]] + 1
            for j in (4, 5, 6, 9, 10):
                ws.write_blank(r, j, None, base)
            b.formula(ws, r, 7, f"=MIN(H{a}:H{z})", b.fmt(num_format="yyyy-mm-dd", bold=True, bg_color="#EDEDED"))
            b.formula(ws, r, 8, f"=MAX(I{a}:I{z})", b.fmt(num_format="yyyy-mm-dd", bold=True, bg_color="#EDEDED"))
            continue
        ws.write(r, 4, t["days"], b.fmt(align="center"))
        ws.write(r, 5, ",".join(map(str, t["predecessors"])), b.fmt(align="center", font_color=GREY))
        ws.write(r, 6, t["responsible"], b.fmt(font_size=8))
        free = [f"${xl_col_to_name(nxt)}${row_of[p] + 1}" for p in t["predecessors"]]
        start = f"=MAX({','.join(free)})" if free else "=WORKDAY(Plan_Start-1,1,Holidays)"
        b.formula(ws, r, 7, start, b.fmt(num_format="yyyy-mm-dd"))
        b.formula(ws, r, 8, f"=IF(E{r + 1}=0,H{r + 1},WORKDAY(H{r + 1},E{r + 1}-1,Holidays))", b.fmt(num_format="yyyy-mm-dd"))
        b.formula(ws, r, nxt, f"=IF(E{r + 1}=0,H{r + 1},WORKDAY(I{r + 1},1,Holidays))", b.fmt(num_format="yyyy-mm-dd", font_color=GREY))
        ws.write(r, 9, t["slack"], b.fmt(align="center"))
        ws.write(r, 10, "Yes" if t["critical"] else "", b.fmt(align="center", bold=True, font_color="#C00000"))
    ws.set_column(nxt, nxt, 11, None, {"hidden": True})
    last = top + len(tasks)
    # weekly gantt grid
    g0 = 12
    weeks = 48
    for k in range(weeks):
        c = g0 + k
        formula = "=Plan_Start-WEEKDAY(Plan_Start,3)" if k == 0 else f"={xl_col_to_name(c - 1)}{top}+7"
        b.formula(ws, top - 1, c, formula, b.fmt(num_format="d mmm yy", rotation=90, font_size=7, align="center"))
        ws.set_column(c, c, 2.3)
    ws.set_row(top - 1, 48)
    grid = (top + 1, g0, last, g0 + weeks - 1)
    week = f"{xl_col_to_name(g0)}${top}"
    inside = f"AND({week}<=$I{top + 2},{week}+6>=$H{top + 2})"
    ws.conditional_format(*grid, {"type": "formula", "criteria": f"=AND($E{top + 2}=0,$E{top + 2}<>\"\",{inside})", "format": b.fmt(bg_color="#000000")})
    ws.conditional_format(*grid, {"type": "formula", "criteria": f"=AND($E{top + 2}=\"\",{inside})", "format": b.fmt(bg_color="#404040")})
    ws.conditional_format(*grid, {"type": "formula", "criteria": f"=AND($K{top + 2}=\"Yes\",{inside})", "format": b.fmt(bg_color="#C00000")})
    ws.conditional_format(*grid, {"type": "formula", "criteria": f"={inside}", "format": b.fmt(bg_color="#8FAADC")})
    for r in range(top + 1, last + 1):
        for c in range(g0, g0 + weeks):
            ws.write_blank(r, c, None, b.fmt(border=1, border_color="#F2F2F2"))
    r = last + 2
    ws.write(r, 3, "Legend: red = critical path, blue = has float, dark grey = phase, black = milestone. Slack and Critical come from the Python critical path calculation; "
                   "re-run the build after changing durations.", b.fmt(font_size=8, font_color=GREY, italic=True))
    ws.write(r + 1, 3, "Project finish", b.fmt(bold=True))
    b.formula(ws, r + 1, 7, f"=MAX(I{top + 2}:I{last + 1})", b.fmt(bold=True, num_format="yyyy-mm-dd"))
    ws.write(r + 2, 3, "Duration (calendar months)", b.fmt(bold=True))
    b.formula(ws, r + 2, 7, f"=ROUND((H{r + 2}-H{top + 2})/30.44,1)", b.fmt(bold=True, num_format="0.0"))
    ws.freeze_panes(top + 1, 4)


def write_conceptual(ctx):
    b = ctx["b"]
    ws = b.sheet("Conceptual", "Conceptual ITS upgrade by section",
                 "PROPOSED FOR STUDY ONLY. These are not existing or approved MTO assets. Technology follows the Technology sheet; quantities follow the Detector_Spacing scenario input.", "c",
                 {1: 8})
    rows = [{"sec": f"S{i}"} for i in range(1, 10)]
    C = "tblCorridor"
    cols = [
        {"h": "Section", "k": "sec", "c": "o", "w": 8, "d": "MTO section"},
        {"h": "From - To", "f": "=" + b.lookup("[@Section]", f"{C}[Section]", f"{C}[From]") + '&" to "&' + b.lookup("[@Section]", f"{C}[Section]", f"{C}[To]"), "c": "o", "w": 32, "d": "Section limits"},
        {"h": "Length km", "f": "=" + b.lookup("[@Section]", f"{C}[Section]", f"{C}[Length km]", "0"), "c": "o", "n": "0.000", "w": 9, "u": "km", "d": "MTO length", "t": "sum"},
        {"h": "Existing cameras", "f": "=" + b.lookup("[@Section]", f"{C}[Section]", f"{C}[Cameras]", "0"), "c": "d", "w": 9, "d": "511 cameras placed in the section", "t": "sum"},
        {"h": "Max gap if one fails km", "f": "=" + b.lookup("[@Section]", f"{C}[Section]", f"{C}[Max gap if one fails km]"), "c": "d", "n": "0.000", "w": 10, "u": "km", "d": "From Corridor"},
        {"h": "Proposed detection", "f": "=Winner_Det", "c": "c", "w": 16, "d": "Highest-scoring detection technology (Technology sheet)"},
        {"h": "Proposed detector stations", "f": "=ROUNDUP([@Length km]/Detector_Spacing,0)", "c": "c", "w": 10, "d": "Length / Detector_Spacing, rounded up (scenario)", "t": "sum"},
        {"h": "Proposed communications", "f": "=Winner_Com", "c": "c", "w": 16, "d": "Highest-scoring communications option (Technology sheet)"},
        {"h": "Camera coverage", "f": '=IF(ISNUMBER([@Max gap if one fails km]),IF([@Max gap if one fails km]>=Gap_B4,"Review: candidate for an added camera","No action indicated"),"No camera: review")', "c": "c", "w": 32, "d": "Coverage review trigger from Gap_B4"},
        {"h": "Status", "f": '="Conceptual, not approved"', "c": "c", "w": 20, "d": "Always conceptual"},
    ]
    first, last = b.table(ws, 7, 1, "tblConcept", cols, rows, total=True)
    ws.conditional_format(first, 9, last, 9, {"type": "text", "criteria": "begins with", "value": "Review", "format": b.fmt(bg_color="#EADCF4", bold=True)})
    b.note(ws, 5, 1, "No costs are shown. The only unit costs found are US 2020 figures (ITS Costs Database, T05 to T08); converting them would add assumptions an MTO engineer would rightly question. "
                     "A real design would set station spacing from MTO practice, site survey and the operations centre's needs.", 10, 30, "c")


def write_sources(ctx):
    b, data = ctx["b"], ctx["data"]
    ws = b.sheet("Sources", "Sources", "Every source cited in the workbook. S = project sources; T = technology review (each opened and checked, Dec 2026).", "o")
    rows = [{"id": s["id"], "t": s["title"], "p": s["publisher"], "d": s["date"], "u": s["url"], "use": s["use"]} for s in data["sources"]]
    rows.append({"id": "511", "t": "Ontario 511 open data (events, construction, cameras, road conditions, alerts)", "p": "Government of Ontario",
                 "d": "collected Dec 2026", "u": "https://511on.ca/developers/doc",
                 "use": "All observations. Contains information licensed under the Open Government Licence - Ontario. Provided as is."})
    first, last = b.table(ws, 5, 1, "tblSources", [
        {"h": "ID", "k": "id", "c": "o", "w": 6, "d": "Source ID"},
        {"h": "Title", "k": "t", "c": "o", "w": 60, "wrap": True, "d": "Title"},
        {"h": "Publisher", "k": "p", "c": "o", "w": 30, "wrap": True, "d": "Author or publisher"},
        {"h": "Date", "k": "d", "c": "o", "w": 14, "d": "Publication date"},
        {"h": "URL", "k": "u", "c": "o", "w": 50, "d": "Where it was read"},
        {"h": "Used for", "k": "use", "c": "o", "w": 60, "wrap": True, "d": "What it supports"},
    ], rows)
    for i, r in enumerate(rows):
        ws.set_row(first + i, 30)
        if str(r["u"]).startswith("http"):
            ws.write_url(first + i, 5, r["u"], b.fmt(font_color="#2F5597", underline=1, font_size=9), string=r["u"][:80])
    ws.freeze_panes(6, 2)


def write_dashboard(ctx):
    b, data = ctx["b"], ctx["data"]
    ws = b.sheet("Dashboard", "Highway 401 ITS corridor dashboard",
                 "Highway 400 to Highway 404/DVP. Live: every figure is a formula over the workbook's tables.", "d")
    for c in range(1, 20):
        ws.set_column(c, c, 8.6)
    window = ('="Observation window: "&TEXT(Obs_First,"mmm d, yyyy h:mm AM/PM")&" to "&TEXT(Obs_Last,"mmm d, yyyy h:mm AM/PM")&'
              '"  |  "&TEXT(Obs_Hours,"0.00")&" h  |  Toronto time  |  Source: Ontario 511 (Open Government Licence - Ontario), MTO traffic volumes"')
    ws.merge_range(4, 1, 4, 18, "", b.fmt())
    b.formula(ws, 4, 1, window, b.fmt(font_size=9, font_color=NAVY, bold=True))
    A, E = "tblAssets", "tblEvents"
    tiles = [
        ("Elapsed hours", "=Obs_Hours", "0.00", "Observed", "o"),
        ("Event-feed coverage", "=Coverage", "0%", "Derived: successful / expected polls", "d"),
        ("Unique corridor events", f"=ROWS({E}[Event ID])", "0", "Observed, located by full extent", "o"),
        ("Roadwork in effect", f'=COUNTIFS({E}[Event type],"{ROADWORK}",{E}[Schedule status],"Within stated dates")', "0", "Derived: own dates cover window", "d"),
        ("Incidents", f'=COUNTIFS({E}[Event type],"{INCIDENT}")', "0", "Observed (511 type)", "o"),
        ("Corridor cameras", f"=ROWS({A}[Asset ID])", "0", "Observed, placed by coordinates", "o"),
        ("Mean camera spacing", f'=AVERAGE({A}[Spacing to next km])*1000', '#,##0" m"', "Derived (scenario-aware)", "d"),
        ("Largest spacing", f'=MAX({A}[Spacing to next km])*1000', '#,##0" m"', "Derived (scenario-aware)", "d"),
        ("High-criticality cameras", f'=COUNTIFS({A}[Criticality],"High")', "0", "Study method (Risk sheet)", "a"),
        ("Data checks to review", '=COUNTIFS(tblChecks[Result],"REVIEW")', "0", "Data Quality sheet", "d"),
        ("Best detection option", "=Winner_Det", "@", "Technology matrix (judgement-weighted)", "a"),
        ("Best communications option", "=Winner_Com", "@", "Technology matrix (judgement-weighted)", "a"),
    ]
    for i, (label, formula, f_, foot, cls) in enumerate(tiles):
        r = 6 + (i // 6) * 4
        c = 1 + (i % 6) * 3
        b.kpi(ws, r, c, label, formula, f_, foot, cls)
        if f_ == "@":
            ws.write_formula(r + 1, c, formula, b.fmt(bold=True, font_size=13, font_color=NAVY, bg_color="white", left=1, left_color=LINE),
                             b.cache.get(f"Dashboard!{xl_rowcol_to_cell(r + 1, c)}", ""))
    # section selector
    r = 15
    b.section_title(ws, r, 1, "Section profile", "Pick a section in the yellow cell.", 6)
    ws.write(r + 2, 1, "Section", b.fmt(bold=True))
    ws.merge_range(r + 2, 2, r + 2, 3, "S1", b.fmt(font_color=INPUT_FONT, bg_color=CLASSES["i"][2], bold=True, align="center", border=1, border_color=LINE))
    ws.data_validation(r + 2, 2, r + 2, 2, {"validate": "list", "source": "=tblCorridor[Section]"} if not b.check else
                       {"validate": "list", "source": ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9"]})
    b.wb.define_name("Pick_Section", f"=Dashboard!$C${r + 3}")
    C = "tblCorridor"
    profile = [("Limits", f'={b.lookup("Pick_Section", f"{C}[Section]", f"{C}[From]")}&" to "&{b.lookup("Pick_Section", f"{C}[Section]", f"{C}[To]")}', "@"),
               ("Length", f'={b.lookup("Pick_Section", f"{C}[Section]", f"{C}[Length km]")}', '0.000" km"'),
               ("Winter ADT", f'={b.lookup("Pick_Section", f"{C}[Section]", f"{C}[Winter ADT]")}', '#,##0" veh/day"'),
               ("Cameras", f'={b.lookup("Pick_Section", f"{C}[Section]", f"{C}[Cameras]")}', "0"),
               ("High-criticality cameras", f'={b.lookup("Pick_Section", f"{C}[Section]", f"{C}[High criticality]")}', "0"),
               ("Max gap if one camera fails", f'={b.lookup("Pick_Section", f"{C}[Section]", f"{C}[Max gap if one fails km]")}', '0.000" km"'),
               ("Events touching the section", f'={b.lookup("Pick_Section", f"{C}[Section]", f"{C}[Events touching]")}', "0"),
               ("Roadwork now / later", f'={b.lookup("Pick_Section", f"{C}[Section]", f"{C}[Roadwork in effect]")}&" / "&{b.lookup("Pick_Section", f"{C}[Section]", f"{C}[Roadwork scheduled later]")}', "@"),
               ("Incidents", f'={b.lookup("Pick_Section", f"{C}[Section]", f"{C}[Incidents]")}', "0")]
    for i, (label, formula, f_) in enumerate(profile):
        ws.merge_range(r + 3 + i, 1, r + 3 + i, 3, label, b.fmt(font_color=GREY, bottom=1, bottom_color="#F2F2F2"))
        ws.merge_range(r + 3 + i, 4, r + 3 + i, 6, "", b.fmt(bottom=1, bottom_color="#F2F2F2"))
        b.formula(ws, r + 3 + i, 4, formula, b.fmt(bold=True, num_format=f_, align="left", bottom=1, bottom_color="#F2F2F2"))
    # interpretation limits
    b.note(ws, r + 13, 1, "Read with care: see Windows for uninterrupted runs. Counts describe what 511 listed, not all events, and are not rates. "
                         "Check scheduled dates before interpreting roadwork. Criticality is the consequence of losing a camera, not its condition, which is not known.",
           6, 66, "a")
    # charts
    f1, f2 = ctx["corridor_rows"]
    cc = ctx["corridor_cols"]
    chart = b.wb.add_chart({"type": "column", "subtype": "stacked"})
    for header, colour in (("Incidents", "#C00000"), ("Roadwork in effect", "#2F5597"), ("Roadwork scheduled later", "#9DC3E6"), ("Roadwork other status", "#BFBFBF")):
        col = xl_col_to_name(cc[header])
        chart.add_series({"name": header.replace("Roadwork scheduled later","Later").replace("Roadwork in effect","In effect").replace("Roadwork other status","Other"), "categories": ctx["corridor_chart_cats"], "values": f"=Corridor!${col}${f1 + 1}:${col}${f2 + 1}",
                          "fill": {"color": colour}, "gap": 60})
    style_chart(chart, "Events touching each section", "Events")
    chart.set_x_axis({"num_font": {"name": "Arial", "size": 8}, "interval_unit": 1, "line": {"color": "#BFBFBF"}})
    ws.insert_chart(r, 8, chart, {"x_scale": 0.76, "y_scale": 0.95})

    a1, a2 = ctx["asset_rows"]
    ac = ctx["asset_cols"]
    chart = b.wb.add_chart({"type": "column"})
    cats = f"=Assets!${xl_col_to_name(ac['Chainage km'])}${a1 + 1}:${xl_col_to_name(ac['Chainage km'])}${a2 + 1}"
    for header, colour in (("Chart High", "#C55A11"), ("Chart Medium", "#FFC000"), ("Chart Low", "#70AD47")):
        col = xl_col_to_name(ac[header])
        chart.add_series({"name": header.replace("Chart ", ""), "categories": cats, "values": f"=Assets!${col}${a1 + 1}:${col}${a2 + 1}",
                          "fill": {"color": colour}, "gap": 30, "overlap": 100})
    style_chart(chart, "Camera criticality along the corridor (west to east)", "Score (0-100)", "Chainage, km from Highway 400")
    chart.set_x_axis({"name": "Chainage, km from Highway 400", "num_format": "0.0", "num_font": {"name": "Arial", "size": 7, "rotation": -45},
                      "name_font": {"name": "Arial", "size": 8, "bold": False}})
    chart.set_y_axis({"min": 0, "max": 100, "name": "Score (0-100)", "num_font": {"name": "Arial", "size": 8}, "name_font": {"name": "Arial", "size": 8, "bold": False},
                      "major_gridlines": {"visible": True, "line": {"color": "#E7E6E6"}}})
    ws.insert_chart(r, 14, chart, {"x_scale": 0.76, "y_scale": 0.95})

    t1, t2 = ctx["active_rows"]
    chart = b.wb.add_chart({"type": "line"})
    for header, colour, col in (("Roadwork listed", "#2F5597", "D"), ("Incidents listed", "#C00000", "C")):
        chart.add_series({"name": header, "categories": f"='Data Active'!$B${t1 + 1}:$B${t2 + 1}",
                          "values": f"='Data Active'!${col}${t1 + 1}:${col}${t2 + 1}", "line": {"color": colour, "width": 2}})
    style_chart(chart, "Events listed in each poll", "Events listed", None)
    chart.set_x_axis({"text_axis": True, "num_format": "h:mm", "num_font": {"name": "Arial", "size": 7, "rotation": -45},
                      "line": {"color": "#BFBFBF"}, "interval_unit": 3})
    chart.set_y_axis({"min": 0, "name": "Events listed", "num_font": {"name": "Arial", "size": 8}, "name_font": {"name": "Arial", "size": 8, "bold": False},
                      "major_gridlines": {"visible": True, "line": {"color": "#E7E6E6"}}})
    ws.insert_chart(r + 15, 8, chart, {"x_scale": 0.76, "y_scale": 0.85})

    chart = b.wb.add_chart({"type": "column"})
    col = xl_col_to_name(ac["Spacing to next km"])
    chart.add_series({"name": "Spacing to next camera", "categories": cats, "values": f"=Assets!${col}${a1 + 1}:${col}${a2 + 1}",
                      "fill": {"color": "#5B9BD5"}, "gap": 30})
    style_chart(chart, "Spacing to the next camera in service", "km", "Chainage of camera, km", "none")
    chart.set_x_axis({"name": "Chainage of camera, km", "num_format": "0.0", "num_font": {"name": "Arial", "size": 7, "rotation": -45},
                      "name_font": {"name": "Arial", "size": 8, "bold": False}})
    ws.insert_chart(r + 15, 14, chart, {"x_scale": 0.76, "y_scale": 0.85})
    ws.set_landscape()
    ws.fit_to_pages(1, 1)


def write_home(ctx, order):
    b = ctx["b"]
    ws = b.sheet("Home", "Intelligent Highway Infrastructure Management System",
                 "ITS asset management and corridor analysis workbook: Highway 401, Highway 400 to Highway 404/Don Valley Parkway (15.951 km)", "o",
                 {1: 22, 2: 60})
    ws.write_blank(1, 14, None)
    text = ("A student portfolio project built on public data: about 2 hours of Ontario 511 observations collected by a Python pipeline, MTO traffic volumes, "
            "and 31 checked technical sources. It shows how an ITS asset register, criticality and risk assessment, maintenance planning, technology evaluation "
            "and data quality checks fit together. It is not an MTO product, an MTO-approved design or an operational system.")
    b.note(ws, 5, 1, text, 8, 48)
    ws.write(7, 1, "Data window", b.fmt(bold=True, font_color=NAVY))
    b.formula(ws, 7, 2, '=TEXT(Obs_First,"mmm d, yyyy h:mm AM/PM")&" to "&TEXT(Obs_Last,"mmm d h:mm AM/PM")&" Toronto time ("&TEXT(Obs_Hours,"0.00")&" h, "&TEXT(Coverage,"0%")&" of expected polls)"', b.fmt())
    ws.write(8, 1, "Built", b.fmt(bold=True, font_color=NAVY))
    ws.write(8, 2, datetime.now(TORONTO).strftime("%Y-%m-%d %H:%M") + " by src/workbook.py from outputs/analysis", b.fmt())

    b.section_title(ws, 10, 1, "How to read the colours", "", 8)
    for i, (code, (name, dark, light, meaning)) in enumerate(CLASSES.items()):
        r = 12 + i
        ws.write(r, 1, name, b.fmt(bold=True, font_color="white", bg_color=dark))
        style = b.fmt(bg_color=light, font_color=INPUT_FONT if code == "i" else INK)
        ws.merge_range(r, 2, r, 8, meaning, style)
    ws.write(17, 1, "Table headers carry the colour of their column's class.", b.fmt(font_color=GREY, font_size=8, italic=True))

    b.section_title(ws, 19, 1, "Sheets", "", 8)
    purpose = {
        "Dashboard": "KPIs, section profile selector and charts",
        "Corridor": "Nine MTO sections: traffic, cameras, events, gaps",
        "Assets": "Camera register with live criticality, risk inputs and outage scenario",
        "Risk": "Score method, most critical cameras, risk matrix, score drivers",
        "Maintenance": "24-month inspection plan and workload",
        "Events": "Every corridor event with censoring and schedule flags",
        "Roadwork": "Roadwork extent by section",
        "Road Conditions": "Latest road condition records",
        "Data Quality": "Coverage, poll outcomes, checks, findings log",
        "Technology": "Detection and communications matrices with live sensitivity",
        "Tech Evidence": "Evidence and source for every technology score",
        "Schedule": "Conceptual deployment schedule with formula Gantt",
        "Conceptual": "Proposed (not existing) upgrade by section",
        "Assumptions": "Every parameter and assumption, under Excel names",
        "Dictionary": "Every column: meaning, unit, class",
        "Sources": "All sources with links",
        "Windows": "Continuous runs, eligible incidents and duration samples", "Data Cameras": "All Highway 401 cameras", "Data Polls": "Collector poll log", "Data Active": "Events listed per poll",
    }
    r = 21
    for name, cls in order[1:]:
        ws.write_url(r, 1, f"internal:'{name}'!A1", b.fmt(font_color="#2F5597", underline=1, bold=True), string=name)
        ws.write(r, 2, purpose.get(name, ""), b.fmt())
        ws.write(r, 3, CLASSES[cls][0] if cls in CLASSES else "", b.fmt(font_color=CLASSES.get(cls, ("", GREY))[1], font_size=8))
        r += 1
    b.section_title(ws, r + 1, 1, "Refreshing with new observations", "", 8)
    steps = ["1. Leave the collector running. In a second PowerShell window, from the project folder: .\\refresh_all.bat",
             "2. That runs python -m src.refresh (reads a copy of the raw data) and python -m src.workbook (rebuilds this file).",
             "3. Close this workbook in Excel first. Your inputs (yellow cells and named parameters) are carried over.",
             "4. Optional: add PivotTables and slicers on tblEvents and tblAssets (steps in docs/phase_6_workbook.md)."]
    for i, step in enumerate(steps):
        ws.merge_range(r + 3 + i, 1, r + 3 + i, 8, step, b.fmt())
    b.note(ws, r + 8, 1, "Contains information licensed under the Open Government Licence - Ontario. Ontario 511 data is provided as is, without warranty. "
                         "Camera records describe location and published status only; physical condition is not known and is not assessed.", 8, 30)
    ws.hide_gridlines(2)


def write_dictionary(ctx):
    b = ctx["b"]
    ws = b.sheet("Dictionary", "Data dictionary", "Every column of every table, with its class, unit and meaning. Generated with the workbook, so it cannot drift from it.", "o")
    rows = [{"s": d[0], "t": d[1], "c": d[2], "k": d[3], "u": d[4], "m": d[5]} for d in b.dictionary]
    first, last = b.table(ws, 5, 1, "tblDictionary", [
        {"h": "Sheet", "k": "s", "c": "o", "w": 14, "d": "Sheet"},
        {"h": "Table", "k": "t", "c": "o", "w": 16, "d": "Table or block"},
        {"h": "Column", "k": "c", "c": "o", "w": 26, "d": "Column header or parameter"},
        {"h": "Class", "k": "k", "c": "o", "w": 11, "d": "Observed, Derived, Assumption, Conceptual or Input"},
        {"h": "Unit", "k": "u", "c": "o", "w": 14, "d": "Unit"},
        {"h": "Meaning", "k": "m", "c": "o", "w": 90, "wrap": True, "d": "Definition"},
    ], rows)
    for name, (label, dark, light, _) in CLASSES.items():
        ws.conditional_format(first, 4, last, 4, {"type": "cell", "criteria": "==", "value": f'"{label}"', "format": b.fmt(font_color=dark, bold=True)})
    ws.freeze_panes(6, 0)


# ---------------------------------------------------------------- recalculation check and main
def recalc_values(path: Path) -> dict:
    """Recalculate a --check build in LibreOffice and return {sheet!cell: value}."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {}
    from openpyxl import load_workbook
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        profile = tmp / "profile" / "user"
        profile.mkdir(parents=True)
        (profile / "registrymodifications.xcu").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><oor:items xmlns:oor="http://openoffice.org/2001/registry" '
            'xmlns:xs="http://www.w3.org/2001/XMLSchema"><item oor:path="/org.openoffice.Office.Calc/Formula/Load">'
            '<prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item></oor:items>')
        out = tmp / "out"
        subprocess.run([soffice, f"-env:UserInstallation={profile.parent.as_uri()}", "--headless", "--convert-to", "xlsx",
                        "--outdir", str(out), str(path)], check=True, capture_output=True, timeout=300)
        book = load_workbook(out / path.name, data_only=True, read_only=True)  # read-only skips chart parsing
        values = {}
        for ws in book.worksheets:
            for row in ws.iter_rows():
                for cell in row:
                    if getattr(cell, "value", None) is not None and hasattr(cell, "coordinate"):
                        value = cell.value
                        if isinstance(value, datetime):  # cached formula results must be Excel serial numbers
                            value = (value - datetime(1899, 12, 30)).total_seconds() / 86400
                        elif isinstance(value, date):
                            value = (value - date(1899, 12, 30)).days
                        values[f"{ws.title}!{cell.coordinate}"] = value
        book.close()
        return values


def main(argv: list[str] | None = None) -> Path:
    args = argv if argv is not None else sys.argv[1:]
    check = "--check" in args
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / (NAME.replace(".xlsx", "_check.xlsx") if check else NAME)
    keep = previous_inputs(OUT / NAME)
    if check:
        build(target, check=True, keep=keep)
        return target
    cache = {}
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "probe.xlsx"
        build(probe, check=True, keep=keep)
        try:
            cache = recalc_values(probe)
        except Exception as error:  # LibreOffice missing or failed: Excel recalculates on open anyway
            print(f"Note: cached values not computed ({type(error).__name__}); Excel will calculate on open.")
    try:
        from src.presentation401 import polish
        with tempfile.TemporaryDirectory(dir=OUT) as staging:
            draft = Path(staging) / target.name
            build(draft, cache, check=False, keep=keep)
            polish(draft)
            draft.replace(target)
    except PermissionError:
        raise SystemExit(f"Could not write {target}. Close it in Excel and run again.")
    print(f"Wrote {target}" + ("" if cache else " (values calculate when opened in Excel)"))
    if keep["names"] or keep["assets"]:
        print(f"Kept your inputs from the previous workbook (parameters, technology weights, and {len(keep['assets'])} camera rows).")
    return target


if __name__ == "__main__":
    main()
