"""Schematic AutoCAD drawing (DXF) of a representative Highway 401 section with conceptual ITS devices.

    python -m src.drawing

Writes engineering/autocad/ITS-001_representative_section.dxf (and a PNG preview with --preview).
Model space is in metres. Layout "A3 Sheet" holds the title block and a 1:1000 plan viewport.
Everything here is schematic: lane count, lane width and device positions are illustrative, not survey data.
"""

from __future__ import annotations

import sys

import ezdxf
from ezdxf.enums import TextEntityAlignment

from src.config import PROJECT_ROOT

OUT = PROJECT_ROOT / "engineering" / "autocad"
NAME = "ITS-001_representative_section"
LENGTH = 360.0      # metres of corridor shown
LANE = 3.75         # assumed lane width, metres (assumption, not verified for this section)
LANES = 4           # illustrative lanes per carriageway
SHOULDER = 3.0      # assumed shoulder width
MEDIAN = 6.0        # assumed separation between carriageways (shown, not verified)

LAYERS = {  # name: (ACI colour, linetype, description)
    "C-ROAD-EDGE": (7, "Continuous", "Edge of pavement"),
    "C-ROAD-LANE": (8, "DASHED", "Lane lines"),
    "C-ROAD-BARR": (1, "Continuous", "Median barrier"),
    "C-ROAD-CNTR": (9, "CENTER", "Reference chainage line"),
    "E-ITS-EXST": (3, "Continuous", "Existing device, public 511 camera listing, position schematic"),
    "E-ITS-PROP": (6, "Continuous", "Proposed conceptual device"),
    "E-COMM-FIBR": (4, "DASHED", "Proposed fibre conduit"),
    "E-POWR-PROP": (30, "DASHDOT", "Proposed power feed"),
    "G-ANNO-TEXT": (7, "Continuous", "Labels and notes"),
    "G-ANNO-DIMS": (5, "Continuous", "Dimensions"),
    "G-TTLB": (7, "Continuous", "Title block"),
    "G-VPORT": (8, "Continuous", "Viewport frame (not plotted)"),
}


def roadway(msp) -> dict[str, float]:
    """Two carriageways either side of y = 0. Returns key y positions."""
    half = MEDIAN / 2
    width = LANES * LANE
    y = {"eb_inner": -half, "eb_outer": -half - width, "wb_inner": half, "wb_outer": half + width}
    for name in ("eb_outer", "eb_inner", "wb_inner", "wb_outer"):
        msp.add_line((0, y[name]), (LENGTH, y[name]), dxfattribs={"layer": "C-ROAD-EDGE"})
    for side, sign in (("eb", -1), ("wb", 1)):
        for i in range(1, LANES):
            yy = sign * (half + i * LANE)
            msp.add_line((0, yy), (LENGTH, yy), dxfattribs={"layer": "C-ROAD-LANE"})
        # shoulders
        yy = sign * (half + width + SHOULDER)
        msp.add_line((0, yy), (LENGTH, yy), dxfattribs={"layer": "C-ROAD-EDGE"})
    msp.add_line((0, -0.3), (LENGTH, -0.3), dxfattribs={"layer": "C-ROAD-BARR"})
    msp.add_line((0, 0.3), (LENGTH, 0.3), dxfattribs={"layer": "C-ROAD-BARR"})
    msp.add_line((-10, 0), (LENGTH + 10, 0), dxfattribs={"layer": "C-ROAD-CNTR"})
    for ch in range(0, int(LENGTH) + 1, 60):
        msp.add_line((ch, -1.2), (ch, 1.2), dxfattribs={"layer": "C-ROAD-CNTR"})
        label(msp, f"0+{ch:03d}", (ch, 1.6), 2.0, TextEntityAlignment.BOTTOM_CENTER)
    label(msp, "WESTBOUND", (8, half + width / 2), 2.5, TextEntityAlignment.MIDDLE_LEFT)
    label(msp, "EASTBOUND", (8, -half - width / 2), 2.5, TextEntityAlignment.MIDDLE_LEFT)
    return y


def label(msp, text, at, height, align=TextEntityAlignment.MIDDLE_LEFT, layer="G-ANNO-TEXT"):
    msp.add_text(text, height=height, dxfattribs={"layer": layer, "style": "ITS"}).set_placement(at, align=align)


def blocks(doc) -> None:
    """Symbols drawn at 1 unit = 1 m."""
    cam = doc.blocks.new("CCTV")
    cam.add_circle((0, 0), 1.5)
    cam.add_lwpolyline([(0, 0), (4, 1.5), (4, -1.5)], close=True)
    radar = doc.blocks.new("RADAR")
    radar.add_lwpolyline([(-1.5, -1.5), (1.5, -1.5), (1.5, 1.5), (-1.5, 1.5)], close=True)
    radar.add_line((-1.5, -1.5), (1.5, 1.5))
    radar.add_line((-1.5, 1.5), (1.5, -1.5))
    cab = doc.blocks.new("CABINET")
    cab.add_lwpolyline([(-2, -1.2), (2, -1.2), (2, 1.2), (-2, 1.2)], close=True)
    cab.add_text("C", height=1.6).set_placement((0, 0), align=TextEntityAlignment.MIDDLE_CENTER)
    vms = doc.blocks.new("VMS")
    vms.add_lwpolyline([(-0.6, 0), (0.6, 0), (0.6, 18), (-0.6, 18)], close=True)


def devices(msp, y) -> None:
    eb_edge = y["eb_outer"] - SHOULDER - 4
    wb_edge = y["wb_outer"] + SHOULDER + 4
    # existing camera: illustrative position only
    msp.add_blockref("CCTV", (180, wb_edge + 2), dxfattribs={"layer": "E-ITS-EXST", "rotation": 270})
    label(msp, "EXISTING CCTV (PER PUBLIC 511 LISTING,", (185, wb_edge + 7), 2.2, layer="E-ITS-EXST")
    label(msp, "POSITION SCHEMATIC)", (185, wb_edge + 4), 2.2, layer="E-ITS-EXST")
    # proposed radar stations with cabinets, side-fire from the eastbound side
    for ch in (40, 300):
        msp.add_blockref("RADAR", (ch, eb_edge), dxfattribs={"layer": "E-ITS-PROP"})
        msp.add_blockref("CABINET", (ch + 8, eb_edge - 6), dxfattribs={"layer": "E-ITS-PROP"})
        label(msp, f"PROPOSED RADAR DETECTOR STN {1 if ch == 40 else 2}", (ch + 12, eb_edge - 5), 2.2, layer="E-ITS-PROP")
        label(msp, "SIDE-FIRE, ALL LANES (CONCEPTUAL)", (ch + 12, eb_edge - 8), 2.0, layer="E-ITS-PROP")
        msp.add_line((ch + 8, eb_edge - 4.8), (ch + 8, eb_edge - 2.5), dxfattribs={"layer": "E-COMM-FIBR"})
    # proposed message sign spanning eastbound lanes
    msp.add_blockref("VMS", (140, y["eb_outer"] - SHOULDER), dxfattribs={"layer": "E-ITS-PROP"})
    label(msp, "PROPOSED VMS (CONCEPTUAL)", (143, y["eb_outer"] - SHOULDER - 4.5), 2.2, layer="E-ITS-PROP")
    # fibre conduit and power feed along the eastbound side
    fy = eb_edge - 2.5
    msp.add_line((0, fy), (LENGTH, fy), dxfattribs={"layer": "E-COMM-FIBR"})
    label(msp, "PROPOSED FIBRE CONDUIT (CONNECTION TO EXISTING NETWORK NOT VERIFIED)", (125, fy - 3), 2.0, layer="E-COMM-FIBR")
    py = eb_edge - 18
    msp.add_line((0, py), (LENGTH, py), dxfattribs={"layer": "E-POWR-PROP"})
    for ch in (48, 308):
        msp.add_line((ch, py), (ch, eb_edge - 7.2), dxfattribs={"layer": "E-POWR-PROP"})
    label(msp, "PROPOSED POWER FEED (SOURCE AND SUPPLY POINT NOT VERIFIED)", (60, py - 3), 2.0, layer="E-POWR-PROP")
    # dimensions
    style = {"layer": "G-ANNO-DIMS"}
    msp.add_linear_dim(base=(-8, 0), p1=(0, y["eb_outer"]), p2=(0, y["eb_inner"]), angle=90, dimstyle="ITS", dxfattribs=style).render()
    msp.add_linear_dim(base=(40, eb_edge - 29), p1=(40, eb_edge), p2=(300, eb_edge), dimstyle="ITS", dxfattribs=style).render()


def sheet(doc) -> None:
    """A3 landscape, millimetres, 1:2000 plan viewport and title block."""
    layout = doc.layouts.new("A3 Sheet")
    layout.page_setup(size=(420, 297), margins=(0, 0, 0, 0), units="mm")
    psp = layout
    t = {"layer": "G-TTLB"}
    psp.add_lwpolyline([(10, 10), (410, 10), (410, 287), (10, 287)], close=True, dxfattribs=t)
    vp = psp.add_viewport(center=(205, 190), size=(380, 170), view_center_point=(LENGTH / 2, -10), view_height=170)
    vp.dxf.layer = "G-VPORT"
    # title block, bottom right
    x0, y0 = 250, 10
    psp.add_lwpolyline([(x0, y0), (410, y0), (410, 80), (x0, 80)], close=True, dxfattribs=t)
    rows = [(70, "INTELLIGENT HIGHWAY INFRASTRUCTURE MANAGEMENT SYSTEM", 3.0),
            (64, "STUDENT PORTFOLIO PROJECT. NOT AN MTO DRAWING.", 2.2),
            (56, "HWY 401, REPRESENTATIVE SECTION (SCHEMATIC)", 2.6),
            (51, "CONCEPTUAL ITS DEVICE LAYOUT, PLAN", 2.6),
            (42, "DRAWING: ITS-001   REV: A   SHEET 1 OF 1", 2.2),
            (37, "SCALE 1:1000 (A3)   UNITS: METRES", 2.2),
            (32, "DRAWN: A. (STUDENT)   DATE: 2026-12-22", 2.2),
            (25, "NOT FOR CONSTRUCTION", 4.0)]
    for yy, text, h in rows:
        psp.add_text(text, height=h, dxfattribs={"layer": "G-TTLB", "style": "ITS"}).set_placement((x0 + 3, y0 + yy - 10))
    psp.add_line((x0, 45), (410, 45), dxfattribs=t)
    psp.add_line((x0, 22), (410, 22), dxfattribs=t)
    psp.add_text("SOURCES: CORRIDOR LIMITS FROM MTO DATA; CAMERA FROM ONTARIO 511 (OPEN GOVERNMENT LICENCE - ONTARIO).",
                 height=1.6, dxfattribs={"layer": "G-TTLB"}).set_placement((x0 + 3, 14))
    # notes and legend, bottom left
    notes = ["NOTES",
             "1. SCHEMATIC ONLY. LANE COUNT, LANE WIDTH (3.75 m), SHOULDER (3.0 m) AND MEDIAN (6.0 m) ARE ASSUMED.",
             "2. NOT TO BE SCALED FOR CONSTRUCTION. NO SURVEY, UTILITY LOCATES OR SITE VISIT WERE CARRIED OUT.",
             "3. PROPOSED DEVICES ARE A CONCEPTUAL STUDY AND ARE NOT EXISTING OR APPROVED MTO ASSETS.",
             "4. EXISTING CCTV POSITION IS ILLUSTRATIVE; SEE CAMERA REGISTER FOR LISTED COORDINATES.",
             "5. CHAINAGE IS LOCAL TO THIS SHEET, NOT MTO LINEAR REFERENCING.",
             "6. DETECTOR SPACING (260 m) IS ILLUSTRATIVE, NOT A DESIGN VALUE.",
             "LEGEND   GREEN = EXISTING (511 LISTING)   MAGENTA = PROPOSED (CONCEPTUAL)",
             "         CYAN DASHED = PROPOSED FIBRE   ORANGE DASH-DOT = PROPOSED POWER"]
    for i, text in enumerate(notes):
        psp.add_text(text, height=2.4 if i == 0 else 1.9, dxfattribs={"layer": "G-ANNO-TEXT", "style": "ITS"}).set_placement((15, 74 - i * 6))


def build() -> ezdxf.document.Drawing:
    doc = ezdxf.new("R2018", setup=True)
    doc.units = ezdxf.units.M
    doc.header["$MEASUREMENT"] = 1
    doc.styles.add("ITS", font="arial.ttf")
    for name, (colour, ltype, desc) in LAYERS.items():
        layer = doc.layers.add(name, color=colour, linetype=ltype)
        layer.description = desc
    doc.layers.get("G-VPORT").dxf.plot = 0
    doc.header["$LTSCALE"] = 2.0
    dim = doc.dimstyles.add("ITS")
    for key, value in {"dimtxt": 2.2, "dimasz": 1.5, "dimexo": 0.8, "dimexe": 1.0, "dimgap": 0.6, "dimscale": 1.0,
                       "dimlfac": 1.0, "dimdec": 2, "dimpost": "<> m", "dimtad": 1, "dimtxsty": "ITS",
                       "dimtih": 0, "dimtoh": 0}.items():
        dim.set_dxf_attrib(key, value)
    blocks(doc)
    msp = doc.modelspace()
    y = roadway(msp)
    devices(msp, y)
    sheet(doc)
    return doc


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    doc = build()
    path = OUT / f"{NAME}.dxf"
    doc.saveas(path)
    print(f"Wrote {path}")
    if "--preview" in sys.argv:
        import matplotlib
        matplotlib.use("Agg")
        from ezdxf.addons.drawing import matplotlib as dm
        dm.qsave(ezdxf.readfile(path).layout("A3 Sheet"), str(OUT / f"{NAME}_preview.png"), dpi=200, bg="#FFFFFF")


if __name__ == "__main__":
    main()
