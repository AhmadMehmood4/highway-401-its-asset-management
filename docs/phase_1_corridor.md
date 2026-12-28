# Phase 1: corridor, sources and assumptions

## 1. What we are building

The evidence base: a corridor defined by official data, an overview of COMPASS, and registers of
every source and assumption.

## 2. Why it matters for ITS

An engineering recommendation is only as good as its inputs. Reviewers ask "where did this number come from?"

## 3. The corridor

Nine MTO traffic sections, from Highway 400 (exit 359) to Highway 404/Don Valley Parkway (exit 375).
Lengths and volumes are from MTO's Traffic Volumes 1988-2024 file [S04]. AADT is the average number of vehicles per
day over a year, both directions combined.

| ID | Section | Length (km) | 2024 AADT | 2024 winter |
|---|---|---:|---:|---:|
| S1 | Highway 400 to Keele Street | 3.050 | 416,100 | 374,800 |
| S2 | Keele Street to Dufferin Street | 1.950 | 411,900 | 371,000 |
| S3 | Dufferin Street to Allen Road | 0.759 | 425,000 | 408,300 |
| S4 | Allen Road to Bathurst Street | 1.400 | 395,300 | 356,000 |
| S5 | Bathurst Street to Avenue Road | 1.080 | 362,900 | 348,600 |
| S6 | Avenue Road to Yonge Street | 1.718 | 363,300 | 349,000 |
| S7 | Yonge Street to Bayview Avenue | 2.031 | 359,100 | 323,400 |
| S8 | Bayview Avenue to Leslie Street | 1.945 | 351,400 | 337,600 |
| S9 | Leslie Street to Highway 404/Don Valley Parkway | 2.018 | 356,100 | 313,300 |
| | **Total** | **15.951** | | |

## 4. Calculations

**Exposure** = AADT × length. For S1: 416,100 × 3.050 = 1,269,105 vehicle-km per day.
The corridor total is 6,095,801 vehicle-km per day, or 5,596,656 in winter (8.2% lower).
Data is being collected in winter, so event rates use the winter volume. This is the denominator for event rates.

**Travel time** = length ÷ speed × 60. This was tested against published figures for Highway 427 to 404 [S05]:

| | Length | Speed | Calculated | Published |
|---|---:|---:|---:|---:|
| 2016 | 23.6 km | 56 km/h | 25.3 min | about 25 min |
| 2024 | 23.6 km | 47 km/h | 30.1 min | 28 to 32 min |

The 23.6 km is the corridor plus four MTO sections west of Highway 400 (2.411 + 2.432 + 1.369 + 1.450).
The agreement supports both the MTO lengths and the formula.

## 5. Run and verify

```powershell
.\.venv\Scripts\python.exe -m src.corridor
```

Two independent checks: the lengths add to 15.951 km, and the exit numbers, which count kilometres, give 375 − 359 = 16.
The nine volumes first read from the MTO website by hand also match the file exactly.

## 6. What the MTO files contain

`python -m src.reference` turned the two downloads into small extracts, which are already in `data/reference`. You only
need to run it if MTO updates a file. It expects `Traffic_Volumes_1988-2024.csv` and `lhrs_feature_points_july2015.xlsx`
in `data/reference/downloads`.


- `corridor_sections.csv`: length, annual, summer and winter volume, truck share and design-hour values
- `corridor_volume_history.csv`: 36 years of volumes. 2020 is missing from MTO's file
- `corridor_features.csv`: 109 features, such as bridges and transfer lanes, by distance from each section's base point

The highway reference spreadsheet has **no coordinates**. It locates features by distance along the highway, which
is how the conceptual assets are placed. Coordinates are only needed for the dashboard map. They should come from
the GIS files on the same page: **Routes (English, ZIP)** and **Base points (English, ZIP)** at
https://data.ontario.ca/en/dataset/linear-referencing-and-composite-listing-ontario-highways

## 7. Limits

- Volumes are daily averages for both directions. They do not show hourly patterns.
- Some yearly volumes change by very regular amounts, so they may be estimates between counts. The metadata PDF on the MTO page should explain the count codes.
- The design-hour split is 50% to 58% in the busier direction. That describes one hour, not the whole day.
- The reference file describes July 2015.

## 8. Link to the posting

Technology review, data analytics, and handling new information carefully.
