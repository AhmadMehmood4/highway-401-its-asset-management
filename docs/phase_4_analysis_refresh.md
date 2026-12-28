# Analysis refresh: real Ontario 511 data

`refresh_all.bat` (or `python -m src.refresh`) rebuilds every data-dependent output from what the collector has
saved so far. Run it as often as you like. It is safe while the collector runs.

## What it does, in order

1. **Copies** `data\raw` to a temporary folder. A poll-log line the collector is writing at that moment is skipped,
   so the copy is consistent. Nothing in `data\raw` or `database\highway401.db` is ever changed.
2. **Estimates the corridor line** from real camera coordinates. Each 511 camera's location text names a cross
   street, so the average position of cameras naming, for example, Keele Street estimates where that interchange is.
   An interchange with no camera is interpolated by exit number, because exit numbers count kilometres.
   It is checked two ways: each point must be east of the last, and the total length must be close to MTO's 15.95 km.
   Result: `data\reference\interchanges_estimated.csv` (derived public data).
3. **Builds** `database\analysis_snapshot.db` from the copy, placing events by coordinates where possible and by
   interchange names otherwise.
4. **Calculates** coverage, unique events, durations, section counts, overlaps and peak activity.
5. **Builds the camera register** and its criticality scores.
6. **Writes** CSV files and `summary.json` to `outputs\analysis`, and four charts to `outputs\figures`.

## How unchanged polls are treated

When 511 returns exactly what it returned last time, the collector logs the poll as `unchanged` and keeps no new file.
That poll still counts as a good observation: it proves every listed event was still there at that time, so it
extends each event's last-seen time. It never creates a new event. A `failed` poll proves nothing, so it is a gap,
and an event is only ended after it is missing from two good polls in a row.

## Definitions to be able to explain

| Term | Meaning |
|---|---|
| Unique event | One 511 ID. Seen 300 times, it is still one event |
| Started before collection | Listed in the first good poll. Its observed time is only a lower bound |
| Still active | Listed in the last good poll. It has not ended yet |
| Observed duration | First seen to the midpoint between last seen and first missing. How long 511 listed it, not how long the road was blocked |
| Reported duration | 511's start time to the same end point. Only for events that ended during collection |
| Coverage | Good polls divided by the polls expected every 5 minutes between the first and last good poll |
| Gap | More than 10 minutes between good polls |

Exposure rates (events per million vehicle-km) are withheld until there are at least 20 incidents. Even then, they
combine holiday-period events with MTO's winter average traffic, so they are descriptive only.

## Camera criticality: a proposed method, not a condition rating

511 publishes where each camera is and whether its views are enabled. It does not publish physical condition, so the
register assigns none. Each corridor camera gets four 1-to-5 scores:

| Criterion | Weight | How it is scored | Why |
|---|---:|---|---|
| Traffic exposure | 30% | Section winter volume (MTO), scaled from the lowest section (1) to the highest (5) | More drivers depend on what the camera sees |
| Coverage gap if it fails | 30% | Distance between its two neighbours: under 0.8 km = 1 ... 3.2 km or more = 5 | Measures redundancy. A camera with close neighbours can be backed up |
| Interchange role | 25% | Within 0.5 km of Highway 400, Allen Road or Highway 404 = 5; of another interchange = 3; otherwise 2 | Freeway-to-freeway interchanges are where problems spread fastest |
| Observed incidents | 15% | Unique incidents in its section during collection: 0 = 1 ... 6 or more = 5 | Real but short record, so the lowest weight |

Score = 100 × (weighted average − 1) ÷ 4. High is 60 or more, Medium 40 to 59, Low under 40.
Proposed inspection interval: 6 months for High, following FHWA's pole-level camera check, and 12 months otherwise.
These weights are engineering judgement. They are inputs in the workbook, so they can be tested.

## Run it

Open a second PowerShell window in the project folder (the collector keeps running in its own window):

```powershell
.\.venv\Scripts\python.exe -m src.refresh
```

Expected: a coverage line near 100%, unique event counts, nine section lines, a camera line, and `Corridor line: OK`.
If it says the corridor line could not be estimated, events are still placed by interchange names.

## Corrections, Dec 23, 2026

Two methodological errors were found while redesigning the figures. Both are fixed in `src/analysis/observed.py`
and covered by tests.

1. **Hour attributed to incidents already active at collection start.** The code used the time they were first seen
   (the collection start) while the chart note claimed the 511 start time. Either way the hour says nothing about when
   they happened. Now: hourly counts include only incidents that began during observation, by 511-reported start time;
   the number excluded is shown on the chart. Effect on the Dec 22 data: none (the one incident began at 9:27 PM,
   during observation).
2. **Construction projects appearing to end early.** Construction is polled hourly, so a project's last-seen time is the
   last hourly poll, and the 5-minute event polls after it did not count it. Project 396 therefore seemed to drop out at
   10:21 PM. Now an event still listed at its own feed's last poll counts as listed to the end of the window. Effect: the
   roadwork series in `active_events_by_poll.csv` is 12 throughout (previously 12, then 11 for the last two polls).
   Incident figures, event counts, durations and camera scores are unchanged.
