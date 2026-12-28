"""Conceptual implementation schedule for the proposed ITS upgrade, with critical path.

    python -m src.schedule

Writes engineering/project_schedule/:
    ITS_upgrade_schedule.xml   Microsoft Project XML (File > Open, choose XML format)
    ITS_upgrade_schedule.csv   the same tasks as a table
    gantt.png                  Gantt chart, critical path in red

This is a hypothetical deployment schedule. It is not the student project timeline.
Durations are working days (5 per week) and are planning assumptions.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from xml.sax.saxutils import escape

from src.config import PROJECT_ROOT

OUT = PROJECT_ROOT / "engineering" / "project_schedule"
START = date(2027, 5, 3)  # a Monday, chosen to align with the co-op term start

# (id, WBS, name, working days, predecessors, responsible). Duration 0 = milestone.
TASKS = [
    (1, "1", "Project initiation", None, [], ""),
    (2, "1.1", "Confirm objectives and scope", 5, [], "Project engineer"),
    (3, "1.2", "Identify stakeholders and approvals", 5, [2], "Project engineer"),
    (4, "1.3", "Review existing ITS records and COMPASS interfaces", 10, [2], "Project engineer"),
    (5, "1.4", "Scope approved", 0, [3, 4], "Project manager"),
    (6, "2", "Engineering investigation", None, [], ""),
    (7, "2.1", "Site verification of corridor locations", 10, [5], "Field engineer"),
    (8, "2.2", "Traffic and incident data review", 10, [5], "ITS analyst"),
    (9, "2.3", "Technology evaluation", 10, [8], "ITS analyst"),
    (10, "2.4", "Power and communications availability review", 10, [7], "Electrical engineer"),
    (11, "3", "Preliminary design", None, [], ""),
    (12, "3.1", "Equipment layout", 15, [9, 10], "Design consultant"),
    (13, "3.2", "System architecture", 10, [9], "Design consultant"),
    (14, "3.3", "Electrical load assessment", 5, [12], "Electrical engineer"),
    (15, "3.4", "Cost estimate", 5, [12, 14], "Design consultant"),
    (16, "3.5", "Design review", 10, [13, 15], "Project engineer"),
    (17, "3.6", "Preliminary design accepted", 0, [16], "Project manager"),
    (18, "4", "Procurement", None, [], ""),
    (19, "4.1", "Prepare technical requirements and contract package", 15, [17], "Project engineer"),
    (20, "4.2", "Tender period", 20, [19], "Contracts office"),
    (21, "4.3", "Evaluate bids and award", 15, [20], "Contracts office"),
    (22, "4.4", "Contract awarded", 0, [21], "Project manager"),
    (23, "4.5", "Equipment manufacture and delivery", 40, [22], "Contractor"),
    (24, "5", "Construction and installation", None, [], ""),
    (25, "5.1", "Traffic management plan and lane closure approvals", 15, [22], "Contractor"),
    (26, "5.2", "Electrical supply and cabinet foundations", 15, [25], "Contractor"),
    (27, "5.3", "Conduit and fibre installation", 20, [25], "Contractor"),
    (28, "5.4", "Roadside equipment installation", 15, [23, 26], "Contractor"),
    (29, "6", "Testing and commissioning", None, [], ""),
    (30, "6.1", "Equipment inspection and electrical testing", 5, [28], "Contractor"),
    (31, "6.2", "Fibre testing and communications integration", 10, [27, 28], "Contractor"),
    (32, "6.3", "Functional testing with the traffic operations centre", 10, [30, 31], "Project engineer"),
    (33, "6.4", "Deficiency correction", 10, [32], "Contractor"),
    (34, "6.5", "Final acceptance", 0, [33], "Project manager"),
    (35, "7", "Project closeout", None, [], ""),
    (36, "7.1", "As-built documentation review", 10, [34], "Project engineer"),
    (37, "7.2", "Asset inventory update", 5, [36], "Asset management"),
    (38, "7.3", "Maintenance plan handover", 5, [36], "Asset management"),
    (39, "7.4", "Project closed", 0, [37, 38], "Project manager"),
]


def add_workdays(day: date, n: int) -> date:
    """Move forward n working days."""
    while n > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


def next_workday(day: date) -> date:
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def schedule() -> list[dict]:
    """Forward and backward pass in working days. Summary tasks span their children."""
    work = {t[0]: t for t in TASKS if t[3] is not None}
    es, ef = {}, {}
    for tid, (_, _, _, dur, preds, _) in work.items():  # tasks are listed in dependency order
        es[tid] = max((ef[p] for p in preds), default=0)
        ef[tid] = es[tid] + dur
    finish = max(ef.values())
    ls, lf = {}, {}
    succ = {tid: [s for s, t in work.items() if tid in t[4]] for tid in work}
    for tid in reversed(list(work)):
        lf[tid] = min((ls[s] for s in succ[tid]), default=finish)
        ls[tid] = lf[tid] - work[tid][3]
    rows, start = [], next_workday(START)
    for tid, wbs, name, dur, preds, who in TASKS:
        if dur is None:
            rows.append({"id": tid, "wbs": wbs, "name": name, "summary": True})
            continue
        s = add_workdays(start, es[tid])
        f = add_workdays(s, max(dur - 1, 0)) if dur else s
        rows.append({"id": tid, "wbs": wbs, "name": name, "summary": False, "days": dur, "predecessors": preds,
                     "start": s, "finish": f, "slack": ls[tid] - es[tid], "critical": ls[tid] == es[tid],
                     "milestone": dur == 0, "responsible": who})
    for r in rows:
        if r["summary"]:
            kids = [k for k in rows if not k["summary"] and k["wbs"].split(".")[0] == r["wbs"]]
            r.update(start=min(k["start"] for k in kids), finish=max(k["finish"] for k in kids),
                     critical=any(k["critical"] for k in kids))
    return rows


def write_xml(rows: list[dict]) -> None:
    """Microsoft Project XML (MSPDI). Finish-to-start links, 8-hour working days."""
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
             '<Project xmlns="http://schemas.microsoft.com/project">',
             "<Name>Conceptual ITS upgrade, Highway 401 (student study)</Name>",
             f"<StartDate>{rows[0]['start']}T08:00:00</StartDate><ScheduleFromStart>1</ScheduleFromStart>",
             "<MinutesPerDay>480</MinutesPerDay><MinutesPerWeek>2400</MinutesPerWeek><DaysPerMonth>20</DaysPerMonth><Tasks>"]
    for r in rows:
        level = r["wbs"].count(".") + 1
        if r["summary"]:
            body = "<Summary>1</Summary><Duration>PT0H0M0S</Duration>"
        else:
            links = "".join(f"<PredecessorLink><PredecessorUID>{p}</PredecessorUID><Type>1</Type></PredecessorLink>"
                            for p in r["predecessors"])
            body = (f"<Duration>PT{r['days'] * 8}H0M0S</Duration><DurationFormat>7</DurationFormat>"
                    f"<Milestone>{int(r['milestone'])}</Milestone><Summary>0</Summary>{links}"
                    f"<Notes>Responsible: {escape(r['responsible'])}</Notes>")
        parts.append(f"<Task><UID>{r['id']}</UID><ID>{r['id']}</ID><Name>{escape(r['name'])}</Name>"
                     f"<WBS>{r['wbs']}</WBS><OutlineLevel>{level}</OutlineLevel>"
                     f"<Start>{r['start']}T08:00:00</Start><Finish>{r['finish']}T17:00:00</Finish>{body}</Task>")
    parts.append("</Tasks></Project>")
    (OUT / "ITS_upgrade_schedule.xml").write_text("\n".join(parts), encoding="utf-8")


def write_csv(rows: list[dict]) -> None:
    with open(OUT / "ITS_upgrade_schedule.csv", "w", newline="", encoding="utf-8-sig") as h:
        w = csv.writer(h)
        w.writerow(["ID", "WBS", "Task", "Working days", "Start", "Finish", "Predecessors", "Slack (days)",
                    "Critical", "Milestone", "Responsible"])
        for r in rows:
            if r["summary"]:
                w.writerow([r["id"], r["wbs"], r["name"], "", r["start"], r["finish"], "", "", "", "", ""])
            else:
                w.writerow([r["id"], r["wbs"], r["name"], r["days"], r["start"], r["finish"],
                            ",".join(map(str, r["predecessors"])), r["slack"], "Yes" if r["critical"] else "",
                            "Yes" if r["milestone"] else "", r["responsible"]])


def gantt(rows: list[dict]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as md
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(10, 9))
    for i, r in enumerate(rows):
        y = len(rows) - i
        if r["summary"]:
            ax.barh(y, (r["finish"] - r["start"]).days + 1, left=r["start"], height=0.35, color="#404040")
        elif r["milestone"]:
            ax.scatter(r["start"], y, marker="D", s=40, color="#A61C1C" if r["critical"] else "#1F3864", zorder=3)
        else:
            ax.barh(y, (r["finish"] - r["start"]).days + 1, left=r["start"], height=0.6,
                    color="#A61C1C" if r["critical"] else "#8FAADC")
    ax.set_yticks([len(rows) - i for i in range(len(rows))],
                  [("" if r["summary"] else "   ") + f"{r['wbs']} {r['name']}" for r in rows], fontsize=7)
    for label, r in zip(ax.get_yticklabels(), rows):
        if r["summary"]:
            label.set_fontweight("bold")
    ax.xaxis.set_major_locator(md.MonthLocator())
    ax.xaxis.set_major_formatter(md.DateFormatter("%b %Y"))
    ax.tick_params(axis="x", labelsize=7, rotation=45)
    ax.grid(axis="x", color="#E0E0E0")
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.set_title("Conceptual ITS upgrade schedule (red = critical path, diamond = milestone)", loc="left", fontsize=10, fontweight="bold")
    fig.text(0.01, 0.005, "Hypothetical deployment schedule for a student feasibility study. Durations are planning assumptions in working days.", fontsize=7, color="#595959")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(OUT / "gantt.png", dpi=150)
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = schedule()
    write_xml(rows)
    write_csv(rows)
    gantt(rows)
    work = [r for r in rows if not r["summary"]]
    path = [f"{r['wbs']}" for r in work if r["critical"]]
    print(f"{len(work)} tasks, {rows[0]['start']} to {max(r['finish'] for r in work)}; critical path: {' > '.join(path)}")


if __name__ == "__main__":
    main()
