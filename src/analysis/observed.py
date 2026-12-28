"""Analysis of the Ontario 511 events actually observed by the collector.

Rules that keep the numbers honest:
- A unique event is one 511 ID. Repeated and unchanged polls never add events.
- An event already listed in the first good poll started before collection (left-censored):
  its observed time is a lower bound.
- An event still listed in the last good poll has not ended (right-censored).
- Observed duration is how long 511 listed the event. It is not the clearance time on the road.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import median

from src.analytics.incidents import poisson_interval, rate_per_million_vkt
from src.synthetic import TORONTO

INTERVAL_MIN = 5
INCIDENT, ROADWORK, CLOSURES = "accidentsAndIncidents", "roadwork", "closures"
MIN_INCIDENTS_FOR_RATES = 20


def t(text: str) -> datetime:
    return datetime.fromisoformat(text)


def coverage(db: sqlite3.Connection, endpoint: str = "events", interval_min: int = INTERVAL_MIN) -> dict:
    """How complete the polling record is."""
    rows = db.execute("SELECT poll_time_utc, status FROM ingestion_logs WHERE endpoint=? ORDER BY poll_time_utc",
                      (endpoint,)).fetchall()
    good = [t(r[0]) for r in rows if r[1] in ("saved", "unchanged")]
    status = Counter(r[1] for r in rows)
    if not good:
        return {"endpoint": endpoint, "polls": len(rows), "good_polls": 0, "status": dict(status)}
    span_min = (good[-1] - good[0]).total_seconds() / 60
    expected = int(span_min // interval_min) + 1
    gaps = [(a, b) for a, b in zip(good, good[1:]) if (b - a) > timedelta(minutes=1.5 * interval_min)]
    return {
        "endpoint": endpoint, "first_good_utc": good[0].isoformat(), "last_good_utc": good[-1].isoformat(),
        "hours_observed": round(span_min / 60, 2), "expected_polls": expected, "good_polls": len(good),
        "coverage_pct": round(100 * min(len(good), expected) / expected, 1),
        "status": dict(status), "gaps": len(gaps),
        "gap_hours": round(sum((b - a).total_seconds() for a, b in gaps) / 3600, 2),
        "gap_list": [[a.isoformat(), b.isoformat(), round((b - a).total_seconds() / 60)] for a, b in gaps],
    }


def schedule_status(start: str | None, end: str | None, first: datetime, last: datetime) -> str:
    """Compare the record's own dates with the observation window. Listed in the feed is not the same as in effect."""
    if start and t(start) > last:
        return "Scheduled after window"
    if end and t(end) < first:
        return "Past planned end, still listed"
    if start and t(start).year < 2010:
        return "Start date implausible"
    return "Within stated dates"


def event_table(db: sqlite3.Connection) -> list[dict]:
    """One row per unique corridor event, with censoring flags and both duration measures."""
    cov = coverage(db)
    if not cov.get("good_polls"):
        return []
    first, last = t(cov["first_good_utc"]), t(cov["last_good_utc"])
    rows = []
    for e in db.execute("""SELECT e.*, c.section_name, c.section_order FROM traffic_events e
                           JOIN corridor_sections c USING (section_id) ORDER BY e.first_seen_utc"""):
        seen, last_seen = t(e["first_seen_utc"]), t(e["last_seen_utc"])
        ended = e["event_status"] == "ended"
        end_mid = last_seen + (t(e["first_missing_utc"]) - last_seen) / 2 if ended else None
        left = seen <= first + timedelta(minutes=INTERVAL_MIN / 2)
        start = t(e["start_utc"]) if e["start_utc"] else None
        # Hour of the 511-reported start (first seen if no start is published). Incidents that began before
        # collection are excluded from hourly counts in summarize(): their start lies outside observed time.
        local = (start or seen).astimezone(TORONTO)
        rows.append({
            "event_id": e["external_event_id"], "feed": e["source_feed"], "section_id": e["section_id"],
            "section": e["section_name"], "section_order": e["section_order"], "direction": e["direction"] or "Unknown",
            "event_type": e["event_type"] or "Unknown", "event_subtype": e["event_subtype"] or "Not stated",
            "severity": e["severity"] or "Unknown", "full_closure": bool(e["is_full_closure"]),
            "lanes_affected": e["lanes_affected"],
            "location_method": (e["extent_method"] if "extent_method" in e.keys() and e["extent_method"] else e["location_method"]),
            "description": e["description"], "start_utc": e["start_utc"], "planned_end_utc": e["planned_end_utc"],
            "first_seen_utc": e["first_seen_utc"],
            "first_missing_utc": e["first_missing_utc"], "last_seen_utc": e["last_seen_utc"], "status": e["event_status"],
            "started_before_collection": left, "still_active_at_end": not ended,
            "observed_min": round(((end_mid or last_seen) - seen).total_seconds() / 60, 1),
            "reported_min": round((end_mid - start).total_seconds() / 60, 1) if ended and start and start <= end_mid else None,
            "local_hour": local.hour, "local_day": local.strftime("%a %b %d"),
            "corridor_extent_km": e["corridor_extent_km"] if "corridor_extent_km" in e.keys() else None,
            "sections_spanned": (e["sections_spanned"] if "sections_spanned" in e.keys() else None) or e["section_id"],
            "point_section_id": e["point_section_id"] if "point_section_id" in e.keys() else None,
            "schedule_status": schedule_status(e["start_utc"], e["planned_end_utc"], first, last),
            "data_classification": e["data_classification"],
        })
    gaps = [(t(a),t(b)) for a,b,_ in cov.get("gap_list",[])]
    for e in rows:
        e["gap_affected"] = any(t(e["first_seen_utc"])<=b and
            t(e["first_missing_utc"] or e["last_seen_utc"])>=a and
            (t(e["first_seen_utc"])==b or t(e["first_missing_utc"] or e["last_seen_utc"])>a)
            for a,b in gaps)
    return rows


def summarize(db: sqlite3.Connection) -> dict:
    """Everything the report and workbook need, in one dictionary."""
    cov, events = coverage(db), event_table(db)
    incidents = [e for e in events if e["event_type"] == INCIDENT]
    gaps = cov.get("gap_list", [])
    complete = [e for e in incidents if not e["started_before_collection"] and not e["still_active_at_end"] and not e["gap_affected"]]
    durations = sorted(e["observed_min"] for e in complete)
    sections = db.execute("SELECT * FROM corridor_sections ORDER BY section_order").fetchall()
    days = cov.get("hours_observed", 0) / 24
    by_section = []
    for s in sections:
        # An event counts once in every section its extent crosses (a 15 km closure affects all nine).
        mine = [e for e in events if s["section_id"] in (e.get("sections_spanned") or e["section_id"]).split(",")]
        n = sum(e["event_type"] == INCIDENT for e in mine)
        row = {"section_id": s["section_id"], "section": s["section_name"], "length_km": s["length_km"],
               "winter_adt": s["winter_adt_both"], "incidents": n,
               "incidents_eb": sum(e["event_type"] == INCIDENT and e["direction"] == "Eastbound" for e in mine),
               "incidents_wb": sum(e["event_type"] == INCIDENT and e["direction"] == "Westbound" for e in mine),
               "roadwork": sum(e["event_type"] == ROADWORK for e in mine),
               "closure_events": sum(e["event_type"] == CLOSURES or e["full_closure"] for e in mine),
               "incidents_per_km": round(n / s["length_km"], 2)}
        if not gaps and len(incidents) >= MIN_INCIDENTS_FOR_RATES and days > 0:
            low, high = poisson_interval(n)
            vkt = lambda c: round(rate_per_million_vkt(c, s["winter_adt_both"], s["length_km"], days), 3)
            row.update(rate_per_mvkt=vkt(n), rate_low=vkt(low), rate_high=vkt(high))
        by_section.append(row)
    return {
        "coverage": cov,
        "unique_events": len(events), "by_type": dict(Counter(e["event_type"] for e in events)),
        "unique_incidents": len(incidents),
        "incidents_by_direction": dict(Counter(e["direction"] for e in incidents)),
        "incidents_by_subtype": dict(Counter(e["event_subtype"] for e in incidents)),
        "incidents_by_hour": {h: sum(e["local_hour"] == h and not e["started_before_collection"] for e in incidents) for h in range(24)},
        "incidents_in_hour_chart": sum(not e["started_before_collection"] for e in incidents),
        "incidents_began_before_collection": sum(e["started_before_collection"] for e in incidents),
        "incidents_by_day": dict(Counter(e["local_day"] for e in incidents)),
        "incident_status": {"ended_within_window": len(complete),
                            "started_before_collection": sum(e["started_before_collection"] for e in incidents),
                            "still_active": sum(e["still_active_at_end"] for e in incidents)},
        "observed_duration_min": {"n": len(durations), "median": median(durations) if durations else None,
                                  "p90": durations[int(0.9 * (len(durations) - 1))] if durations else None,
                                  "max": durations[-1] if durations else None},
        "located_by": dict(Counter(e["location_method"] for e in events)),
        "overlaps": overlaps(events), "peak": peak_activity(db, events),
        "rates_shown": not gaps and len(incidents) >= MIN_INCIDENTS_FOR_RATES,
        "by_section": by_section,
    }


def overlaps(events: list[dict]) -> list[dict]:
    """Incidents that happened in a section while roadwork was listed there."""
    out = []
    for i in (e for e in events if e["event_type"] == INCIDENT):
        a0, a1 = t(i["first_seen_utc"]), t(i["last_seen_utc"])
        for w in (e for e in events if e["event_type"] in (ROADWORK, CLOSURES) and e["section_id"] == i["section_id"]):
            if t(w["first_seen_utc"]) <= a1 and a0 <= t(w["last_seen_utc"]):
                out.append({"incident": i["event_id"], "work": w["event_id"], "section_id": i["section_id"]})
    return out


def peak_activity(db: sqlite3.Connection, events: list[dict]) -> dict:
    """Active corridor events at each good poll, averaged by Toronto hour."""
    polls = [t(r[0]) for r in db.execute("SELECT poll_time_utc FROM ingestion_logs WHERE endpoint='events' "
                                         "AND status IN ('saved','unchanged') ORDER BY poll_time_utc")]
    # An event still listed at its own feed's last poll counts as listed to the end of the window. Without this,
    # construction projects (polled hourly) look as if they vanish after the last hourly poll while 5-minute
    # event polls continue: an artefact of the polling interval, not a change on the road.
    end = polls[-1] if polls else None
    spans = [(e["event_type"], t(e["first_seen_utc"]),
              t(e["last_seen_utc"]) if e["status"] == "ended" or end is None else max(t(e["last_seen_utc"]), end))
             for e in events]
    by_hour: dict[int, list[int]] = defaultdict(list)
    series = []
    for p in polls:
        incidents = sum(1 for kind, a, b in spans if kind == INCIDENT and a <= p <= b)
        work = sum(1 for kind, a, b in spans if kind in (ROADWORK, CLOSURES) and a <= p <= b)
        series.append((p.isoformat(), incidents, work))
        by_hour[p.astimezone(TORONTO).hour].append(incidents)
    busiest = max(series, key=lambda r: r[1]) if series else None
    return {"max_concurrent_incidents": busiest[1] if busiest else 0,
            "at_utc": busiest[0] if busiest else None,
            "mean_active_incidents_by_hour": {h: round(sum(v) / len(v), 3) for h, v in sorted(by_hour.items())},
            "series": series}


def to_json(summary: dict) -> str:
    return json.dumps(summary, indent=2, default=str)
