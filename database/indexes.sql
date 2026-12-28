CREATE INDEX ix_measurements_segment_time ON traffic_measurements (segment_id, timestamp_utc);
CREATE INDEX ix_events_status_section ON traffic_events (event_status, section_id);
CREATE INDEX ix_events_start ON traffic_events (start_utc);
CREATE INDEX ix_inspections_asset_date ON asset_inspections (asset_id, inspection_date);
CREATE INDEX ix_maintenance_asset ON maintenance_records (asset_id);
