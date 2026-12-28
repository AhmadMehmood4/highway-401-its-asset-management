-- Times are UTC text, for example 2026-12-17T18:05:00Z.
PRAGMA foreign_keys = ON;

CREATE TABLE corridor_sections (
    section_id     TEXT PRIMARY KEY,
    section_order  INTEGER NOT NULL UNIQUE,          -- west to east
    lhrs           INTEGER NOT NULL UNIQUE,          -- MTO reference number
    section_name   TEXT NOT NULL,
    length_km      REAL NOT NULL CHECK (length_km > 0),
    aadt_both      INTEGER NOT NULL CHECK (aadt_both > 0),
    winter_adt_both INTEGER NOT NULL CHECK (winter_adt_both > 0),
    truck_pct      REAL NOT NULL CHECK (truck_pct BETWEEN 0 AND 100),
    data_source    TEXT NOT NULL,
    data_classification TEXT NOT NULL CHECK (data_classification IN
        ('Official public data','Derived public data','Synthetic engineering data','Conceptual proposed infrastructure'))
);

CREATE TABLE highway_segments (
    segment_id      TEXT PRIMARY KEY,                -- for example S1-EB
    section_id      TEXT NOT NULL REFERENCES corridor_sections,
    direction       TEXT NOT NULL CHECK (direction IN ('Eastbound','Westbound')),
    start_latitude  REAL CHECK (start_latitude BETWEEN 41 AND 57),
    start_longitude REAL CHECK (start_longitude BETWEEN -96 AND -74),
    end_latitude    REAL CHECK (end_latitude BETWEEN 41 AND 57),
    end_longitude   REAL CHECK (end_longitude BETWEEN -96 AND -74),
    UNIQUE (section_id, direction)
);

CREATE TABLE traffic_events (
    event_id          INTEGER PRIMARY KEY,
    source_feed       TEXT NOT NULL CHECK (source_feed IN ('events','construction')),
    external_event_id TEXT NOT NULL,
    section_id        TEXT REFERENCES corridor_sections,   -- NULL: outside, or not located
    segment_id        TEXT REFERENCES highway_segments,    -- NULL: direction also unknown
    location_method   TEXT NOT NULL CHECK (location_method IN ('coordinates','description','none')),
    roadway           TEXT,
    direction         TEXT,
    event_type        TEXT,
    event_subtype     TEXT,
    description       TEXT,
    severity          TEXT,
    lanes_affected    TEXT,
    is_full_closure   INTEGER CHECK (is_full_closure IN (0,1)),
    latitude          REAL,
    longitude         REAL,
    reported_utc      TEXT,                                -- when 511 says it was reported
    start_utc         TEXT,                                -- when 511 says it started
    planned_end_utc   TEXT,
    last_updated_utc  TEXT,
    first_seen_utc    TEXT NOT NULL,                       -- first poll that showed it
    last_seen_utc     TEXT NOT NULL,                       -- last poll that showed it
    first_missing_utc TEXT,                                -- NULL while active
    event_status      TEXT NOT NULL CHECK (event_status IN ('active','ended')),
    data_classification TEXT NOT NULL CHECK (data_classification IN ('Official public data','Synthetic engineering data')),
    UNIQUE (source_feed, external_event_id),
    CHECK ((event_status = 'ended') = (first_missing_utc IS NOT NULL))
);

CREATE TABLE event_snapshots (
    snapshot_id   INTEGER PRIMARY KEY,
    event_id      INTEGER NOT NULL REFERENCES traffic_events ON DELETE CASCADE,
    seen_utc      TEXT NOT NULL,
    change_type   TEXT NOT NULL CHECK (change_type IN ('new','changed','reopened','ended')),
    changed_fields TEXT,                                   -- comma-separated, for 'changed'
    raw_json      TEXT,                                    -- NULL for 'ended'

    UNIQUE (event_id, seen_utc)
);

CREATE TABLE traffic_measurements (
    measurement_id INTEGER PRIMARY KEY,
    segment_id     TEXT NOT NULL REFERENCES highway_segments,
    timestamp_utc  TEXT NOT NULL,
    average_speed_kmh REAL NOT NULL CHECK (average_speed_kmh > 0 AND average_speed_kmh < 200),
    volume_vph     REAL NOT NULL CHECK (volume_vph >= 0),
    occupancy_pct  REAL NOT NULL CHECK (occupancy_pct BETWEEN 0 AND 100),
    data_classification TEXT NOT NULL CHECK (data_classification = 'Synthetic engineering data')
);

-- Real cameras: published fields only. No condition, cost or maintenance columns, on purpose.
CREATE TABLE public_cameras (
    camera_id  INTEGER PRIMARY KEY,
    source     TEXT, roadway TEXT, direction TEXT, location TEXT,
    latitude   REAL, longitude REAL,
    data_classification TEXT NOT NULL CHECK (data_classification IN ('Official public data','Synthetic engineering data'))
);

CREATE TABLE infrastructure_assets (
    asset_id         TEXT PRIMARY KEY,
    parent_asset_id  TEXT REFERENCES infrastructure_assets,
    section_id       TEXT NOT NULL REFERENCES corridor_sections,
    direction        TEXT NOT NULL,
    lhrs_offset_km   REAL NOT NULL CHECK (lhrs_offset_km >= 0),  -- km west of the section base point
    asset_type       TEXT NOT NULL,
    asset_name       TEXT NOT NULL,
    install_year     INTEGER NOT NULL CHECK (install_year BETWEEN 1990 AND 2100),
    service_life_years INTEGER NOT NULL CHECK (service_life_years > 0),
    length_km        REAL CHECK (length_km > 0),           -- cable routes only
    operational_status TEXT NOT NULL,
    criticality      INTEGER NOT NULL CHECK (criticality BETWEEN 1 AND 5),
    replacement_cost REAL NOT NULL CHECK (replacement_cost >= 0),
    data_classification TEXT NOT NULL CHECK (data_classification = 'Conceptual proposed infrastructure'),
    CHECK (parent_asset_id IS NULL OR parent_asset_id <> asset_id)
);

CREATE TABLE asset_inspections (
    inspection_id   INTEGER PRIMARY KEY,
    asset_id        TEXT NOT NULL REFERENCES infrastructure_assets,
    inspection_date TEXT NOT NULL,
    condition_score INTEGER NOT NULL CHECK (condition_score BETWEEN 1 AND 5),
    finding TEXT, recommended_action TEXT,
    data_classification TEXT NOT NULL CHECK (data_classification = 'Synthetic engineering data'),
    UNIQUE (asset_id, inspection_date)
);

CREATE TABLE maintenance_records (
    maintenance_id   INTEGER PRIMARY KEY,
    asset_id         TEXT NOT NULL REFERENCES infrastructure_assets,
    maintenance_type TEXT NOT NULL,
    scheduled_date   TEXT NOT NULL,
    completion_date  TEXT,
    estimated_cost   REAL CHECK (estimated_cost >= 0),
    actual_cost      REAL CHECK (actual_cost >= 0),
    description      TEXT,
    data_classification TEXT NOT NULL CHECK (data_classification = 'Synthetic engineering data')
);

CREATE TABLE technology_options (
    technology_id TEXT PRIMARY KEY,
    category      TEXT NOT NULL,
    name          TEXT NOT NULL,
    capital_cost_low REAL, capital_cost_high REAL, annual_cost REAL,
    UNIQUE (category, name)
);

CREATE TABLE technology_scores (
    technology_id TEXT NOT NULL REFERENCES technology_options,
    criterion     TEXT NOT NULL,
    score         INTEGER NOT NULL CHECK (score BETWEEN 1 AND 5),
    evidence      TEXT NOT NULL,
    PRIMARY KEY (technology_id, criterion)
);

CREATE TABLE alerts (
    alert_id     INTEGER PRIMARY KEY,
    created_utc  TEXT NOT NULL,
    category     TEXT NOT NULL,
    severity     TEXT NOT NULL CHECK (severity IN ('High','Medium','Low')),
    section_id   TEXT REFERENCES corridor_sections,
    asset_id     TEXT REFERENCES infrastructure_assets,
    trigger_text TEXT NOT NULL,
    review_action TEXT NOT NULL,
    data_classification TEXT NOT NULL,
    CHECK (section_id IS NOT NULL OR asset_id IS NOT NULL)
);

CREATE TABLE ingestion_logs (
    log_id        INTEGER PRIMARY KEY,
    poll_time_utc TEXT NOT NULL,
    endpoint      TEXT NOT NULL,
    status        TEXT NOT NULL CHECK (status IN ('saved','unchanged','empty','failed')),
    http_status   INTEGER,
    attempts      INTEGER,
    records_received INTEGER,
    record_count  INTEGER,                                 -- kept after the roadway filter
    error_message TEXT
);

-- Events placed in the corridor, with a readable duration so far.
CREATE VIEW corridor_events AS
SELECT e.*, c.section_name,
       ROUND((julianday(COALESCE(e.first_missing_utc, e.last_seen_utc)) - julianday(e.first_seen_utc)) * 1440)
           AS observed_minutes
FROM traffic_events e JOIN corridor_sections c USING (section_id);
