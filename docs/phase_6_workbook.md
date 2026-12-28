# Phase 6: the asset management workbook

File: `engineering\excel\ITS_Highway401_Asset_Management.xlsx`, built by `python -m src.workbook` from `outputs\analysis`.

## Refreshing (no manual rebuilding)

Close the workbook in Excel, then in a **second PowerShell window** (the collector keeps running):

```powershell
cd C:\Users\azmeh\OneDrive\Desktop\projects\its-highway-401
.\refresh_all.bat
```

That runs the analysis refresh (on a copy of the raw data) and rebuilds the workbook. Everything you can edit
(yellow cells: weights, bands, thresholds, likelihoods, out-of-service flags, plan start, holidays, technology weights
and the sensitivity test) is read from the old file and written into the new one. Values derived from data are always
recomputed.

## What is a formula and what is data

Python supplies only observations (511 records, poll log, MTO volumes) and geometry (section, chainage, distance to
interchange). Everything else is a live Excel formula over named tables: criticality scores and classes, coverage gaps,
the outage scenario, risk, the 24-month maintenance calendar, section totals, data-quality checks, technology rankings,
sensitivity, and the schedule dates (WORKDAY with a holiday list).

Every table header is coloured by class: **Observed** (blue), **Derived** (green), **Assumption** (orange),
**Conceptual** (purple), **Input** (gold). The Dictionary sheet lists every column, generated with the workbook.

## Things to try (and to show in an interview)

1. **Outage scenario.** Assets sheet, set CAM-511-337 (Bathurst) to *Out of service = Yes*. Its neighbours' gap-if-fails
   rises from about 1.4 km to 2.5 km, the dashboard's largest spacing changes, and the action reads "Restore service".
2. **Change a weight.** Assumptions, set `W_Incidents` to 0.5. Scores re-rank; the Risk sheet chart shows why.
3. **Sensitivity.** Technology sheet: pick a criterion and a change (for example Winter performance, -20). The test-weight
   column and "Highest with test weights" update. Radar and fibre stay first; that is the point of the test.
4. **Section profile.** Dashboard, choose a section in the yellow cell.
5. **Holidays.** Schedule sheet, add Ontario statutory holidays for 2027. Every date after them moves.

## PivotTable and slicer (Excel skills worth doing by hand, about 20 minutes)

XlsxWriter cannot create PivotTables or slicers, so build one yourself:

1. Click any cell in the Events table (`tblEvents`). **Insert > PivotTable > New worksheet**.
2. Rows: *Primary section*. Columns: *Event type*. Values: *Event ID* (Count).
3. Click in the PivotTable, then **PivotTable Analyze > Insert Slicer**, tick *Schedule status* and *Direction*.
   Click "Scheduled after window" to see what was announced but not yet in effect.
4. Repeat on `tblAssets`: Rows *Section*, Columns *Criticality*, Values *Asset ID* (Count), slicer *Recommended action*.
5. After a refresh, the new workbook has no PivotTables (it is rebuilt). Keep yours in a separate file that points at the
   tables, or rebuild it in a minute. Note this honestly if asked.

## Optional: Power Query

If you want Excel itself to pull new data: **Data > Get Data > From File > From Text/CSV**, choose
`outputs\analysis\corridor_events.csv`, **Load To > Table** on a new sheet. **Data > Refresh All** then re-reads the
CSV after each `python -m src.refresh`. The main workbook does not depend on this.

## How it was verified

- `tests/test_workbook.py` builds the workbook from a fixed copy of the Dec 22 analysis, recalculates it in LibreOffice
  (the check build swaps XLOOKUP for INDEX/MATCH, which LibreOffice 24.2 can evaluate), and compares every corridor
  camera's score, class, gap and action, plus headline figures, with Python's own results. On Windows without LibreOffice
  this test is skipped; the build and input carry-over tests still run.
- During development all 17 cameras x 10 fields (170 values), 42 summary figures and all 39 schedule rows matched.
- Not verified here: rendering in Microsoft Excel itself (no Excel in the build environment). Open it, check the
  Dashboard charts draw, and tell me if anything looks off.
