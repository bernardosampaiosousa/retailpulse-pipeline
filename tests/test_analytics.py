import json
from pathlib import Path

import pandas as pd

from retailpulse.anomalies import FLAG_COLUMNS, detect_anomalies
from retailpulse.cli import main


ROOT = Path(__file__).resolve().parent.parent


def test_review_rules_and_month_gaps():
    report = pd.DataFrame([
        ("2026-01", "BR", 200, 60),
        ("2026-02", "BR", 100, 0),
        ("2026-04", "BR", 0, 10),
        ("2026-01", "US", 50, 0),
        ("2026-02", "US", 1, 0),
    ], columns=["month", "country", "gross_revenue_usd", "refunded_usd"])
    flags = detect_anomalies(report)
    assert flags["rule"].tolist() == [
        "high_refund_ratio", "gross_sales_decline", "refunds_without_paid_sales"
    ]
    assert flags["month"].tolist() == ["2026-01", "2026-02", "2026-04"]
    assert flags["country"].tolist() == ["BR", "BR", "BR"]
    assert list(detect_anomalies(report.iloc[:0]).columns) == FLAG_COLUMNS


def test_demo_matches_original_report_and_reimports(tmp_path, capsys):
    output = tmp_path / "demo"
    args = ["run", "--input", str(ROOT / "retailpulse" / "data" / "sample_sales.csv"),
            "--output-dir", str(output)]
    assert main(args) == 0
    first = json.loads(capsys.readouterr().out.splitlines()[0])
    assert first["ingestion"]["inserted"] > 0
    assert first["anomaly_flags"] > 0
    actual = pd.read_csv(output / "monthly_kpis.csv")
    expected = pd.read_csv(ROOT / "examples" / "monthly_kpis.csv")
    pd.testing.assert_frame_equal(actual, expected)
    flags = (output / "anomalies.csv").read_bytes()
    assert main(args) == 0
    second = json.loads(capsys.readouterr().out.splitlines()[0])
    assert second["ingestion"]["inserted"] == 0
    assert second["ingestion"]["updated"] == 0
    assert second["ingestion"]["unchanged"] == first["ingestion"]["inserted"]
    assert (output / "anomalies.csv").read_bytes() == flags
