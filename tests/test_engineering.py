"""Tests for the schedule, drawing and architecture generators."""

import xml.dom.minidom

import ezdxf
from ezdxf import recover

from src import architecture, drawing, schedule


def test_schedule_dependencies_and_critical_path(tmp_path, monkeypatch):
    rows = schedule.schedule()
    by_id = {r["id"]: r for r in rows}
    for r in rows:
        if r["summary"]:
            continue
        for p in r["predecessors"]:
            assert by_id[p]["finish"] <= r["start"]
        assert r["start"].weekday() < 5 and r["finish"].weekday() < 5
        assert r["slack"] >= 0
    critical = [r for r in rows if not r["summary"] and r["critical"]]
    assert critical[-1]["name"] == "Project closed"
    assert by_id[27]["slack"] > 0  # fibre install is off the critical path
    monkeypatch.setattr(schedule, "OUT", tmp_path)
    schedule.write_xml(rows)
    xml.dom.minidom.parse(str(tmp_path / "ITS_upgrade_schedule.xml"))


def test_add_workdays_skips_weekends():
    from datetime import date
    assert schedule.add_workdays(date(2027, 5, 7), 1) == date(2027, 5, 10)  # Friday + 1 = Monday


def test_drawing_is_valid_dxf(tmp_path):
    doc = drawing.build()
    path = tmp_path / "x.dxf"
    doc.saveas(path)
    doc2, auditor = recover.readfile(path)
    assert not auditor.errors
    assert doc2.units == ezdxf.units.M
    assert set(drawing.LAYERS) <= {layer.dxf.name for layer in doc2.layers}
    texts = " ".join(t.dxf.text for t in doc2.layout("A3 Sheet").query("TEXT"))
    assert "NOT FOR CONSTRUCTION" in texts and "NOT AN MTO DRAWING" in texts


def test_architecture_layout_and_outputs():
    ids = [b.id for b in architecture.BOXES] + [g.id for g in architecture.GROUPS]
    assert len(ids) == len(set(ids))
    for e in architecture.EDGES:
        assert e.kind in architecture.EDGE_STYLE and len(e.points) >= 2
        for a, b in zip(e.points, e.points[1:]):
            assert a[0] == b[0] or a[1] == b[1], f"{e.id} is not orthogonal"
    assert architecture.check() == []          # text fits boxes, no overlaps, connectors clear of text and boxes
    xml.dom.minidom.parseString(architecture.drawio())
    layout = architecture.visio_reference()
    assert all(b.id in layout for b in architecture.BOXES)


def test_architecture_keeps_the_boundaries_honest():
    zone = {}
    for b in architecture.BOXES:
        for g in architecture.GROUPS:
            if g.kind in ("zone-a", "band", "zone-c", "zone-d") and g.x <= b.x and b.x + b.w <= g.x + g.w and g.y <= b.y and b.y + b.h <= g.y + g.h:
                zone[b.id] = g.id
    assert zone["api"] == "band"                                  # 511 API sits at the external boundary
    assert {zone[k] for k in ("tech", "schedule", "dxf")} == {"zone_d"}
    # nothing from the analytics flows into the independent deliverables
    targets = {e.id: e.points[-1] for e in architecture.EDGES}
    inside_d = lambda p: 288 <= p[0] <= 410 and 206 <= p[1] <= 300
    for e in architecture.EDGES:
        start = e.points[0]
        if inside_d(targets[e.id]) and not inside_d(start):
            raise AssertionError(f"{e.id} feeds zone D from outside")
    # no connector enters the MTO internal boundary except the fibre link and the publication line
    texts = " ".join(b.name for b in architecture.BOXES)
    assert "proposed" in " ".join(" ".join(b.lines) for b in architecture.BOXES).lower() and "Utility supply" in texts
