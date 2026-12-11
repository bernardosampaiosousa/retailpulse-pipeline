import os

import pytest

from retailpulse.cli import SAMPLE_CSV, main
from retailpulse.ingest import ingest_csv
from retailpulse.report import write_report


@pytest.mark.parametrize("collision", ["input_report", "input_db", "db_report"])
def test_ingest_rejects_colliding_paths_before_writing(tmp_path, collision):
    source = tmp_path / "sales.csv"
    original = SAMPLE_CSV.read_bytes()
    source.write_bytes(original)
    db = tmp_path / "sales.sqlite"
    rejects = tmp_path / "rejects.csv"
    if collision == "input_report":
        rejects = source
    elif collision == "input_db":
        db = source
    else:
        rejects = db
    with pytest.raises(ValueError, match="must be distinct"):
        ingest_csv(source, db, rejects)
    assert source.read_bytes() == original
    assert list(tmp_path.iterdir()) == [source]


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_ingest_rejects_existing_aliases(tmp_path, kind):
    source = tmp_path / "sales.csv"
    original = SAMPLE_CSV.read_bytes()
    source.write_bytes(original)
    alias = tmp_path / "alias.csv"
    try:
        if kind == "symlink":
            alias.symlink_to(source)
        else:
            os.link(source, alias)
    except OSError as exc:
        pytest.skip(f"File links unavailable: {exc}")
    db = tmp_path / "sales.sqlite"
    with pytest.raises(ValueError, match="must be distinct"):
        ingest_csv(source, db, alias)
    assert source.read_bytes() == alias.read_bytes() == original
    assert not db.exists()


def test_report_cannot_replace_database(tmp_path):
    db = tmp_path / "sales.sqlite"
    ingest_csv(SAMPLE_CSV, db, tmp_path / "rejects.csv")
    original = db.read_bytes()
    with pytest.raises(ValueError, match="must be distinct"):
        write_report(db, db)
    assert db.read_bytes() == original


@pytest.mark.parametrize("filename", ["monthly_kpis.csv", "anomalies.csv"])
def test_run_rejects_input_matching_a_later_output(tmp_path, filename):
    source = tmp_path / filename
    original = SAMPLE_CSV.read_bytes()
    source.write_bytes(original)
    with pytest.raises(ValueError, match="must be distinct"):
        main(["run", "--input", str(source), "--output-dir", str(tmp_path)])
    assert source.read_bytes() == original
    assert list(tmp_path.iterdir()) == [source]
