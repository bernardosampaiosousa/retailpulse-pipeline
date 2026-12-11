# RetailPulse

RetailPulse is a Python project for turning retail CSV exports into a small SQLite database and monthly sales reports.

I made it to practice the less glamorous part of data work: cleaning up inconsistent input, keeping reimports predictable, and making sure refunds don't inflate revenue. The included data is fictional, so you can run everything locally.

## Try it with the sample data

Python 3.11+ is required. You don't need Docker or an external database.

On Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m retailpulse demo
```

On macOS/Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m retailpulse demo
```

The demo writes four files to `output/demo/`:

| File | What it's for |
| --- | --- |
| `retailpulse.sqlite` | Cleaned transactions you can query with SQL |
| `rejected_rows.csv` | Row numbers and reasons for rejected records |
| `monthly_kpis.csv` | Revenue, refunds, orders, units, and average order value |
| `anomalies.csv` | Explainable flags for monthly metrics requiring review |

The demo dataset is bundled in the Python package, so the command also works after a normal wheel installation outside the source checkout.

Run the demo twice. On the second run, the same transactions are reported as unchanged rather than inserted again.

The original KPI and rejection examples are also checked into [`examples/`](examples/), so you can inspect the output without installing Python.

## Optional dashboard

There is a small Streamlit dashboard in [`dashboard.py`](dashboard.py). It reads the checked-in monthly report, so anyone can reproduce the charts without a database or a separate website.

```bash
python -m pip install -e '.[dashboard]'
streamlit run dashboard.py
```

It has country filters, sales totals, a monthly net-revenue chart, review flags, and the report table. The paid-order group count sums distinct orders within each month and country; it is not a global distinct order count. The previous externally hosted dashboard isn't required to run this version.

## What the pipeline does

1. Reads a CSV and checks the required columns.
2. Validates dates, IDs, country codes, quantities, statuses, and USD prices.
3. Stores accepted transactions in SQLite, keyed by `transaction_id`.
4. Saves rejected row numbers and explanations in a separate CSV.
5. Aggregates transactions in SQLite and uses Pandas to format monthly metrics by country.

`PAID` rows add to gross revenue; `REFUNDED` rows subtract from net revenue; `CANCELLED` rows don't affect revenue. Multiple paid lines on the same order count as one paid order for average order value.

The sample includes intentional data errors. From one clean run, the September Brazil summary is:

| Gross revenue | Refunds | Net revenue | Paid orders |
| ---: | ---: | ---: | ---: |
| $130.90 | $99.90 | $31.00 | 2 |

## Use another file

Your input needs these columns:

```text
transaction_id,order_id,customer_id,ordered_at,country,category,quantity,unit_price_usd,status
```

- `ordered_at` uses YYYY-MM-DD.
- `country` is a two-letter code.
- `quantity` must be between 1 and 1000.
- `unit_price_usd` must be positive with no fractional cents.
- `status` is PAID, REFUNDED, or CANCELLED.

Run the two steps separately:

```bash
python -m retailpulse ingest --input retailpulse/data/sample_sales.csv --db output/sales.sqlite --rejects output/rejected_rows.csv
python -m retailpulse report --db output/sales.sqlite --output output/monthly_kpis.csv
```

I used Python's `Decimal` to parse prices and store them as integer cents. This avoids rounding errors while saving data. The ingestion uses one SQLite writer transaction for the entire file, and an unexpected CSV format error rolls back every batch. Rows are validated in bounded groups of 500; the temporary disk-backed SQLite index detects duplicate IDs across groups. Existing records are fetched once per group and inserts/updates use executemany. The rejection report is written to a temporary file first, so a failed import doesn't overwrite the previous report.

## Repeatable runs and review flags

```bash
python -m retailpulse run --input retailpulse/data/sample_sales.csv --output-dir output/run
```

This command imports the file, writes the monthly report and creates `anomalies.csv`. It prints a JSON summary of import outcomes and flag counts. Reports are replaced individually only after their CSVs have been completely written; the database and multiple output files are not one atomic transaction. Input, database and output paths must be distinct, including existing symlinks and hard links. Use a dedicated output directory per dataset and avoid concurrent runs or changing path links during execution. Repeated imports update matching transaction IDs; absent transactions are not deleted.

Flags are deliberately simple and reproducible:

- Refunds at least 30% of gross paid sales.
- Refunds recorded in a month with zero gross paid sales.
- Gross sales declining at least 50% versus the immediately preceding month in the same country, when prior gross sales were at least $100.

A missing month is not assumed to have zero sales. These are review signals, not fraud findings, ML forecasts, or statistically calibrated alerts. Thresholds are documented heuristic choices, not learned from the small sample.

GitHub Actions regenerates reports from fictional data on pushes, pull requests, and a weekly schedule (Monday 06:00 UTC). The scheduled job publishes CSV artifacts, not changes to the repository or any external dataset. It becomes active when the workflow reaches the default branch; GitHub can delay or disable scheduled runs.

## Source and tests

- [`retailpulse/models.py`](retailpulse/models.py) validates a transaction.
- [`retailpulse/ingest.py`](retailpulse/ingest.py) handles CSV imports.
- [`retailpulse/database.py`](retailpulse/database.py) handles SQLite writes.
- [`retailpulse/report.py`](retailpulse/report.py) calculates monthly metrics.
- [`tests/`](tests/) covers validation, repeated imports, corrected records, and reports.

Run the tests with:

```bash
python -m pytest -q
```

GitHub Actions runs the tests and regenerates the sample report.

## Local ingestion benchmark

```bash
python -m retailpulse.benchmark --rows 100000 --output output/benchmark.json
```

This generates synthetic CSV rows in a fresh temporary directory, inserts them, reimports the same file, and verifies exact counts and report totals. It records elapsed seconds, rows/second and peak traced Python allocations for each phase. The memory measurement excludes SQLite's native allocations and OS caches; tracing itself affects elapsed time. Results are not production capacity estimates or a before/after speedup claim.

CI runs the same benchmark and uploads its measured JSON report.

## What isn't covered

Reporting aggregates in SQLite before loading monthly groups into Pandas. Import uses a bounded Python batch and a temporary SQLite duplicate index configured for file storage. SQLite still uses page caches, and a large import needs disk space for the temporary index, database and rollback journal. The full-file writer transaction can block other writers. This is not a distributed or unbounded streaming system. It has no versioned schema migrations or production orchestration, and the scheduled workflow uses only synthetic sample data.

The sample dashboard uses committed output rather than live sales data. To refresh it, run the pipeline and update `examples/monthly_kpis.csv`.

MIT license.
