"""CSV ingestion with row-level rejection and idempotent persistence."""

import csv
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

from .database import BATCH_SIZE, database, save_batch
from .models import REQUIRED_COLUMNS, ValidationError, parse_transaction
from .paths import require_distinct_paths


@dataclass(frozen=True)
class IngestStats:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: int = 0


def ingest_csv(source: Path, db_path: Path, rejected_path: Path) -> IngestStats:
    """Loads valid sales into SQLite and records why other rows were rejected."""
    require_distinct_paths(source, db_path, rejected_path)
    rejected_path.parent.mkdir(parents=True, exist_ok=True)
    counts = {"inserted": 0, "updated": 0, "unchanged": 0, "rejected": 0}

    # Parse CSV and validate its header before opening a database transaction.
    with source.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ValueError("Input CSV must contain a header")
        missing = set(REQUIRED_COLUMNS) - set(reader.fieldnames)
        if missing:
            raise ValueError(f"CSV missing columns: {', '.join(sorted(missing))}")

        # Keep the previous rejection report if this import fails halfway through.
        temporary_report: Path | None = None
        try:
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="", dir=rejected_path.parent,
                prefix=f".{rejected_path.name}.", suffix=".tmp", delete=False,
            ) as reject_stream:
                temporary_report = Path(reject_stream.name)
                writer = csv.DictWriter(reject_stream, fieldnames=["row_number", "transaction_id", "reason"])
                writer.writeheader()
                with database(db_path) as conn:
                    # The temporary index can spill to disk instead of growing a Python set.
                    conn.execute("PRAGMA temp_store = FILE")
                    conn.execute("CREATE TEMP TABLE seen_ids (id TEXT PRIMARY KEY) WITHOUT ROWID")
                    conn.execute("PRAGMA temp.cache_size = -2048")
                    batch = []

                    def flush():
                        for key, value in save_batch(conn, batch).items():
                            counts[key] += value
                        batch.clear()

                    with conn:
                        # Keep the read/classify/write sequence under one writer transaction.
                        conn.execute("BEGIN IMMEDIATE")
                        for number, row in enumerate(reader, start=2):
                            if None in row:
                                raise ValueError(f"CSV row {number}: more values than header columns")
                            try:
                                transaction = parse_transaction(row)
                                cursor = conn.execute(
                                    "INSERT OR IGNORE INTO seen_ids (id) VALUES (?)",
                                    (transaction.transaction_id,),
                                )
                                if cursor.rowcount == 0:
                                    raise ValidationError("duplicate transaction_id in the same input file")
                            except ValidationError as exc:
                                counts["rejected"] += 1
                                writer.writerow({
                                    "row_number": number,
                                    "transaction_id": (row.get("transaction_id") or "")[:64],
                                    "reason": str(exc),
                                })
                                continue
                            batch.append(transaction)
                            if len(batch) == BATCH_SIZE:
                                flush()
                        flush()

            temporary_report.replace(rejected_path)
        finally:
            if temporary_report is not None:
                temporary_report.unlink(missing_ok=True)

    return IngestStats(**counts)
