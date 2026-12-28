> **Superseded (Dec 22, 2026).** This workbook used simulated asset conditions and is retired. See docs/phase_6_workbook.md for the real-data workbook.

# Phase 3: asset model and Excel workbook

## 1. What we are building

`engineering/excel/ITS_Asset_Management_and_Maintenance.xlsx`: 50 conceptual assets, their inspections, a priority
score, a maintenance schedule, lifecycle costs and three budget scenarios. It works without Python.

## 2. Why it matters for ITS

A maintenance budget never covers everything. This shows which equipment to fix first, what happens to the rest, and why.
It matches two parts of the posting: asset management, and advanced Excel.

## 3. How a score works

Score = 100 × (weighted average of five 1 to 5 scores − 1) ÷ 4

Example, queue warning sign QWS-S8-01:

| Criterion | Score | Weight | Product |
|---|---:|---:|---:|
| Safety impact | 5 | 30% | 1.50 |
| Operational criticality | 4 | 25% | 1.00 |
| Condition deterioration | 5 | 25% | 1.25 |
| Failure likelihood | 5 | 15% | 0.75 |
| Maintenance urgency | 1 | 5% | 0.05 |
| **Total** | | | **4.55** |

100 × (4.55 − 1) ÷ 4 = **88.75**, which is Critical. Find it on the Maintenance Priority Model sheet.

## 4. What the results show

- 17 of 50 assets are Critical or High. All 7 network switches are among them, because their simulated condition is poor.
- With 50% of the money needed, the Priority method pays for one $67,500 queue warning sign and funds 10 assets in all.
  With 25%, that sign does not fit, so 9 cheaper assets are funded. More money barely changes the count.
- **Try this:** on Budget Planning, change B5 from `Priority` to `Value`. Compare the number of assets and the risk
  reduction. Be ready to say which method you would recommend, and when.
- Changing any weight by 10 points keeps at least 9 of the top 10 assets in place, so the ranking is stable.

These describe simulated assets. Never present them as findings about MTO equipment.

## 5. Your part in Excel (about 1.5 hours)

Python cannot create these reliably, and building them yourself is what makes the skill yours.

**A. First check.** Open the file in desktop Excel. If it opens in Protected View, click Enable Editing.
Look for `#NAME?` or a repair message and send me a screenshot if you see one. On the dashboard, the total check should say OK.

**B. PivotTable and PivotChart.**
1. Click any cell in the Asset Register table. Choose Insert > PivotTable > New Worksheet. Name the sheet `Pivot Analysis`.
2. Rows: Type. Columns: Priority class. Values: Asset ID (Count) and Replacement cost (Sum).
3. Choose PivotTable Analyze > PivotChart > Stacked Column.
4. Check that the grand total is 50.

**C. Slicers.**
1. Click the PivotTable. Choose PivotTable Analyze > Insert Slicer. Tick Section, Priority class and Status.
2. Click the Asset Register table. Choose Table Design > Insert Slicer. Tick Type and Priority class.

**D. What-if data table.**
1. On Lifecycle Cost Analysis, pick an empty area. Put 2%, 3%, 4%, 5%, 6%, 7% and 8% down a column.
2. In the cell above and to the right of the first rate, enter `=J18`, the total present value.
3. Select the block, then Data > What-If Analysis > Data Table. Column input cell: `B5`.
4. The 3%, 5% and 8% rows should match the totals in columns K, J and L.

**E. Power Query.**
1. Run `python -m src.build demo`. Choose Data > Get Data > From File > From Text/CSV and open `outputs/demo_section_rates.csv`.
2. Click Transform Data, check the column types, then Close & Load to a new sheet. Label the sheet SIMULATED.

Save your version under a new name, such as `..._final.xlsx`. Running the Python builder overwrites the original.

## 6. How it was checked

- A separate Python model calculates every score, class, action, budget and lifecycle cost. An automated test compares them with the workbook, for all 50 assets.
- The test uses a copy where XLOOKUP is replaced by INDEX/MATCH, because the test program does not have XLOOKUP. So XLOOKUP, FILTER, SORT, SORTBY and UNIQUE have **not** been tested in real Excel. Step A does that.
- Lifecycle present values are checked year by year, not with the same formula.

## 7. Where the numbers come from

Camera, detector, sign and cable costs come from US Department of Transportation figures in 2020 US dollars.
Cabinet, switch, UPS and pedestal costs are judgement. The exchange rate (1.35) and cost escalation (1.25) are assumptions
you should check before Monday. Both are yellow cells on the last sheet.

## 8. Questions to prepare for

1. Why is a weighted average of 3 worth 50 and not 60?
2. Why does age alone not trigger replacement?
3. Which two criteria overlap, and what did you do about it?
4. Why can routine service show no reduction in risk score?
5. When would you fund by value instead of priority?
