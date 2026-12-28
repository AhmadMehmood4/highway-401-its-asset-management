# Technology evaluation

Prepared December 22, 2026. Source IDs (T01 to T31) refer to `technology_review_sources.md`, where every source was
opened and checked. Scores run from 1 (poor) to 5 (best). Run `python -m src.technology` to reproduce every number here.

## Findings

1. **Detection: side-fire microwave radar scores highest (4.35 of 5).** Loops are second (3.35), video detection third (3.05)
   and edge video analytics fourth (2.55). Radar stays first in all 18 sensitivity cases, by at least 0.75.
2. **Communications: fibre scores highest (4.20 of 5).** Cellular is second (3.45) and point-to-point radio third (3.10).
   Fibre stays first in all 18 cases, by at least 0.33.
3. **Neither result depends on judgement.** With every judgement-based score removed and the weights rescaled, the order is unchanged.
4. **Cold ratings are a real procurement risk.** One message-sign cut sheet lists -15 C to +60 C only [T27], and one video detection
   camera is rated to -34 C [T26]. Toronto still sees about 2 to 3 days a year below -20 C [T23]. A requirement for -40 C operation
   belongs in any specification.

## Why these two comparisons

A decision matrix only makes sense between technologies that do the same job. Loops, radar, video detection and edge analytics
all measure traffic. Fibre, cellular and radio all carry data. Cameras, message signs and weather stations do different jobs,
so they are reviewed separately below rather than scored against each other.

## Detection matrix

| Criterion | Weight | Loops | Radar | Video | Edge AI |
|---|---:|---:|---:|---:|---:|
| Accuracy | 20% | 5 | 4 | 3 | 3 J |
| Winter performance | 15% | 4 | 5 | 2 | 2 J |
| Installation disruption | 10% | 1 | 4 | 3 | 3 J |
| Maintenance | 10% | 2 | 5 | 3 | 3 J |
| Reliability and service life | 10% | 2 | 4 | 4 | 2 J |
| Power | 5% | 4 J | 5 | 4 J | 3 J |
| Scalability | 5% | 2 | 5 | 4 | 4 J |
| Integration with COMPASS and NTCIP | 10% | 5 | 4 | 3 | 2 J |
| Lifecycle cost | 15% | 3 | 4 | 3 | 2 J |
| **Weighted score** | | **3.35** | **4.35** | **3.05** | **2.55** |

J = engineering judgement. Evidence for every score is in `outputs/technology/detection_matrix.csv`.

**How to read it.** Loops are the most accurate when working [T04] and are what COMPASS was built on [T18]. They lose on what a
16 km section of Highway 401 punishes most: each repair needs a lane closure [T03], salt and frost break the sealant [T02],
and the cost database gives them a 5-year life against 10 for radar [T05]. Radar is rated to -40 C, draws 7.6 W and covers up
to 22 lanes from the roadside [T24]. Its weaknesses are per-lane occupancy (within 20% [T24]) and, for Doppler-only units,
stopped vehicles [T03], so a specification should require true presence detection.

Edge analytics scores lowest because its evidence is weakest, not because it is a bad idea: no winter freeway testing or
cost data was found [T29, T30]. It is a candidate for a pilot study, which fits MTO's description of the ITS Office's work.

## Communications matrix

| Criterion | Weight | Fibre | Cellular | Radio |
|---|---:|---:|---:|---:|
| Bandwidth | 20% | 5 | 3 | 3 J |
| Winter performance | 10% | 5 J | 4 J | 3 J |
| Installation disruption | 10% | 2 | 5 | 4 J |
| Maintenance | 10% | 4 | 4 J | 3 J |
| Reliability | 15% | 4 | 3 | 3 J |
| Power | 5% | 4 J | 4 J | 3 J |
| Scalability | 10% | 5 | 3 | 3 J |
| Integration | 10% | 5 | 3 | 3 J |
| Lifecycle cost | 10% | 3 | 3 | 3 |
| **Weighted score** | | **4.20** | **3.45** | **3.10** |

Fibre wins on bandwidth (1 to 10 Gbps against about 20 Mbps for 4G [T11]) and integration, since COMPASS already runs on fibre
[T18]. Cellular is the sensible fallback for a single remote device: low installation disruption, but carriers discourage
continuous video streaming [T11]. Industrial Ethernet is not in this table because it is the switching layer that runs over
fibre or copper, not an alternative medium.

Point-to-point radio has the weakest evidence: 8 of its 9 scores are judgement. Its third place should be read as "not shown
to be better", not as a measured result.

## Sensitivity test

Each weight was moved 10 percentage points up and down, with the other weights rescaled so the total stays 100%.
That gives 18 cases per matrix. Results are in `outputs/technology/*_sensitivity.csv`.

| Matrix | Cases with the same winner | Smallest winning margin |
|---|---:|---:|
| Detection | 18 of 18 | 0.75 |
| Communications | 18 of 18 | 0.33 |

## Technologies reviewed without scoring

| Technology | Key evidence | Implication for this corridor |
|---|---|---|
| CCTV cameras | Operators confirm incidents on camera after a detector alarm [T18]. MTO's Central Region traffic centre monitors more than 240 cameras [T20]. One PTZ camera reaches -50 C only on a 60 W supply, and -30 C on 30 W [T25]. NTCIP 1205 covers camera control [T15] | Size camera power for heaters, not normal operation. 10-year life [T05] |
| Message signs | NTCIP 1203 for control [T13], NEMA TS 4-2023 for hardware [T17]. One cut sheet rated -15 C only [T27] | Require cold rating and NTCIP 1203 in any specification |
| Road weather stations | Measure pavement temperature, surface state and visibility [T12]. MTO operates 192 stations across Ontario, with 24 more due in 2024 [T21]. NTCIP 1204 [T14]. 25-year life [T05] | No source confirmed a station on this section of Highway 401. Worth asking MTO |
| Roadside power | City of Toronto power assemblies need an ESA approval label and wiring to the Ontario Electrical Safety Code [T31] | The load assessment must budget winter heater loads |

## Limits

- All cost figures are US data in 2020 dollars [T05 to T08]. No Ontario or Canadian unit costs were found.
- Which detectors MTO uses on this section today was not confirmed. Sources show loops in 1999 [T18] and some roadside
  detectors by 2008 [T19].
- Weights are judgement, stated openly and tested. A different reader could choose others, which is why the sensitivity test exists.
