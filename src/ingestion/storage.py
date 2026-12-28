"""Store raw responses and a log of every poll.

Raw files are never edited. The SQLite database (Phase 2) is built from them,
so the database can be deleted and rebuilt at any time.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# saved      new content was written to a file
# unchanged  the poll worked and the content matched the previous one
# empty      the poll worked but returned no records
# failed     the poll did not work, so it says nothing about the road
SUCCESS = {"saved", "unchanged"}


@dataclass
class PollRecord:
    """One row of poll_log.csv."""

    poll_time_utc: str
    endpoint: str
    status: str
    http_status: int | str
    attempts: int
    record_count: int | str        # records kept after the roadway filter
    records_received: int | str    # records the API returned
    sha256: str
    file: str
    error: str


COLUMNS = [field.name for field in fields(PollRecord)]


def to_iso(moment: datetime) -> str:
    """Format an aware datetime as UTC, for example 2026-12-17T18:05:00Z."""
    if moment.tzinfo is None:
        raise ValueError("timestamps must include a time zone")
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class RawStore:
    """Compressed raw files plus an append-only poll log."""

    def __init__(self, raw_dir: Path):
        self.raw_dir = raw_dir
        self.log_path = raw_dir / "poll_log.csv"
        raw_dir.mkdir(parents=True, exist_ok=True)
        if self.log_path.exists():
            with open(self.log_path, encoding="utf-8") as handle:
                header = handle.readline().strip().split(",")
            if header != COLUMNS:  # written by an older version: keep it aside
                self.log_path.rename(raw_dir / "poll_log_old_format.csv")
        self._latest: dict[str, tuple[str, str]] = {}
        for row in self.read_log():
            if row["sha256"]:
                self._latest[row["endpoint"]] = (row["sha256"], row["file"])

    def read_log(self) -> list[dict[str, str]]:
        """Return every poll so far, oldest first."""
        if not self.log_path.exists():
            return []
        with open(self.log_path, newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    def _append(self, record: PollRecord) -> None:
        is_new = not self.log_path.exists()
        with open(self.log_path, "a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            if is_new:
                writer.writeheader()
            writer.writerow(asdict(record))

    def save_success(
        self,
        endpoint: str,
        moment: datetime,
        records: list[dict[str, Any]],
        http_status: int,
        attempts: int,
        received: int | None = None,
        retention: str = "history",
    ) -> PollRecord:
        """Write the records unless they match the previous poll, then log the poll.

        received is the count before filtering. "empty" means the API itself returned
        nothing, which is suspicious. Nothing left after filtering is a normal result.
        """
        received = len(records) if received is None else received
        body = json.dumps(records, ensure_ascii=False, sort_keys=True).encode("utf-8")
        digest = hashlib.sha256(body).hexdigest()
        previous = self._latest.get(endpoint)

        if previous and previous[0] == digest and (self.raw_dir / previous[1]).exists():
            status, relative = "unchanged", previous[1]
        else:
            status = "saved"
            stamp = to_iso(moment).replace("-", "").replace(":", "")
            relative = (f"{endpoint}/latest.json.gz" if retention == "latest"
                        else f"{endpoint}/{to_iso(moment)[:10]}/{endpoint}_{stamp}.json.gz")
            target = self.raw_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            # Write to a temporary name first, so a power cut cannot leave half a file.
            temporary = target.with_suffix(".tmp")
            temporary.write_bytes(gzip.compress(body, mtime=0))
            os.replace(temporary, target)
        self._latest[endpoint] = (digest, relative)
        if received == 0:
            status = "empty"

        record = PollRecord(
            to_iso(moment), endpoint, status, http_status, attempts,
            len(records), received, digest, relative, "",
        )
        self._append(record)
        return record

    def save_failure(
        self,
        endpoint: str,
        moment: datetime,
        error: str,
        http_status: int | None,
        attempts: int,
    ) -> PollRecord:
        """Log a failed poll. Failures are data too: they mark gaps in the history."""
        record = PollRecord(
            to_iso(moment), endpoint, "failed", http_status or "", attempts,
            "", "", "", "", " ".join(error.split())[:300],
        )
        self._append(record)
        return record

    def load(self, relative: str) -> list[dict[str, Any]]:
        """Read one stored raw file."""
        with gzip.open(self.raw_dir / relative, "rt", encoding="utf-8") as handle:
            return json.load(handle)
