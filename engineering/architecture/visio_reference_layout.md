# Visio reference layout

FIG-ARCH-01 Rev B, 2026-12-23. Page: custom 420 x 336 mm, landscape, origin top-left (Visio measures from bottom-left: Visio Y = 336 - Y - height for shapes). All values in millimetres. The PNG preview is the visual reference.

## Containers (draw first, send to back)

| ID | Label | X | Y | Width | Height | Line |
|---|---|---|---|---|---|---|
| zone_a | A   CONCEPTUAL FIELD ITS | 10 | 22 | 400 | 148 | solid #1F3864 |
| cabinet | Roadside cabinet (proposed) | 116 | 36 | 140 | 104 | dashed #1F3864 |
| mto | MTO internal (not modelled) | 344 | 34 | 62 | 68 | dashed #7F7F7F |
| band | EXTERNAL SYSTEM BOUNDARY: public Internet | 10 | 175 | 400 | 26 | dashed #7F7F7F |
| zone_c | C   STUDENT SOFTWARE (built and tested) | 10 | 206 | 272 | 94 | solid #1B7F79 |
| zone_d | D   INDEPENDENT DELIVERABLES | 288 | 206 | 122 | 94 | solid #404040 |

## Shapes (rounded rectangle, text top-centred; name bold 9 pt, lines 8 pt)

| ID | Name | Lines | X | Y | Width | Height | Style |
|---|---|---|---|---|---|---|---|
| cctv | CCTV camera | Existing (per 511 listing); IP video, PTZ | 24 | 40 | 72 | 24 | Existing (public sources) |
| radar | Radar detector station | Proposed; side-fire, all lanes | 24 | 74 | 72 | 24 | Proposed (conceptual) |
| dms | Dynamic message sign | Proposed; with sign controller | 24 | 108 | 72 | 24 | Proposed (conceptual) |
| ctrl | Field controller / device server | polls devices, logs faults | 126 | 48 | 120 | 20 | Proposed (conceptual) |
| switch | Managed Ethernet switch | industrial temperature range; copper in cabinet, fibre uplink | 126 | 74 | 120 | 24 | Proposed (conceptual) |
| pdu | Power distribution | breakers, surge protection,; feeds all equipment | 126 | 106 | 56 | 26 | Proposed (conceptual) |
| ups | UPS | battery backup for; controller and network | 190 | 106 | 56 | 26 | Proposed (conceptual) |
| utility | Utility supply | service and disconnect | 190 | 146 | 56 | 18 | Proposed (conceptual) |
| fibre | Fibre optic backbone | communications medium; (single-mode fibre) | 268 | 74 | 64 | 24 | Proposed (conceptual) |
| toc | Traffic operations centre | Existing (MTO); COMPASS; monitoring and; device control | 350 | 48 | 50 | 46 | Existing (public sources) |
| protocols | Application protocols | over TCP/IP on Ethernet:; NTCIP 1205  CCTV control; NTCIP 1209  detector data; NTCIP 1203  message signs; IP video stream | 264 | 108 | 74 | 34 | note |
| api | Ontario 511 public API | external system, open data (OGL-Ontario) | 150 | 179 | 120 | 18 | External system |
| collector | Collector | 5 endpoints, rate limit,; retries, poll log | 18 | 222 | 60 | 22 | Built and tested software |
| raw | Raw store | gzip JSON files; (never altered) | 88 | 222 | 52 | 22 | Built and tested software |
| snapshot | Analysis snapshot | read-only copy; of the raw data | 150 | 222 | 56 | 22 | Built and tested software |
| analysis | Analysis | censoring, extent,; camera register | 216 | 222 | 60 | 22 | Built and tested software |
| live | Live database | SQLite, rebuilt; every 30 minutes | 18 | 262 | 60 | 20 | Built and tested software |
| reference | MTO reference data | AADT, section; lengths (S04) | 88 | 262 | 52 | 20 | Input data |
| outputs | Outputs | analysis CSVs, figures (PNG, SVG),; Excel workbook, technical report | 150 | 262 | 126 | 20 | Built and tested software |
| sources | Technical sources and assumptions |  | 296 | 224 | 100 | 12 | Input data |
| tech | Technology evaluation | weighted matrices, sensitivity | 296 | 242 | 100 | 16 | Generated deliverable |
| schedule | Implementation schedule | MS Project XML, Gantt | 296 | 262 | 100 | 16 | Generated deliverable |
| dxf | DXF drawing ITS-001 | schematic, not for construction | 296 | 282 | 100 | 16 | Generated deliverable |

## Connectors (use Visio's right-angle connector, then match these waypoints)

| ID | Type | Waypoints (x, y) | Arrow |
|---|---|---|---|
| cctv_data | Data and status flow | (96, 49) > (112, 49) > (112, 77) > (126, 77) | end |
| cctv_ctrl | Control commands | (126, 81) > (108, 81) > (108, 55) > (96, 55) | end |
| radar_data | Data and status flow | (96, 87) > (126, 87) | end |
| dms_status | Data and status flow | (96, 117) > (108, 117) > (108, 91) > (126, 91) | end |
| dms_ctrl | Control commands | (126, 95) > (112, 95) > (112, 123) > (96, 123) | end |
| ctrl_switch | Ethernet link (no direction) | (186, 68) > (186, 74) | none |
| switch_fibre_data | Data and status flow | (246, 82) > (268, 82) | end |
| fibre_switch_ctrl | Control commands | (268, 90) > (246, 90) | end |
| fibre_toc_data | Data and status flow | (332, 82) > (350, 82) | end |
| toc_fibre_ctrl | Control commands | (350, 90) > (332, 90) | end |
| utility_ups | Electrical power | (218, 146) > (218, 132) | end |
| ups_pdu | Electrical power | (190, 119) > (182, 119) | end |
| pdu_bus | Electrical power | (140, 132) > (140, 145) > (16, 145) > (16, 60) > (24, 60) | end |
| pdu_radar | Electrical power | (16, 94) > (24, 94) | end |
| pdu_dms | Electrical power | (16, 128) > (24, 128) | end |
| toc_api | Publication (not modelled) | (375, 94) > (375, 188) > (270, 188) | end |
| api_collector | Public Internet (HTTPS) | (160, 197) > (160, 213) > (48, 213) > (48, 222) | end |
| collector_raw | Software or file flow | (78, 233) > (88, 233) | end |
| raw_snapshot | Software or file flow | (140, 233) > (150, 233) | end |
| snapshot_analysis | Software or file flow | (206, 233) > (216, 233) | end |
| collector_live | Software or file flow | (48, 244) > (48, 262) | end |
| reference_analysis | Software or file flow | (114, 262) > (114, 253) > (228, 253) > (228, 244) | end |
| analysis_outputs | Software or file flow | (262, 244) > (262, 262) | end |
| sources_bus | Software or file flow | (396, 230) > (404, 230) > (404, 290) > (396, 290) | end |
| sources_tech | Software or file flow | (404, 250) > (396, 250) | end |
| sources_schedule | Software or file flow | (404, 270) > (396, 270) | end |
| tech_outputs | Imported into workbook | (296, 250) > (285, 250) > (285, 274) > (276, 274) | end |
| schedule_join | Imported into workbook | (296, 270) > (285, 270) | none |

## Conventions

- Colour carries flow type only: navy data and status, purple control, orange dash-dot power, grey dashed public Internet.
- Media (fibre, copper Ethernet) are shapes or links; protocols (NTCIP over TCP/IP) are listed separately.
- The MTO internal boundary is drawn but not modelled: no internal MTO network connection is implied.
- Zone D deliverables come from sources and assumptions, not from incident analytics.
