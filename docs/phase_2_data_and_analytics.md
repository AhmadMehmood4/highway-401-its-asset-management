# Phase 2: database and analytics

## 1. What we are building

A SQLite database rebuilt from the saved polls, plus calculations for incidents, exposure rates,
durations, traffic flow and alerts.

## 2. Why it matters for ITS

A traffic centre needs to know how often incidents happen, how long they last, and whether a location
is really worse or simply busier. Each needs careful handling of missing data.

## 3. Run it

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m src.build demo
.\.venv\Scripts\python.exe -m src.build real
.\.venv\Scripts\python.exe -m src.benchmark
```

`demo` uses 21 simulated days. `real` uses whatever your collector has saved. Both save CSV files in `outputs/`.
Open `database/demo.db` in DB Browser for SQLite to look around.

## 4. The calculations

| Quantity | Formula | Worked example |
|---|---|---|
| Density | volume ÷ speed | 2,000 veh/h ÷ 50 km/h = 40 veh/km |
| Travel time index | free-flow speed ÷ speed | 100 ÷ 50 = 2.0, so the trip takes twice as long |
| Average speed | vehicle-km ÷ vehicle-hours | Equal volumes at 100 and 50 km/h average 66.7, not 75 |
| Event rate | events × 1,000,000 ÷ (vehicles a day × km × days) | 10 × 1,000,000 ÷ (100,000 × 2 × 5) = 10 per million vehicle-km |
| Duration | midpoint of last seen and first missing, minus start | Last seen 8:40, missing 8:45, start 8:10 = 32.5 min |

**Why rates have a range.** A small count varies by chance. With 10 events, the true average could
reasonably be from 4.8 to 18.4. A section is called above average only if its whole range is above the
corridor average.

## 5. How an event ends

511 does not say when an event ended. An event closes when it is missing from two good polls in a row.
Failed and empty polls are ignored. If the end is not known to within 30 minutes, the duration is left out and counted.

## 6. Verify it

- **Known truth.** The demo invents events with known durations, hides the truth from the loader, and
  compares. Over 309 events the mean error was -0.04 minutes and the largest was 2.5 minutes, which is
  half the 5-minute polling interval, as expected.
- **No false hotspots.** The demo gives every section the same underlying rate. The report correctly says
  "No clear difference" for all nine, even though counts range from 17 to 64.
- **By hand.** Pick one section from the output and repeat its rate on a calculator.

## 7. Index benchmark

Measured on the development computer, 155,520 rows, median of 25 runs. Run it on yours and quote your own numbers.

| Query | Before (ms) | After (ms) |
|---|---:|---:|
| One segment, one day | 7.766 | 0.016 |
| Latest reading, one segment | 8.840 | 0.007 |
| Whole-table average | 7.692 | 8.330 |

The last row is the useful one to explain: an index cannot help a query that reads every row.

## 8. Limits

- Simulated speeds and volumes only return their own assumptions. Never describe them as Highway 401 results.
- An event at an interchange is placed in the section downstream of it until coordinates are available.
- The real build has been tested with no data and simulated data, not with live 511 records.
- With fewer than 14 days, report counts only.

## 9. Link to the posting

Data analytics with programming, and investigation.
