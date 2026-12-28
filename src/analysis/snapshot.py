"""Make a consistent, read-only copy of the collected data for analysis.

The live collector keeps writing to data/raw and database/highway401.db. Analysis never
touches either. It copies the raw files to a temporary folder, ignores a log line that
may be half-written, and builds its own database: database/analysis_snapshot.db.
"""

from __future__ import annotations

import csv
import shutil
import tempfile
from pathlib import Path

from src.ingestion.storage import COLUMNS, RawStore

VALID_STATUS = {"saved", "unchanged", "empty", "failed"}


def portable(relative: str) -> str:
    """Use forward slashes, so a log written or zipped on Windows also reads on other systems."""
    return "/".join(part for part in (relative or "").replace("\\", "/").split("/") if part)


def copy_raw(raw_dir: Path) -> tuple[RawStore, Path, int]:
    """Copy the poll log and raw files. Return the copy, its folder and rows dropped."""
    folder = Path(tempfile.mkdtemp(prefix="its_snapshot_"))
    target = folder / "raw"
    target.mkdir()
    dropped = 0
    source_log = raw_dir / "poll_log.csv"
    if source_log.exists():
        text = source_log.read_text(encoding="utf-8")  # one read, so the copy is consistent
        rows = list(csv.DictReader(text.splitlines()))
        for r in rows:
            r["file"] = portable(r.get("file") or "")
        good = [r for r in rows if r.get("status") in VALID_STATUS and r.get("poll_time_utc")
                and (r["status"] == "failed" or (r.get("file") and (raw_dir / r["file"]).exists()))]
        dropped = len(rows) - len(good)
        for row in good:
            if row["file"] and not (target / row["file"]).exists():
                (target / row["file"]).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(raw_dir / row["file"], target / row["file"])
        with open(target / "poll_log.csv", "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(good)
    return RawStore(target), folder, dropped
