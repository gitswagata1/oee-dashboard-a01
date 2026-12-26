import csv
import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from csv_import import REQUIRED, load_uploaded_csv

ROOT = Path(__file__).resolve().parents[1]
ROW = {
    "date": "2026-01-02", "shift": "A", "machine": "M01", "mtype": "CNC",
    "hour": "8", "planned": "60", "run": "50", "ideal": "40",
    "aloss": "10", "ploss": "10", "qloss": "0", "total": "20",
    "ok": "19", "valid": "1",
}


def csv_bytes(*rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=REQUIRED)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def test_upload_metadata_and_excluded_rows():
    df, meta = load_uploaded_csv(csv_bytes(ROW, {**ROW, "valid": "0"}))
    assert len(df) == 1
    assert df.iloc[0]["machine"] == "M01"
    assert meta["n_raw"] == 2 and meta["n_kept_valid"] == 1
    assert meta["dq_error_total"] == 1
    assert meta["period_start"] == "2026-01-02"
    assert meta["method"] == {}


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("date", "not-a-date", "date"),
        ("machine", "", "machine"),
        ("planned", "0", "planned"),
        ("run", "61", "run"),
        ("ideal", "nan", "ideal"),
        ("total", "1.5", "total"),
        ("ok", "21", "ok"),
        ("hour", "24", "hour"),
        ("valid", "2", "valid"),
        ("valid", "0", "valid=1"),
        ("aloss", "-1", "aloss"),
    ],
)
def test_invalid_values(field, value, message):
    with pytest.raises(ValueError, match=message):
        load_uploaded_csv(csv_bytes({**ROW, field: value}))


def test_missing_columns_and_bad_files():
    with pytest.raises(ValueError, match="Missing required columns"):
        load_uploaded_csv(b"date,machine\n2026-01-02,M01\n")
    with pytest.raises(ValueError, match="Duplicate"):
        load_uploaded_csv(b"date,date\n1,2\n")
    with pytest.raises(ValueError, match="UTF-8"):
        load_uploaded_csv(b"\xff")
    with pytest.raises(ValueError, match="non-empty"):
        load_uploaded_csv(b"")


def test_dashboard_uses_uploaded_data():
    uploaded = SimpleNamespace(getvalue=lambda: csv_bytes(ROW))
    with patch("streamlit.delta_generator.DeltaGenerator.file_uploader", return_value=uploaded):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    assert "Uploaded production data" in app.title[0].value
    assert any("M01" in str(table.value) for table in app.dataframe)


def test_dashboard_defaults_to_bundled_data():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    assert "Cell A01" in app.title[0].value


def test_dashboard_rejects_invalid_upload():
    uploaded = SimpleNamespace(getvalue=lambda: b"date\n2026-01-02\n")
    with patch("streamlit.delta_generator.DeltaGenerator.file_uploader", return_value=uploaded):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not app.exception
    assert any("Missing required columns" in error.value for error in app.error)
