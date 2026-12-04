"""Transparent review rules for monthly country-level KPIs."""

from decimal import Decimal

import pandas as pd


FLAG_COLUMNS = ["month", "country", "rule", "observed", "threshold"]
REFUND_RATIO = Decimal("0.30")
SALES_DROP = Decimal("0.50")
MIN_PRIOR_GROSS = Decimal("100")


def detect_anomalies(report: pd.DataFrame) -> pd.DataFrame:
    """Flag unusual refunds and consecutive-month declines in gross sales."""
    flags = []
    previous = {}

    def add(row, rule, observed, threshold):
        flags.append({
            "month": row.month,
            "country": row.country,
            "rule": rule,
            "observed": observed,
            "threshold": threshold,
        })

    for row in report.sort_values(["country", "month"]).itertuples(index=False):
        gross = Decimal(str(row.gross_revenue_usd))
        refunds = Decimal(str(row.refunded_usd))
        month = pd.Period(row.month, freq="M")

        if gross == 0 and refunds > 0:
            add(row, "refunds_without_paid_sales", f"${refunds:.2f}", "Gross sales = $0")
        elif gross > 0 and refunds / gross >= REFUND_RATIO:
            add(row, "high_refund_ratio", f"{refunds / gross:.1%}", ">= 30%")

        prior = previous.get(row.country)
        if prior is not None:
            prior_month, prior_gross = prior
            # Missing months are unknown, not zero. Avoid ratios on tiny baselines.
            if month == prior_month + 1 and prior_gross >= MIN_PRIOR_GROSS:
                drop = (prior_gross - gross) / prior_gross
                if drop >= SALES_DROP:
                    add(row, "gross_sales_decline", f"{drop:.1%}", ">= 50%; prior gross >= $100")

        previous[row.country] = (month, gross)

    return pd.DataFrame(flags, columns=FLAG_COLUMNS)
