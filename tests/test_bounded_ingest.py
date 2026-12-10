import csv

import pytest

from retailpulse.benchmark import generate_csv, run_benchmark
from retailpulse.database import BATCH_SIZE
from retailpulse.ingest import IngestStats, ingest_csv


def test_duplicate_across_batches_and_reimport(tmp_path):
    rows = BATCH_SIZE * 2 + 1
    source = tmp_path / "sales.csv"
    db = tmp_path / "sales.sqlite"
    rejects = tmp_path / "rejects.csv"
    generate_csv(source, rows)
    assert ingest_csv(source, db, rejects) == IngestStats(inserted=rows, rejected=2)
    with rejects.open(encoding="utf-8", newline="") as stream:
        errors = list(csv.DictReader(stream))
    assert errors[0]["row_number"] == str(rows + 2)
    assert "duplicate transaction_id" in errors[0]["reason"]
    assert ingest_csv(source, db, rejects) == IngestStats(unchanged=rows, rejected=2)


def test_rollback_after_a_flushed_batch(tmp_path):
    import sqlite3

    source = tmp_path / "sales.csv"
    db = tmp_path / "sales.sqlite"
    rejects = tmp_path / "rejects.csv"
    generate_csv(source, BATCH_SIZE + 1)
    with source.open("a", encoding="utf-8") as stream:
        stream.write("TX-extra,O1,C1,2026-01-01,BR,Books,1,1.00,PAID,EXTRA\n")
    rejects.write_text("previous report\n")
    with pytest.raises(ValueError, match="more values"):
        ingest_csv(source, db, rejects)
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0
    finally:
        conn.close()
    assert rejects.read_text() == "previous report\n"


def test_small_benchmark_checks_totals():
    result = run_benchmark(1000)
    assert result["verified_rows"] == 1000
    assert result["verified_revenue_cents"] == 1025000
    assert result["reimport"]["counts"]["unchanged"] == 1000
    assert result["first_import"]["peak_traced_python_bytes"] > 0
