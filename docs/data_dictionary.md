# Data dictionary

The full definition is `database/schema.sql`. Times are UTC. Costs are Canadian dollars.

```mermaid
erDiagram
    corridor_sections ||--o{ highway_segments : "has two directions"
    corridor_sections |o--o{ traffic_events : "located in"
    highway_segments |o--o{ traffic_events : "direction known"
    highway_segments ||--o{ traffic_measurements : records
    traffic_events ||--o{ event_snapshots : "changes over time"
    corridor_sections ||--o{ infrastructure_assets : contains
    infrastructure_assets |o--o{ infrastructure_assets : "parent of"
    infrastructure_assets ||--o{ asset_inspections : inspected
    infrastructure_assets ||--o{ maintenance_records : maintained
    corridor_sections |o--o{ alerts : about
    infrastructure_assets |o--o{ alerts : about
    technology_options ||--o{ technology_scores : scored
```

`public_cameras` and `ingestion_logs` have no links, on purpose.

| Table | One row is | Filled in | Classification |
|---|---|---|---|
| corridor_sections | One MTO traffic section | Phase 2 | Official public data |
| highway_segments | One direction of a section | Phase 2 | Derived public data |
| traffic_events | One 511 event | Phase 2 | Official, or synthetic in the demo |
| event_snapshots | One version of an event | Phase 2 | Same as the event |
| traffic_measurements | One 15-minute reading | Phase 2 | Synthetic engineering data |
| public_cameras | One published camera | Phase 2 | Official public data |
| ingestion_logs | One poll | Phase 2 | Project record |
| alerts | One review recommendation | Phases 2 and 3 | Same as its source |
| infrastructure_assets | One conceptual asset | Phase 3 | Conceptual proposed infrastructure |
| asset_inspections, maintenance_records | One inspection or job | Phase 3 | Synthetic engineering data |
| technology_options, technology_scores | One option, one score | Phase 5 | Judgement with evidence |

## Fields that need explaining

| Field | Meaning |
|---|---|
| aadt_both, winter_adt_both | Average vehicles per day, both directions: whole year, and winter |
| lhrs_offset_km | Kilometres west of the section's MTO base point |
| section_id, segment_id in traffic_events | Section only, if direction is unknown. Both empty, if the event could not be placed |
| location_method | `coordinates`, `description` (interchange names) or `none` |
| last_seen_utc, first_missing_utc | The event ended between these two times |
| volume_vph | Vehicles per hour, not per 15 minutes |
| occupancy_pct | Percent of time a detector is covered by a vehicle |
| parent_asset_id | The cabinet an item sits in |
