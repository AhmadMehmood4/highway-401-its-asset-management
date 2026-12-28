# Phase 5: engineering deliverables in AutoCAD, Visio and MS Project

Python generates a correct starting file for each tool. You then open it, rebuild a part of it by hand,
and save the result. That way you can say truthfully in an interview that you used the tool, and you will be
able to answer questions about it.

Run everything in a **second PowerShell window**. The collector window stays untouched.

```powershell
cd C:\Users\azmeh\OneDrive\Desktop\projects\its-highway-401
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m src.technology
python -m src.schedule
python -m src.drawing --preview
python -m src.architecture
```

None of these commands read the database or the raw data, so they cannot affect the collector.

## 1. AutoCAD: ITS-001 representative section (about 2 hours)

File: `engineering\autocad\ITS-001_representative_section.dxf`

1. Open the DXF in AutoCAD. Type `UNITS` and confirm that the insertion scale is **Meters**.
2. Click the **A3 Sheet** tab at the bottom. That is the plotted sheet: title block, notes and a 1:1000 viewport.
3. Type `LA` for the Layer Properties Manager. Every layer follows a discipline prefix: C = civil (roadway),
   E = electrical/ITS, G = general (annotation, title block). Freeze `E-ITS-PROP` and thaw it again to see what is proposed.
4. Exercises to do yourself (these give you real practice):
   - Add a third radar station at chainage 0+170, using `INSERT` on the `RADAR` block, on layer `E-ITS-PROP`.
   - Measure from station 1 to the new station with `DIMLINEAR`, using dimension style `ITS`.
   - Fill in your full name in the title block with `DDEDIT` (or by double-clicking the text).
   - Plot to PDF: `PLOT` > printer "DWG To PDF.pc3" > paper ISO A3 > scale 1:1 (the viewport already holds 1:1000).
5. Save as `ITS-001_representative_section.dwg` next to the DXF.

What to say about it: the plan is schematic. Lane count and widths are assumed and labelled as such. It separates
existing (green, from the public 511 camera listing) from proposed (magenta), and it is marked "Not for construction".

## 2. Visio: system architecture (about 2 hours)

Files: `engineering\architecture\system_architecture.png` (visual reference), `visio_reference_layout.md` (every shape and
connector, measured in mm) and `system_architecture.drawio` (editable in diagrams.net; Visio cannot open it).

1. Visio > New > **Basic Diagram** (metric). Design > Size > custom **420 x 336 mm**, landscape.
2. Draw the six containers from the reference table first (zones A, C, D, the external boundary band, the roadside cabinet,
   the MTO internal boundary). Insert > Container keeps their contents together when moved.
3. Add the shapes as rounded rectangles at the listed X, Y, width and height. Visio measures Y from the bottom:
   Visio Y = 336 - Y - height. Proposed equipment gets a dashed outline; external systems a grey fill.
4. Use **right-angle connectors** (Home > Connector) and match the listed waypoints. Line styles carry meaning:
   navy data and status, purple control, orange dash-dot power, grey dashed public Internet, dotted "imported into workbook".
5. Add the legend and the title block (figure ID FIG-ARCH-01, Rev B, date, conceptual disclaimer) as on the PNG.
6. Save as `system_architecture.vsdx` and export a PDF.

Points to be able to explain: why the DMS has control flowing out and status flowing back; why fibre (a medium) is drawn
separately from NTCIP (protocols); why the MTO internal network is marked "not modelled"; why the 511 API sits at the
external boundary; and why the drawing and schedule (zone D) do not depend on the incident analytics.

## 3. Microsoft Project: conceptual implementation schedule (about 1 hour)

File: `engineering\project_schedule\ITS_upgrade_schedule.xml`

1. Project > File > Open > set the file type to **XML Format (*.xml)** > choose the file > "As a new project".
2. Check that it opened correctly: 32 working tasks plus 7 summary tasks, starting Mon May 3, 2027 and finishing
   Mon Mar 6, 2028. Compare with `ITS_upgrade_schedule.csv` and `gantt.png`.
3. Format > tick **Critical Tasks**. The critical path runs through procurement (tender, award, then 40 days of
   equipment delivery). Fibre installation and cabinet foundations have slack.
4. Add a holiday calendar: Project > Change Working Time > add Ontario statutory holidays for 2027.
   The finish date will move later. Python did not account for holidays; that is a known simplification.
5. Set a baseline: Project > Set Baseline. Then change the tender period from 20 to 30 days and watch the finish move.
   That is a good interview example of schedule risk.
6. Save as `ITS_upgrade_schedule.mpp`.

This is a hypothetical deployment schedule. Durations are planning assumptions. It is kept separate from the student
project timeline on purpose.

## 4. Technology evaluation

`python -m src.technology` writes `outputs\technology\*_matrix.csv` and `*_sensitivity.csv`. The write-up is in
`engineering\research\technology_evaluation.md`. The rebuilt Excel workbook will include both matrices with live
weights, so you can change a weight and watch the ranking move.
