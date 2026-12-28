"""Measure queries before and after indexing:  python -m src.benchmark"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from statistics import median

from src.config import PROJECT_ROOT
from src.database import add_indexes, create_database
from src.synthetic import generate_measurements

QUERIES = {
    "One segment, one day": (
        "SELECT AVG(average_speed_kmh) FROM traffic_measurements WHERE segment_id='S5-EB' "
        "AND timestamp_utc >= '2026-10-01' AND timestamp_utc < '2026-10-02'"),
    "Latest reading, one segment": (
        "SELECT * FROM traffic_measurements WHERE segment_id='S5-EB' "
        "ORDER BY timestamp_utc DESC LIMIT 1"),
    "Whole-table average": "SELECT AVG(average_speed_kmh) FROM traffic_measurements",
}


def measure(db, sql: str, repeats: int = 25) -> float:
    """Median time in milliseconds."""
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        db.execute(sql).fetchall()
        times.append((time.perf_counter() - start) * 1000)
    return median(times)


def main() -> None:
    path = PROJECT_ROOT / "database" / "benchmark.db"
    db = create_database(path)
    rows = generate_measurements(db, datetime(2026, 9, 1, 4, tzinfo=timezone.utc))
    before = {name: measure(db, sql) for name, sql in QUERIES.items()}
    add_indexes(db)
    print(f"{rows:,} rows, median of 25 runs\n{'Query':<30}{'Before ms':>11}{'After ms':>10}  Plan after")
    for name, sql in QUERIES.items():
        plan = db.execute("EXPLAIN QUERY PLAN " + sql).fetchone()[3]
        print(f"{name:<30}{before[name]:>11.3f}{measure(db, sql):>10.3f}  {plan[:60]}")
    db.close()
    path.unlink()


if __name__ == "__main__":
    main()
