"""Create the SQLite database and load the reference sections."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from src.config import PROJECT_ROOT
from src.corridor import load_sections

SQL_DIR = PROJECT_ROOT / "database"


def connect(path: Path | str) -> sqlite3.Connection:
    """Open a database with foreign keys on. SQLite turns them off by default."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def create_database(path: Path | str) -> sqlite3.Connection:
    """Rebuild the database from scratch. Safe, because raw files are the master copy."""
    if path != ":memory:":
        Path(path).unlink(missing_ok=True)
    connection = connect(path)
    connection.executescript((SQL_DIR / "schema.sql").read_text(encoding="utf-8"))
    for order, item in enumerate(load_sections(), 1):
        connection.execute(
            "INSERT INTO corridor_sections VALUES (?,?,?,?,?,?,?,?,?,?)",
            (item.section_id, order, item.lhrs, item.name, item.length_km, item.aadt,
             item.winter_adt, item.truck_pct, "MTO Traffic Volumes 1988-2024 CSV", "Official public data"))
        for code, direction in (("EB", "Eastbound"), ("WB", "Westbound")):
            connection.execute(
                "INSERT INTO highway_segments (segment_id, section_id, direction) VALUES (?,?,?)",
                (f"{item.section_id}-{code}", item.section_id, direction))
    connection.commit()
    return connection


def add_indexes(connection: sqlite3.Connection) -> None:
    """Add indexes after bulk loading, which is faster than loading into them."""
    connection.executescript((SQL_DIR / "indexes.sql").read_text(encoding="utf-8"))
    connection.execute("ANALYZE")
