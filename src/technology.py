"""Weighted technology decision matrices with a sensitivity test.

    python -m src.technology

Scores (1 = poor, 5 = best) and evidence come from engineering/research/technology_review_sources.md.
judgement=True marks a score that is engineering judgement rather than a sourced fact.
"""

from __future__ import annotations

import csv
from itertools import product

from src.config import PROJECT_ROOT

OUT = PROJECT_ROOT / "outputs" / "technology"

# criterion: (weight, why it matters)
DETECTION_CRITERIA = {
    "Accuracy": (0.20, "The basic job of a detector"),
    "Winter performance": (0.15, "Toronto freezing rain, cold and road salt"),
    "Installation disruption": (0.10, "Lane closures on a very high-volume freeway"),
    "Maintenance": (0.10, "Sets the share of time detectors actually work"),
    "Reliability and service life": (0.10, "Same reason as maintenance"),
    "Power": (0.05, "Rarely decides the choice"),
    "Scalability": (0.05, "Rarely decides the choice"),
    "Integration with COMPASS and NTCIP": (0.10, "MTO already operates COMPASS"),
    "Lifecycle cost": (0.15, "This is a feasibility study"),
}
# option: {criterion: (score, evidence, judgement)}
DETECTION = {
    "Inductive loops": {
        "Accuracy": (5, "Freeway counts within about 1.4% of manual baseline [T04]", False),
        "Winter performance": (4, "Weather-insensitive [T03], but frost, salt and sealant damage [T02]", False),
        "Installation disruption": (1, "Pavement saw-cut and lane closure [T03]", False),
        "Maintenance": (2, "6-month slot inspections and resealing [T02]", False),
        "Reliability and service life": (2, "5-year life in the cost database [T05]", False),
        "Power": (4, "No verified figure", True),
        "Scalability": (2, "One loop per lane [T03]", False),
        "Integration with COMPASS and NTCIP": (5, "Original COMPASS detector [T18]; NTCIP 1209 [T16]", False),
        "Lifecycle cost": (3, "Low capital (2.07K to 5.51K, 2020 $) but short life and closure costs [T05]", False),
    },
    "Microwave radar": {
        "Accuracy": (4, "Within 3% of baseline volume [T04]; per-lane occupancy within 20% [T24]", False),
        "Winter performance": (5, "Weather-insensitive [T03, T04]; rated -40 C [T24]", False),
        "Installation disruption": (4, "Non-intrusive, side-mounted [T03]", False),
        "Maintenance": (5, "1.6% repair returns [T02]; low O&M [T05]", False),
        "Reliability and service life": (4, "10-year life [T05, T24]", False),
        "Power": (5, "7.6 W at 10 to 28 VDC [T24]", False),
        "Scalability": (5, "Up to 22 lanes per unit [T24]", False),
        "Integration with COMPASS and NTCIP": (4, "NTCIP 1209 [T16]; roadside detectors already used in COMPASS [T19]", False),
        "Lifecycle cost": (4, "5.39K to 9.67K (2020 $), 10-year life [T05, T08]", False),
    },
    "Video detection": {
        "Accuracy": (3, "Within 4% to 10% of baseline on the freeway [T04]", False),
        "Winter performance": (2, "Snow, fog and lens icing [T03]; rated -34 C [T26]", False),
        "Installation disruption": (3, "Side mount may avoid closures; 9 to 15 m pole [T03]", False),
        "Maintenance": (3, "Lens cleaning every 6 to 12 months [T02]", False),
        "Reliability and service life": (4, "10-year life [T05]", False),
        "Power": (4, "Camera 5 to 10 W [T26]; processor not included", True),
        "Scalability": (4, "Many zones per camera [T03]", False),
        "Integration with COMPASS and NTCIP": (3, "NTCIP 1209 [T16]; high bandwidth [T03]", False),
        "Lifecycle cost": (3, "15.46K to 20.66K (2020 $), 10-year life [T05]", False),
    },
    "Edge video analytics": {
        "Accuracy": (3, "93% to 98% claims under limited conditions [T29, T30]", True),
        "Winter performance": (2, "Rain and night weaknesses; no snow testing [T29]", True),
        "Installation disruption": (3, "Similar to video detection", True),
        "Maintenance": (3, "Similar to video detection", True),
        "Reliability and service life": (2, "No long-term field data", True),
        "Power": (3, "120 VAC roadside unit [T29]", True),
        "Scalability": (4, "Many zones per camera", True),
        "Integration with COMPASS and NTCIP": (2, "No standard data model verified", True),
        "Lifecycle cost": (2, "No verified cost data", True),
    },
}
COMMS_CRITERIA = {
    "Bandwidth": (0.20, "CCTV video drives demand"),
    "Winter performance": (0.10, "Icing and cold"),
    "Installation disruption": (0.10, "Trenching beside a live freeway"),
    "Maintenance": (0.10, "Recurring effort"),
    "Reliability": (0.15, "Carries incident management traffic"),
    "Power": (0.05, "Small differences between media"),
    "Scalability": (0.10, "Corridor will add devices"),
    "Integration": (0.10, "Existing COMPASS network"),
    "Lifecycle cost": (0.10, "Feasibility study"),
}
COMMS = {
    "Fibre optic": {
        "Bandwidth": (5, "1 to 10 Gbps backbone [T11]", False),
        "Winter performance": (5, "Buried cable", True),
        "Installation disruption": (2, "Trenching, 50 $/ft or more in urban areas [T03]", False),
        "Maintenance": (4, "About 100 $ per mile per year [T11]", False),
        "Reliability": (4, "Least failure-prone element; cut risk [T10, T11]", False),
        "Power": (4, "Switch power only", True),
        "Scalability": (5, "Cost per device falls as devices are added [T11]", False),
        "Integration": (5, "COMPASS already runs on fibre [T18]", False),
        "Lifecycle cost": (3, "High capital, 20-year life, low O&M [T07, T11]", False),
    },
    "Cellular LTE": {
        "Bandwidth": (3, "About 20 Mbps; carriers discourage continuous CCTV [T11]", False),
        "Winter performance": (4, "Carrier network", True),
        "Installation disruption": (5, "Low upfront cost [T11]", False),
        "Maintenance": (4, "Carrier maintained", True),
        "Reliability": (3, "Carrier reliability concerns [T11]", False),
        "Power": (4, "Modem only", True),
        "Scalability": (3, "Fee per device [T11]", False),
        "Integration": (3, "Public internet with VPN tunnels [T11]", False),
        "Lifecycle cost": (3, "About 50 $ per line per month, recurring [T11]", False),
    },
    "Point-to-point radio": {
        "Bandwidth": (3, "Rates for current products not verified [T10]", True),
        "Winter performance": (3, "Icing and line of sight, not verified", True),
        "Installation disruption": (4, "Towers, no trenching", True),
        "Maintenance": (3, "Alignment and radio upkeep", True),
        "Reliability": (3, "Interference in unlicensed bands [T10]", True),
        "Power": (3, "Radios at both ends", True),
        "Scalability": (3, "Each link needs line of sight", True),
        "Integration": (3, "Standard Ethernet bridging", True),
        "Lifecycle cost": (3, "5.84K to 22.32K (2020 $), 10-year life [T07]", False),
    },
}


def weighted(option: dict, weights: dict[str, float]) -> float:
    """Weighted score out of 5."""
    return round(sum(weights[c] * option[c][0] for c in weights), 3)


def rank(options: dict, weights: dict[str, float]) -> list[tuple[str, float]]:
    return sorted(((name, weighted(o, weights)) for name, o in options.items()), key=lambda x: -x[1])


def shifted(weights: dict[str, float], criterion: str, change: float) -> dict[str, float]:
    """Move one weight by change and rescale the rest so the total stays 1."""
    new = max(0.0, weights[criterion] + change)
    rest = 1 - weights[criterion]
    return {c: (new if c == criterion else w * (1 - new) / rest) for c, w in weights.items()}


def sensitivity(options: dict, criteria: dict) -> list[dict]:
    """Each weight moved 10 points either way. Records the winner and margin each time."""
    base = {c: w for c, (w, _) in criteria.items()}
    rows = []
    for criterion, change in product(base, (0.10, -0.10)):
        ranking = rank(options, shifted(base, criterion, change))
        rows.append({"criterion": criterion, "change": f"{change:+.0%}", "winner": ranking[0][0],
                     "runner_up": ranking[1][0], "margin": round(ranking[0][1] - ranking[1][1], 3)})
    return rows


def sourced_only(options: dict, criteria: dict) -> list[tuple[str, float]]:
    """Ranking with judgement-based scores removed and the remaining weights rescaled."""
    result = []
    for name, option in options.items():
        used = {c: w for c, (w, _) in criteria.items() if not option[c][2]}
        total = sum(used.values())
        result.append((name, round(sum(w * option[c][0] for c, w in used.items()) / total, 3) if total else None, round(total, 2)))
    return sorted(result, key=lambda x: -(x[1] or 0))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for title, options, criteria in (("detection", DETECTION, DETECTION_CRITERIA), ("communications", COMMS, COMMS_CRITERIA)):
        base = {c: w for c, (w, _) in criteria.items()}
        assert abs(sum(base.values()) - 1) < 1e-9
        with open(OUT / f"{title}_matrix.csv", "w", newline="", encoding="utf-8-sig") as h:
            w = csv.writer(h)
            w.writerow(["Criterion", "Weight", "Why"] + [f"{o} score" for o in options] + [f"{o} evidence" for o in options])
            for c, (weight, why) in criteria.items():
                w.writerow([c, weight, why] + [options[o][c][0] for o in options] +
                           [options[o][c][1] + (" (judgement)" if options[o][c][2] else "") for o in options])
        rows = sensitivity(options, criteria)
        with open(OUT / f"{title}_sensitivity.csv", "w", newline="", encoding="utf-8-sig") as h:
            writer = csv.DictWriter(h, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"\n{title.upper()}: {rank(options, base)}")
        print(f"  Winner in {sum(r['winner'] == rank(options, base)[0][0] for r in rows)} of {len(rows)} sensitivity cases; "
              f"smallest margin {min(r['margin'] for r in rows)}")
        print(f"  Sourced scores only: {sourced_only(options, criteria)}")


if __name__ == "__main__":
    main()
