"""System architecture: conceptual field ITS versus the student software actually built.

    python -m src.architecture

One specification (coordinates in millimetres on a 420 x 336 mm sheet) produces:
    engineering/architecture/system_architecture.png   300 dpi preview
    engineering/architecture/system_architecture.svg   vector
    engineering/architecture/system_architecture.drawio editable (diagrams.net)
    engineering/architecture/visio_reference_layout.md  every shape and connector, measured, for Visio

check() verifies that text fits its box, no text overlaps, and no connector crosses text or an unrelated box.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from xml.sax.saxutils import escape

from src.config import PROJECT_ROOT

OUT = PROJECT_ROOT / "engineering" / "architecture"
W, H = 420, 336
FIG_ID, REV, DATE = "FIG-ARCH-01", "B", "2026-12-23"
NAVY, TEAL, GREY, INK, MUTED = "#1F3864", "#1B7F79", "#7F7F7F", "#262626", "#595959"
PURPLE, ORANGE = "#6A4C93", "#C55A11"


@dataclass
class Box:
    id: str
    x: float
    y: float
    w: float
    h: float
    name: str
    lines: list[str] = field(default_factory=list)
    kind: str = "proposed"   # existing, proposed, external, software, data, deliverable, note


@dataclass
class Group:
    id: str
    x: float
    y: float
    w: float
    h: float
    label: str
    kind: str                # zone-a, band, zone-c, zone-d, cabinet, boundary
    label_at: tuple[float, float, str] = (0, 0, "left")
    sub: str = ""


@dataclass
class Edge:
    id: str
    points: list[tuple[float, float]]
    kind: str                # data, control, power, internet, software, imported, link, published
    arrow: bool = True
    label: str = ""
    label_at: tuple[float, float, str] = (0, 0, "center")


GROUPS = [
    Group("zone_a", 10, 22, 400, 148, "A   CONCEPTUAL FIELD ITS", "zone-a", (14, 28.5, "left"),
          "proposed for study; nothing here is an existing or approved MTO asset unless marked existing"),
    Group("cabinet", 116, 36, 140, 104, "Roadside cabinet (proposed)", "cabinet", (120, 41.5, "left")),
    Group("mto", 344, 34, 62, 68, "MTO internal (not modelled)", "boundary", (347, 39.5, "left")),
    Group("band", 10, 175, 400, 26, "EXTERNAL SYSTEM BOUNDARY: public Internet", "band", (406, 198.5, "right")),
    Group("zone_c", 10, 206, 272, 94, "C   STUDENT SOFTWARE (built and tested)", "zone-c", (278, 212.5, "right")),
    Group("zone_d", 288, 206, 122, 94, "D   INDEPENDENT DELIVERABLES", "zone-d", (292, 212.5, "left"),
          "no data dependency on incident analytics"),
]

BOXES = [
    Box("cctv", 24, 40, 72, 24, "CCTV camera", ["Existing (per 511 listing)", "IP video, PTZ"], "existing"),
    Box("radar", 24, 74, 72, 24, "Radar detector station", ["Proposed", "side-fire, all lanes"]),
    Box("dms", 24, 108, 72, 24, "Dynamic message sign", ["Proposed", "with sign controller"]),
    Box("ctrl", 126, 48, 120, 20, "Field controller / device server", ["polls devices, logs faults"]),
    Box("switch", 126, 74, 120, 24, "Managed Ethernet switch", ["industrial temperature range", "copper in cabinet, fibre uplink"]),
    Box("pdu", 126, 106, 56, 26, "Power distribution", ["breakers, surge protection,", "feeds all equipment"]),
    Box("ups", 190, 106, 56, 26, "UPS", ["battery backup for", "controller and network"]),
    Box("utility", 190, 146, 56, 18, "Utility supply", ["service and disconnect"]),
    Box("fibre", 268, 74, 64, 24, "Fibre optic backbone", ["communications medium", "(single-mode fibre)"]),
    Box("toc", 350, 48, 50, 46, "Traffic operations\ncentre", ["Existing (MTO)", "COMPASS", "monitoring and", "device control"], "existing"),
    Box("protocols", 264, 108, 74, 34, "Application protocols", ["over TCP/IP on Ethernet:", "NTCIP 1205  CCTV control", "NTCIP 1209  detector data",
                                                              "NTCIP 1203  message signs", "IP video stream"], "note"),
    Box("api", 150, 179, 120, 18, "Ontario 511 public API", ["external system, open data (OGL-Ontario)"], "external"),
    Box("collector", 18, 222, 60, 22, "Collector", ["5 endpoints, rate limit,", "retries, poll log"], "software"),
    Box("raw", 88, 222, 52, 22, "Raw store", ["gzip JSON files", "(never altered)"], "software"),
    Box("snapshot", 150, 222, 56, 22, "Analysis snapshot", ["read-only copy", "of the raw data"], "software"),
    Box("analysis", 216, 222, 60, 22, "Analysis", ["censoring, extent,", "camera register"], "software"),
    Box("live", 18, 262, 60, 20, "Live database", ["SQLite, rebuilt", "every 30 minutes"], "software"),
    Box("reference", 88, 262, 52, 20, "MTO reference data", ["AADT, section", "lengths (S04)"], "data"),
    Box("outputs", 150, 262, 126, 20, "Outputs", ["analysis CSVs, figures (PNG, SVG),", "Excel workbook, technical report"], "software"),
    Box("sources", 296, 224, 100, 12, "Technical sources and assumptions", [], "data"),
    Box("tech", 296, 242, 100, 16, "Technology evaluation", ["weighted matrices, sensitivity"], "deliverable"),
    Box("schedule", 296, 262, 100, 16, "Implementation schedule", ["MS Project XML, Gantt"], "deliverable"),
    Box("dxf", 296, 282, 100, 16, "DXF drawing ITS-001", ["schematic, not for construction"], "deliverable"),
]

EDGES = [
    # field devices <-> switch: status and data up (navy), control down (purple)
    Edge("cctv_data", [(96, 49), (112, 49), (112, 77), (126, 77)], "data"),
    Edge("cctv_ctrl", [(126, 81), (108, 81), (108, 55), (96, 55)], "control"),
    Edge("radar_data", [(96, 87), (126, 87)], "data"),
    Edge("dms_status", [(96, 117), (108, 117), (108, 91), (126, 91)], "data"),
    Edge("dms_ctrl", [(126, 95), (112, 95), (112, 123), (96, 123)], "control"),
    Edge("ctrl_switch", [(186, 68), (186, 74)], "link", arrow=False),
    Edge("switch_fibre_data", [(246, 82), (268, 82)], "data"),
    Edge("fibre_switch_ctrl", [(268, 90), (246, 90)], "control"),
    Edge("fibre_toc_data", [(332, 82), (350, 82)], "data"),
    Edge("toc_fibre_ctrl", [(350, 90), (332, 90)], "control"),
    # power
    Edge("utility_ups", [(218, 146), (218, 132)], "power"),
    Edge("ups_pdu", [(190, 119), (182, 119)], "power"),
    Edge("pdu_bus", [(140, 132), (140, 145), (16, 145), (16, 60), (24, 60)], "power"),
    Edge("pdu_radar", [(16, 94), (24, 94)], "power"),
    Edge("pdu_dms", [(16, 128), (24, 128)], "power"),
    # external boundary
    Edge("toc_api", [(375, 94), (375, 188), (270, 188)], "published", label="511 publication (process not modelled)",
         label_at=(322, 186, "center")),
    Edge("api_collector", [(160, 197), (160, 213), (48, 213), (48, 222)], "internet", label="HTTPS GET, API key, read only",
         label_at=(56, 219.5, "left")),
    # student software
    Edge("collector_raw", [(78, 233), (88, 233)], "software"),
    Edge("raw_snapshot", [(140, 233), (150, 233)], "software"),
    Edge("snapshot_analysis", [(206, 233), (216, 233)], "software"),
    Edge("collector_live", [(48, 244), (48, 262)], "software"),
    Edge("reference_analysis", [(114, 262), (114, 253), (228, 253), (228, 244)], "software"),
    Edge("analysis_outputs", [(262, 244), (262, 262)], "software"),
    # independent deliverables
    Edge("sources_bus", [(396, 230), (404, 230), (404, 290), (396, 290)], "software"),
    Edge("sources_tech", [(404, 250), (396, 250)], "software"),
    Edge("sources_schedule", [(404, 270), (396, 270)], "software"),
    Edge("tech_outputs", [(296, 250), (285, 250), (285, 274), (276, 274)], "imported"),
    Edge("schedule_join", [(296, 270), (285, 270)], "imported", arrow=False),
]

EDGE_STYLE = {  # colour, matplotlib dashes, drawio dashPattern, legend label
    "data": (NAVY, "-", "", "Data and status flow"),
    "control": (PURPLE, "-", "", "Control commands"),
    "power": (ORANGE, (0, (6, 2, 1.5, 2)), "8 3 2 3", "Electrical power"),
    "internet": (GREY, (0, (4, 2)), "6 4", "Public Internet (HTTPS)"),
    "software": ("#404040", "-", "", "Software or file flow"),
    "imported": (GREY, (0, (1, 2)), "1 3", "Imported into workbook"),
    "link": ("#A6A6A6", "-", "", "Ethernet link (no direction)"),
    "published": (GREY, (0, (2, 2)), "3 3", "Publication (not modelled)"),
}
BOX_STYLE = {  # edge colour, fill, dashed, legend label
    "existing": (NAVY, "#FFFFFF", False, "Existing (public sources)"),
    "proposed": (NAVY, "#FFFFFF", True, "Proposed (conceptual)"),
    "external": (GREY, "#EDEDED", False, "External system"),
    "software": (TEAL, "#FFFFFF", False, "Built and tested software"),
    "data": (GREY, "#F7F7F7", False, "Input data"),
    "deliverable": ("#404040", "#FFFFFF", False, "Generated deliverable"),
    "note": ("#BFBFBF", "#FAFAFA", False, ""),
}
GROUP_STYLE = {  # edge, fill, dashed, linewidth
    "zone-a": (NAVY, "#F6F8FC", False, 0.9), "cabinet": (NAVY, "#FFFFFF", True, 0.8), "boundary": (GREY, "none", True, 0.7),
    "band": (GREY, "#F2F2F2", True, 0.7), "zone-c": (TEAL, "none", False, 1.2), "zone-d": ("#404040", "none", False, 0.9),
}
SIZES = {"title": 11, "subtitle": 7, "zone": 6.8, "group": 6.2, "name": 7.4, "line": 6.2, "edge": 6.0, "legend": 6.2, "block": 6.2}
UNIT_PT = 11 * 72 / W          # points per millimetre on the 11 in wide preview


def _pt_to_units(pt: float) -> float:
    return pt / UNIT_PT


# ---------------------------------------------------------------- matplotlib preview
def render(path_png, path_svg=None, return_fig: bool = False):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch, Rectangle
    from src import figure_style  # noqa: F401  (fonts)

    fig = plt.figure(figsize=(11, 11 * H / W))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    tags = []   # (text artist, owner box or None, edge id or None)

    def text(x, y, s, size, owner=None, edge=None, **kw):
        t = ax.text(x, y, s, fontsize=size, color=kw.pop("color", INK), **kw)
        tags.append((t, owner, edge))
        return t

    text(10, 8, "Highway 401 ITS Corridor Study: System Architecture", SIZES["title"], weight="bold", color=NAVY, va="top")
    text(10, 15.5, "Conceptual field ITS (proposed) and the student data software actually built. Their only interface is the public "
                   "Ontario 511 feed.", SIZES["subtitle"], color=MUTED, va="top")
    for g in GROUPS:
        edge, fill, dashed, lw = GROUP_STYLE[g.kind]
        ax.add_patch(Rectangle((g.x, g.y), g.w, g.h, facecolor=fill, edgecolor=edge, lw=lw, ls=(0, (4, 2)) if dashed else "-", zorder=0))
        x, y, ha = g.label_at
        size = SIZES["zone"] if g.kind.startswith(("zone", "band")) else SIZES["group"]
        weight = "bold" if g.kind.startswith(("zone", "band")) else "normal"
        text(x, y, g.label, size, weight=weight, ha=ha, va="baseline", color=NAVY if g.kind != "boundary" else MUTED)
        if g.sub:
            if g.kind == "zone-a":
                text(x + 61, y, g.sub, SIZES["group"], ha="left", va="baseline", color=MUTED, style="italic")
            else:
                text(x, y + 5.5, g.sub, SIZES["group"], ha=ha, va="baseline", color=MUTED, style="italic")
    for b in BOXES:
        edge, fill, dashed, label = BOX_STYLE[b.kind]
        ax.add_patch(FancyBboxPatch((b.x, b.y), b.w, b.h, boxstyle="round,pad=0,rounding_size=1.6", facecolor=fill, edgecolor=edge,
                                    lw=1.0 if b.kind != "note" else 0.6, ls=(0, (3, 1.6)) if dashed else "-", zorder=2))
        cx, y = b.x + b.w / 2, b.y + 2.6
        align = "center"
        if b.kind == "note":
            cx, align = b.x + 3, "left"
        name_step, line_step = _pt_to_units(SIZES["name"]) * 1.22, _pt_to_units(SIZES["line"]) * 1.32
        for part in b.name.split("\n"):
            text(cx, y, part, SIZES["name"], owner=b, weight="bold", ha=align, va="top", zorder=3)
            y += name_step
        y += 0.6
        for line in b.lines:
            text(cx, y, line, SIZES["line"], owner=b, ha=align, va="top", color=INK if b.kind != "note" else INK, zorder=3,
                 family="monospace" if b.kind == "note" and line.startswith("NTCIP") else None)
            y += line_step
    for e in EDGES:
        colour, dash, _, _ = EDGE_STYLE[e.kind]
        xs, ys = zip(*e.points)
        ax.plot(xs, ys, color=colour, lw=0.9 if e.kind not in ("power",) else 1.0, ls=dash, zorder=1.5, solid_capstyle="butt")
        if e.arrow:
            ax.annotate("", xy=e.points[-1], xytext=e.points[-2], zorder=1.6,
                        arrowprops={"arrowstyle": "-|>,head_length=0.45,head_width=0.22", "color": colour, "lw": 0, "shrinkA": 0, "shrinkB": 0})
        if e.label:
            x, y, ha = e.label_at
            text(x, y, e.label, SIZES["edge"], edge=e.id, ha=ha, va="baseline", color=MUTED, style="italic")
    _legend(ax, text)
    _title_block(ax, text)
    if return_fig:
        return fig, ax, tags
    fig.savefig(path_png, dpi=300)
    if path_svg:
        fig.savefig(path_svg)
    plt.close(fig)


def _legend(ax, text):
    from matplotlib.patches import FancyBboxPatch, Rectangle
    x0, y0, w, h = 10, 305, 272, 27
    ax.add_patch(Rectangle((x0, y0), w, h, facecolor="white", edgecolor="#BFBFBF", lw=0.6))
    text(x0 + 3, y0 + 5, "LEGEND", SIZES["legend"], weight="bold", color=NAVY, va="baseline")
    cols = [x0 + 30, x0 + 89, x0 + 148, x0 + 207]
    lines = ["data", "control", "power", "internet", "software", "imported", "link", "published"]
    for i, kind in enumerate(lines):
        colour, dash, _, label = EDGE_STYLE[kind]
        x, y = cols[i % 4], y0 + 5 + (i // 4) * 7 - 1.2
        ax.plot([x, x + 10], [y, y], color=colour, ls=dash, lw=1.0)
        if kind not in ("link",):
            ax.annotate("", xy=(x + 11, y), xytext=(x + 6, y), arrowprops={"arrowstyle": "-|>,head_length=0.4,head_width=0.2",
                                                                         "color": colour, "lw": 0, "shrinkA": 0, "shrinkB": 0})
        text(x + 13, y + 1.2, label, SIZES["legend"], va="baseline")
    boxes = ["existing", "proposed", "external", "software"]
    for i, kind in enumerate(boxes):
        edge, fill, dashed, label = BOX_STYLE[kind]
        x, y = cols[i], y0 + 19
        ax.add_patch(FancyBboxPatch((x, y - 2.2), 10, 4.4, boxstyle="round,pad=0,rounding_size=0.8", facecolor=fill, edgecolor=edge,
                                    lw=0.9, ls=(0, (3, 1.6)) if dashed else "-"))
        text(x + 13, y + 1.2, label, SIZES["legend"], va="baseline")


def _title_block(ax, text):
    from matplotlib.patches import Rectangle
    x0, y0, w, h = 288, 305, 122, 27
    ax.add_patch(Rectangle((x0, y0), w, h, facecolor="white", edgecolor=NAVY, lw=0.9))
    for yy in (y0 + 7, y0 + 14):
        ax.plot([x0, x0 + w], [yy, yy], color=NAVY, lw=0.5)
    for xx in (x0 + 44, x0 + 66):
        ax.plot([xx, xx], [y0, y0 + 7], color=NAVY, lw=0.5)
    text(x0 + 2.5, y0 + 5, FIG_ID, SIZES["block"], weight="bold", color=NAVY, va="baseline")
    text(x0 + 46.5, y0 + 5, f"Rev {REV}", SIZES["block"], va="baseline")
    text(x0 + 68.5, y0 + 5, DATE, SIZES["block"], va="baseline")
    text(x0 + 2.5, y0 + 12, "Highway 401 ITS study: system architecture", SIZES["block"], weight="bold", va="baseline")
    text(x0 + 2.5, y0 + 19.2, "CONCEPTUAL DESIGN FOR STUDY ONLY. Not for design or", SIZES["block"], color="#9C0006", va="baseline")
    text(x0 + 2.5, y0 + 24.2, "construction. Not an MTO system. Drawn by: student.", SIZES["block"], color="#9C0006", va="baseline")


# ---------------------------------------------------------------- QA
def check() -> list[str]:
    """Text inside its box, no overlapping text, no connector through text or an unrelated box."""
    import matplotlib.pyplot as plt
    fig, ax, tags = render(None, return_fig=True)
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    to_disp = ax.transData.transform
    problems = []
    boxes = [(t.get_window_extent(r).padded(-0.3), owner, edge, t.get_text()) for t, owner, edge in tags if t.get_text().strip()]
    for bb, owner, _, s in boxes:
        if owner is not None:
            (x0, y0), (x1, y1) = to_disp((owner.x + 0.8, owner.y + owner.h - 0.4)), to_disp((owner.x + owner.w - 0.8, owner.y + 0.4))
            if bb.x0 < x0 or bb.x1 > x1 or bb.y0 < y0 or bb.y1 > y1:
                problems.append(f"text outside box {owner.id}: '{s}'")
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if boxes[i][0].overlaps(boxes[j][0]):
                problems.append(f"text overlap: '{boxes[i][3]}' / '{boxes[j][3]}'")
    rects = {b.id: b for b in BOXES}
    for e in EDGES:
        for (ax_, ay), (bx, by) in zip(e.points, e.points[1:]):
            n = max(2, int(max(abs(bx - ax_), abs(by - ay)) / 0.5))
            for k in range(1, n):
                px, py = ax_ + (bx - ax_) * k / n, ay + (by - ay) * k / n
                dx, dy = to_disp((px, py))
                for bb, _, edge, s in boxes:
                    if edge != e.id and bb.contains(dx, dy):
                        problems.append(f"connector {e.id} crosses text '{s}'")
                        break
                for b in rects.values():
                    if b.x + 0.5 < px < b.x + b.w - 0.5 and b.y + 0.5 < py < b.y + b.h - 0.5:
                        problems.append(f"connector {e.id} passes through box {b.id}")
                        break
    plt.close(fig)
    return sorted(set(problems))


# ---------------------------------------------------------------- drawio and Visio reference
S = 3  # drawio pixels per millimetre


def drawio() -> str:
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']

    def vertex(cid, value, x, y, w, h, style):
        cells.append(f'<mxCell id="{cid}" value="{escape(value, {chr(34): "&quot;"})}" style="{style}" vertex="1" parent="1">'
                     f'<mxGeometry x="{x * S:.0f}" y="{y * S:.0f}" width="{w * S:.0f}" height="{h * S:.0f}" as="geometry"/></mxCell>')

    vertex("title", "<b>Highway 401 ITS Corridor Study: System Architecture</b>", 10, 4, 300, 8,
           "text;html=1;align=left;verticalAlign=middle;fontSize=20;fontColor=#1F3864;")
    for g in GROUPS:
        edge, fill, dashed, lw = GROUP_STYLE[g.kind]
        label = f"<b>{escape(g.label)}</b>" + (f"<br><i>{escape(g.sub)}</i>" if g.sub else "")
        align = "right" if g.label_at[2] == "right" else "left"
        vertex(g.id, label, g.x, g.y, g.w, g.h,
               f"rounded=0;whiteSpace=wrap;html=1;verticalAlign=top;align={align};spacingLeft=8;spacingRight=8;spacingTop=2;"
               f"fontSize=11;fontColor={NAVY};strokeColor={edge};fillColor={'none' if fill == 'none' else fill};"
               f"dashed={int(dashed)};container=0;")
    for b in BOXES:
        edge, fill, dashed, _ = BOX_STYLE[b.kind]
        value = "<b>" + "<br>".join(escape(p) for p in b.name.split("\n")) + "</b>" + "".join(f"<br>{escape(line)}" for line in b.lines)
        align = "left;spacingLeft=6" if b.kind == "note" else "center"
        vertex(b.id, value, b.x, b.y, b.w, b.h,
               f"rounded=1;arcSize=8;whiteSpace=wrap;html=1;verticalAlign=top;spacingTop=2;align={align};fontSize=11;"
               f"strokeColor={edge};fillColor={fill};dashed={int(dashed)};")
    for e in EDGES:
        colour, _, pattern, _ = EDGE_STYLE[e.kind]
        style = (f"endArrow={'block;endFill=1' if e.arrow else 'none'};html=1;rounded=0;strokeColor={colour};strokeWidth=1.5;"
                 + (f"dashed=1;dashPattern={pattern};" if pattern else ""))
        (sx, sy), (tx, ty), mid = e.points[0], e.points[-1], e.points[1:-1]
        pts = "".join(f'<mxPoint x="{x * S:.0f}" y="{y * S:.0f}"/>' for x, y in mid)
        cells.append(f'<mxCell id="{e.id}" value="" style="{style}" edge="1" parent="1"><mxGeometry relative="1" as="geometry">'
                     f'<mxPoint x="{sx * S:.0f}" y="{sy * S:.0f}" as="sourcePoint"/><mxPoint x="{tx * S:.0f}" y="{ty * S:.0f}" as="targetPoint"/>'
                     + (f'<Array as="points">{pts}</Array>' if pts else "") + "</mxGeometry></mxCell>")
        if e.label:
            x, y, ha = e.label_at
            width = 100
            left = x - width / 2 if ha == "center" else x
            vertex(f"{e.id}_label", f"<i>{escape(e.label)}</i>", left, y - 4.5, width, 5,
                   f"text;html=1;align={'center' if ha == 'center' else 'left'};fontSize=10;fontColor={MUTED};")
    legend = "<b>LEGEND</b><br>" + "<br>".join(f'<font color="{c}">&#9472;&#9472;&#9654;</font> {escape(lbl)}' for c, _, _, lbl in EDGE_STYLE.values())
    legend += "<br>Solid box: existing &#183; dashed box: proposed &#183; grey: external &#183; teal: built software"
    vertex("legend", legend, 10, 305, 272, 27, "rounded=0;whiteSpace=wrap;html=1;align=left;verticalAlign=top;spacingLeft=6;fontSize=10;strokeColor=#BFBFBF;")
    block = (f"<b>{FIG_ID}</b> &#183; Rev {REV} &#183; {DATE}<br><b>Highway 401 ITS study: system architecture</b><br>"
             '<font color="#9C0006">CONCEPTUAL DESIGN FOR STUDY ONLY. Not for design or construction. Not an MTO system.</font>')
    vertex("title_block", block, 288, 305, 122, 27, f"rounded=0;whiteSpace=wrap;html=1;align=left;verticalAlign=top;spacingLeft=6;fontSize=10;strokeColor={NAVY};")
    return (f'<mxfile host="python"><diagram name="{FIG_ID} Rev {REV}"><mxGraphModel grid="1" gridSize="10" pageWidth="{W * S}" '
            f'pageHeight="{H * S}"><root>' + "".join(cells) + "</root></mxGraphModel></diagram></mxfile>")


def visio_reference() -> str:
    rows = ["# Visio reference layout", "",
            f"{FIG_ID} Rev {REV}, {DATE}. Page: custom 420 x 336 mm, landscape, origin top-left (Visio measures from bottom-left: "
            "Visio Y = 336 - Y - height for shapes). All values in millimetres. The PNG preview is the visual reference.", "",
            "## Containers (draw first, send to back)", "", "| ID | Label | X | Y | Width | Height | Line |", "|---|---|---|---|---|---|---|"]
    for g in GROUPS:
        edge, fill, dashed, lw = GROUP_STYLE[g.kind]
        rows.append(f"| {g.id} | {g.label} | {g.x} | {g.y} | {g.w} | {g.h} | {'dashed' if dashed else 'solid'} {edge} |")
    rows += ["", "## Shapes (rounded rectangle, text top-centred; name bold 9 pt, lines 8 pt)", "",
             "| ID | Name | Lines | X | Y | Width | Height | Style |", "|---|---|---|---|---|---|---|---|"]
    for b in BOXES:
        rows.append(f"| {b.id} | {b.name.replace(chr(10), ' ')} | {'; '.join(b.lines)} | {b.x} | {b.y} | {b.w} | {b.h} | {BOX_STYLE[b.kind][3] or 'note'} |")
    rows += ["", "## Connectors (use Visio's right-angle connector, then match these waypoints)", "",
             "| ID | Type | Waypoints (x, y) | Arrow |", "|---|---|---|---|"]
    for e in EDGES:
        rows.append(f"| {e.id} | {EDGE_STYLE[e.kind][3]} | {' > '.join(f'({x}, {y})' for x, y in e.points)} | {'end' if e.arrow else 'none'} |")
    rows += ["", "## Conventions", "",
             "- Colour carries flow type only: navy data and status, purple control, orange dash-dot power, grey dashed public Internet.",
             "- Media (fibre, copper Ethernet) are shapes or links; protocols (NTCIP over TCP/IP) are listed separately.",
             "- The MTO internal boundary is drawn but not modelled: no internal MTO network connection is implied.",
             "- Zone D deliverables come from sources and assumptions, not from incident analytics."]
    return "\n".join(rows) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    render(OUT / "system_architecture.png", OUT / "system_architecture.svg")
    (OUT / "system_architecture.drawio").write_text(drawio(), encoding="utf-8")
    (OUT / "visio_reference_layout.md").write_text(visio_reference(), encoding="utf-8")
    problems = check()
    print(f"Wrote {OUT}")
    for p in problems:
        print(f"  Layout warning: {p}")
    if "--strict" in sys.argv and problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
