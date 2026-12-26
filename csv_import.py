"""Validate a pre-aggregated production CSV for the Streamlit dashboard."""

import csv
import io

import numpy as np
import pandas as pd

REQUIRED = (
    "date", "shift", "machine", "mtype", "hour", "planned", "run", "ideal",
    "aloss", "ploss", "qloss", "total", "ok", "valid",
)
NUMERIC = (
    "hour", "planned", "run", "ideal", "aloss", "ploss", "qloss",
    "total", "ok", "valid",
)
MAX_BYTES = 20 * 1024 * 1024


def load_uploaded_csv(data: bytes) -> tuple[pd.DataFrame, dict]:
    """Return valid rows and metadata derived only from this upload."""
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Choose a non-empty UTF-8 CSV of at most 20 MiB.")
    try:
        text = data.decode("utf-8-sig")
        header = next(csv.reader(io.StringIO(text)))
        if len(header) != len(set(header)):
            raise ValueError("Duplicate column names are not supported.")
        frame = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    except (UnicodeError, csv.Error, StopIteration, pd.errors.ParserError,
            pd.errors.EmptyDataError) as exc:
        raise ValueError("The file must be a readable UTF-8 comma-separated CSV.") from exc
    missing = [c for c in REQUIRED if c not in frame.columns]
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))
    if frame.empty:
        raise ValueError("The CSV contains no production rows.")
    frame = frame.loc[:, list(REQUIRED)].copy()
    for column in ("shift", "machine", "mtype"):
        frame[column] = frame[column].str.strip()
        if frame[column].eq("").any():
            raise ValueError(f"Column '{column}' contains an empty value.")
    dates = pd.to_datetime(frame["date"], format="%Y-%m-%d", errors="coerce")
    if dates.isna().any():
        raise ValueError("Column 'date' must contain dates in YYYY-MM-DD format.")
    frame["date"] = dates
    for column in NUMERIC:
        values = pd.to_numeric(frame[column], errors="coerce")
        if not np.isfinite(values.to_numpy(dtype=float)).all() or (values < 0).any():
            raise ValueError(f"Column '{column}' must contain finite non-negative numbers.")
        frame[column] = values
    for column in ("hour", "total", "ok", "valid"):
        if (frame[column] % 1 != 0).any():
            raise ValueError(f"Column '{column}' must contain whole numbers.")
    if not frame["hour"].between(0, 23).all() or not frame["valid"].isin([0, 1]).all():
        raise ValueError("'hour' must be 0–23 and 'valid' must be 0 or 1.")
    valid = frame.loc[frame["valid"] == 1].copy()
    if valid.empty:
        raise ValueError("At least one row must have valid=1.")
    if (valid["planned"] <= 0).any() or (valid["run"] > valid["planned"]).any():
        raise ValueError("Valid rows require planned > 0 and run <= planned.")
    if (valid["ok"] > valid["total"]).any():
        raise ValueError("Valid rows require ok <= total.")
    start, end = valid["date"].min().date(), valid["date"].max().date()
    excluded = len(frame) - len(valid)
    errors = {"Rows marked valid=0": excluded} if excluded else {}
    meta = {
        "period_start": str(start), "period_end": str(end),
        "period_days": (end - start).days + 1,
        "connected": int(valid["machine"].nunique()), "n_raw": len(frame),
        "n_kept_valid": len(valid), "shift_min_threshold": 240,
        "dq_total": excluded, "dq_error_total": excluded, "dq_note_total": 0,
        "dq_summary": errors, "dq_errors": errors, "dq_notes": {},
        "dq_detail": [], "method": {},
    }
    return valid.reset_index(drop=True), meta
