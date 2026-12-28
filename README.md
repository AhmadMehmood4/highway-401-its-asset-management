# Highway 401 | ITS asset management and corridor analysis

**Ahmad Mehmood · Electrical Engineering · Toronto Metropolitan University**

[Two-page project brief](docs/Highway401_Brief_Dec26.pdf) · [Technical report](docs/Highway401_Report_Dec26.pdf) · [Excel dashboard and asset register](engineering/excel/ITS_Highway401_Asset_Management.xlsx)

Which camera should be inspected first? On the 15.951 km stretch of Highway 401 between Highway 400 and Highway 404 / Don Valley Parkway, the answer depends on what the inspection needs to resolve.

| Location | Finding | Proposed action |
|---|---|---|
| Allen Road North | CAM-511-335 scored **73.75/100**, the highest combined criticality. | Review image quality and maintenance history first. |
| Bathurst Street | Removing CAM-511-337 left **2.323 km** between adjacent cameras, the largest simulated gap. | Check sight lines and obstructions in both directions. |
| Keele Street | Excluding one maintenance-related listing moved CAM-511-332 from **61.25 to 57.50**, below the 60-point threshold. | Verify the listing before increasing inspection frequency. |

![Camera locations and spacing along the study corridor](outputs/figures/camera_coverage.png)

## From public records to inspection priorities

I built a Python collector for five Ontario 511 feeds, archived timestamped responses and logged unchanged polls. The analysis replays a snapshot separately from the live SQLite database. It uses an event’s full geometry when available to identify the highway sections it crosses. Each event ID counts once across the corridor.

I modelled the loss of each of 17 cameras across nine sections. The scoring model weights traffic exposure and outage spacing at 30% each, interchange role at 25% and incident listings at 15%. The baseline plan schedules **38 inspections over 24 months**. The Keele sensitivity case reduces that estimate to 36.

## December 2026 snapshot

From December 22 at 8:16 pm to December 26 at 11:59 am Toronto time, the collector logged 950 successful event polls against 1,053 expected (90.2%). One timestamp occurred twice. The 949 distinct observation times cover three runs separated by two gaps totalling 8.88 hours.

![Roadwork and incident listings by poll, with gaps during interruptions](outputs/figures/active_events_timeline.png)

- **40 unique IDs** included 28 incident listings and 12 roadwork records.
- **22.5 minutes** was the median listing duration for 27 completed incidents. One remained listed at the cutoff.
- **50 hours 50 minutes** was the longest continuous run. Its 14 completed incidents had a median listing duration of 25 minutes.

Listing duration measures visibility in the feed. Actual clearance times are unknown. Holiday travel and missed polls limit comparisons, so the study withholds exposure-adjusted rates.

## Engineering deliverables

| Deliverable | Decision supported |
|---|---|
| [Technology evaluation](engineering/research/technology_evaluation.md) | Microwave radar and fibre ranked first in all 18 weight variations for each comparison. |
| [AutoCAD layout and cabinet drawings](engineering/autocad/PDF/ITS-001_Highway401_Infrastructure_Layout.pdf) | Identify proposed equipment, utility routes and power interfaces for field verification. |
| [Visio architecture and response workflow](engineering/visio/Highway401_ITS_RevB_A3.pdf) | Separate the public-data pipeline from the conceptual field network and operator decisions. |
| [Deployment schedule](engineering/project_schedule/ITS_Deployment_A3.pdf) | Review dependencies and milestones across 220 planned working days. |

## Explore or run locally

Open the Excel workbook and change the yellow section selector on **Dashboard**. Compare **S3** and **S4** to see how traffic exposure and outage spacing affect priorities. The **Windows** and **Data Quality** sheets document the sampling limits.

For a Windows development environment with Python installed, run these commands from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest
```

The [test fixtures](tests/fixtures/analysis_2026-12-22) are an earlier sample. The full December 26 raw archive is excluded. To collect a new sample, follow the [collector setup](docs/phase_0_collector.md) and keep the API key in a local, untracked `.env` file. See [analysis refresh](docs/phase_4_analysis_refresh.md) and [workbook instructions](docs/phase_6_workbook.md). Back up the dated outputs before running `refresh_all.bat`, which regenerates figures and the workbook.

## Sources and scope

Ontario 511 public feeds and Ontario Ministry of Transportation traffic volumes. Contains information licensed under the Open Government Licence – Ontario. See the technical report for the evidence register.

Independent student study. Proposed equipment, inspection intervals and schedules are conceptual. The software has no control connection to highway equipment. This work has no MTO endorsement or construction approval.
