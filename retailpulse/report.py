"""Monthly USD retail KPIs produced with Pandas from SQLite data."""

from pathlib import Path
import sqlite3
from contextlib import closing
from tempfile import NamedTemporaryFile

import pandas as pd

from .paths import require_distinct_paths


REPORT_COLUMNS = [
    "month", "country", "gross_revenue_usd", "refunded_usd", "net_revenue_usd",
    "paid_orders", "units_sold", "average_order_value_usd",
]


def monthly_kpis(connection: sqlite3.Connection) -> pd.DataFrame:
    """Groups sales and refunds by month and country to build the summary."""
    # Aggregate in SQLite first; Pandas only receives monthly country groups.
    summary = pd.read_sql_query(
        """SELECT substr(ordered_at, 1, 7) AS month, country,
            SUM(CASE WHEN status = 'PAID' THEN quantity * unit_price_cents ELSE 0 END) AS gross_cents,
            SUM(CASE WHEN status = 'REFUNDED' THEN quantity * unit_price_cents ELSE 0 END) AS refund_cents,
            COUNT(DISTINCT CASE WHEN status = 'PAID' THEN order_id END) AS paid_orders,
            SUM(CASE WHEN status = 'PAID' THEN quantity ELSE 0 END) AS units_sold
            FROM transactions GROUP BY month, country ORDER BY month, country""",
        connection,
    )
    if summary.empty:
        return pd.DataFrame(columns=REPORT_COLUMNS)
    summary["net_cents"] = summary["gross_cents"] - summary["refund_cents"]
    # Round to the nearest cent (half up), using integer math throughout.
    order_count = summary["paid_orders"].where(summary["paid_orders"] > 0, 1)
    summary["aov_cents"] = ((2 * summary["gross_cents"] + order_count) // (2 * order_count)).astype("int64")

    # Convert integer cents to decimal values only at the CSV presentation boundary.
    summary["gross_revenue_usd"] = (summary["gross_cents"] / 100).round(2)
    summary["refunded_usd"] = (summary["refund_cents"] / 100).round(2)
    summary["net_revenue_usd"] = (summary["net_cents"] / 100).round(2)
    summary["average_order_value_usd"] = (summary["aov_cents"] / 100).round(2)

    return summary[REPORT_COLUMNS].reset_index(drop=True)


def write_report(db_path: Path, output_path: Path) -> pd.DataFrame:
    """Exports those KPIs as CSV so they can be used without running Python."""
    require_distinct_paths(db_path, output_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found: {db_path}. Run ingest first.")
    with closing(sqlite3.connect(db_path)) as connection:
        frame = monthly_kpis(connection)
    write_csv_atomic(frame, output_path)
    return frame


def write_csv_atomic(frame: pd.DataFrame, output_path: Path) -> None:
    """Replace a report only after its complete CSV has been written."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                dir=output_path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            frame.to_csv(stream, index=False, float_format="%.2f")
        temporary.replace(output_path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
