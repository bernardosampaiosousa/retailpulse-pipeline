"""Generate a bounded synthetic workload and verify ingestion and reimport."""

import argparse
import csv
from dataclasses import asdict
import json
from pathlib import Path
import platform
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from .ingest import IngestStats, ingest_csv
from .models import REQUIRED_COLUMNS
from .report import write_report


def generate_csv(path: Path, rows: int) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(REQUIRED_COLUMNS)
        for i in range(rows):
            writer.writerow([
                f"TX-{i}", f"ORDER-{i}", "CUSTOMER-1", "2026-01-01",
                "BR", "Books", 1, "10.25", "PAID",
            ])
        # A valid duplicate across batch boundaries and a malformed business value.
        writer.writerow(["TX-0", "ORDER-0", "CUSTOMER-1", "2026-01-01",
                         "BR", "Books", 1, "10.25", "PAID"])
        writer.writerow(["TX-invalid", "ORDER-invalid", "CUSTOMER-1", "2026-01-01",
                         "BR", "Books", 0, "10.25", "PAID"])


def measure(source, db, rejects, rows):
    tracemalloc.start()
    started = perf_counter()
    try:
        stats = ingest_csv(source, db, rejects)
        seconds = perf_counter() - started
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return stats, {
        "counts": asdict(stats),
        "elapsed_seconds": seconds,
        "source_rows_per_second": (rows + 2) / seconds,
        "peak_traced_python_bytes": peak,
    }


def run_benchmark(rows: int) -> dict:
    if not 1 <= rows <= 1_000_000:
        raise ValueError("rows must be between 1 and 1000000")
    with TemporaryDirectory(prefix="retailpulse-bench-") as folder:
        root = Path(folder)
        source, db, rejects = root / "sales.csv", root / "sales.sqlite", root / "rejects.csv"
        generate_csv(source, rows)
        first, insert_result = measure(source, db, rejects, rows)
        second, replay_result = measure(source, db, rejects, rows)
        if first != IngestStats(inserted=rows, rejected=2):
            raise RuntimeError(f"Unexpected first import counts: {first}")
        if second != IngestStats(unchanged=rows, rejected=2):
            raise RuntimeError(f"Unexpected reimport counts: {second}")
        conn = sqlite3.connect(db)
        try:
            stored, cents = conn.execute(
                "SELECT COUNT(*), SUM(quantity * unit_price_cents) FROM transactions"
            ).fetchone()
        finally:
            conn.close()
        if (stored, cents) != (rows, rows * 1025):
            raise RuntimeError("Persisted rows or integer-cent total differ from expected")
        report = write_report(db, root / "monthly.csv")
        if len(report) != 1 or int(report.iloc[0]["paid_orders"]) != rows:
            raise RuntimeError("Unexpected monthly report")
        if round(float(report.iloc[0]["net_revenue_usd"]) * 100) != cents:
            raise RuntimeError("Report total differs from the database")
        return {
            "synthetic_unique_rows": rows,
            "source_rows": rows + 2,
            "first_import": insert_result,
            "reimport": replay_result,
            "verified_rows": stored,
            "verified_revenue_cents": cents,
            "environment": {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
                            "machine": platform.machine()},
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=100000)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists; choose a new report")
    result = run_benchmark(args.rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
