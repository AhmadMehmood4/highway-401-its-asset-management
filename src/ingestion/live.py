"""Rebuild the live SQLite database from the saved polls.

    python -m src.ingestion.live

The collector also runs this automatically. The file is built under a temporary
name and then swapped in, so a half-built database is never left behind.
"""

from __future__ import annotations

import os
from pathlib import Path

from src.config import load_settings
from src.database import add_indexes, create_database
from src.ingestion.loader import replay
from src.ingestion.locate import load_interchanges
from src.ingestion.storage import RawStore


def refresh_database(store: RawStore, target: Path) -> str:
    """Build the database and return a one-line summary."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.stem + "_building.db")
    db = create_database(temporary)
    counts = replay(db, store, load_interchanges(), "Official public data")
    add_indexes(db)
    corridor = db.execute("SELECT COUNT(*) FROM traffic_events WHERE section_id IS NOT NULL").fetchone()[0]
    total = db.execute("SELECT COUNT(*) FROM traffic_events").fetchone()[0]
    db.close()
    os.replace(temporary, target)  # fails if another program has the file open
    return f"{counts['polls']} good polls, {total} Highway 401 events, {corridor} in the corridor"


def main() -> None:
    settings = load_settings()
    print(refresh_database(RawStore(settings.raw_dir), settings.live_database))


if __name__ == "__main__":
    main()
