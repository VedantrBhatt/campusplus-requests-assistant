"""Load the four CampusPlus workbooks (read-only) into pandas DataFrames.

Usage:
    from data import load_data, AS_OF
    data = load_data()          # dict: subscriptions, transactions, cancellations, complaints

Run `python data.py` to print shapes and columns and check the expected row counts.
"""
from pathlib import Path

import pandas as pd

# Demo "today": every computed date uses this, never the real clock.
AS_OF = pd.Timestamp("2026-10-31")

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent

FILES = {
    "subscriptions": "subscriptions.xlsx",
    "transactions": "transactions.xlsx",
    "cancellations": "cancellations.xlsx",
    "complaints": "complaints.xlsx",
}

EXPECTED_ROWS = {"subscriptions": 300, "transactions": 919, "cancellations": 119, "complaints": 60}

DATE_COLS = {
    "subscriptions": ["signup_date"],
    "transactions": ["transaction_date"],
    "cancellations": ["attempt_date", "effective_date"],
    "complaints": ["complaint_date"],
}

ID_COLS = {
    "subscriptions": ["customer_id"],
    "transactions": ["transaction_id", "customer_id"],
    "cancellations": ["cancellation_id", "customer_id"],
    "complaints": ["complaint_id", "customer_id", "related_transaction_id", "related_cancellation_id"],
}


def find_data_dir() -> Path:
    """Locate the folder holding the workbooks: campusplus-drive/, else app/data/, else search the project."""
    for candidate in (PROJECT_DIR / "campusplus-drive", APP_DIR / "data", APP_DIR):
        if (candidate / "subscriptions.xlsx").exists():
            return candidate
    for hit in PROJECT_DIR.rglob("subscriptions.xlsx"):
        if ".venv" not in hit.parts:
            return hit.parent
    raise FileNotFoundError(f"subscriptions.xlsx not found under {PROJECT_DIR}")


def _clean(name: str, df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in DATE_COLS[name]:
        df[col] = pd.to_datetime(df[col], errors="coerce")
    for col in ID_COLS[name]:
        # Strip whitespace on real strings; keep blanks as None.
        df[col] = df[col].map(lambda v: v.strip() if isinstance(v, str) else None)
        df[col] = df[col].map(lambda v: v if v else None)
    # Trim other text columns too (outcome, method, charge_type, etc.) so equality checks are reliable.
    text_cols = [c for c in df.columns if c not in ID_COLS[name] and c not in DATE_COLS[name]
                 and (df[c].dtype == object or pd.api.types.is_string_dtype(df[c]))]
    for col in text_cols:
        df[col] = df[col].map(lambda v: v.strip() if isinstance(v, str) else v)
    return df


def load_data_uncached(data_dir: Path | None = None) -> dict[str, pd.DataFrame]:
    """Read the first sheet of each workbook. Source files are never written to."""
    data_dir = Path(data_dir) if data_dir else find_data_dir()
    out = {}
    for name, fname in FILES.items():
        raw = pd.read_excel(data_dir / fname, sheet_name=0, engine="openpyxl")
        out[name] = _clean(name, raw)
    return out


load_data = load_data_uncached
try:
    import streamlit as st
    from streamlit.runtime import exists as _st_running

    if _st_running():  # cache only under `streamlit run`; plain `python tests.py` stays quiet
        load_data = st.cache_data(show_spinner="Loading CampusPlus records...")(load_data_uncached)
except ImportError:
    pass


def summary(data: dict[str, pd.DataFrame]) -> list[str]:
    """Human-readable shapes/columns plus a row-count check against EXPECTED_ROWS."""
    lines = []
    for name, df in data.items():
        exp = EXPECTED_ROWS[name]
        flag = "OK" if len(df) == exp else f"MISMATCH (expected {exp})"
        lines.append(f"{name}: {df.shape[0]} rows x {df.shape[1]} cols [{flag}]")
        lines.append(f"  columns: {', '.join(df.columns)}")
    return lines


if __name__ == "__main__":
    d = load_data_uncached()
    print(f"Data dir: {find_data_dir()}")
    print(f"AS_OF: {AS_OF.date()}")
    for line in summary(d):
        print(line)
    ok = all(len(d[n]) == EXPECTED_ROWS[n] for n in FILES)
    print("All row counts match 300/919/119/60." if ok else "Row count mismatch, see above.")
