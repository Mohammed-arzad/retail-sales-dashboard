"""Where the dashboard gets its sales data.

DATA_SOURCE=api   -> always the FastAPI backend (PostgreSQL)           [default]
DATA_SOURCE=csv   -> the local CSV (data/data.csv), no backend needed for data
DATA_SOURCE=auto  -> backend first, CSV as a fallback if the database is empty
"""
import os
import zipfile
from pathlib import Path

import pandas as pd
import streamlit as st

from .api import Api, ApiError

ROOT = Path(__file__).resolve().parents[2]
CSV_CANDIDATES = [ROOT / "data" / "data.csv", ROOT / "data" / "data.zip", ROOT / "data.csv"]


def _read_csv(path: Path) -> pd.DataFrame:
    if str(path).lower().endswith(".zip"):
        with zipfile.ZipFile(path) as zf:
            name = [n for n in zf.namelist() if n.lower().endswith(".csv")][0]
            with zf.open(name) as f:
                return pd.read_csv(f, encoding="latin1")
    return pd.read_csv(path, encoding="latin1")


def _csv_path() -> Path | None:
    return next((p for p in CSV_CANDIDATES if p.exists()), None)


@st.cache_resource(ttl=600, show_spinner="Loading sales data…")
def _from_api(role: str, user_id: int, _token: str) -> pd.DataFrame:
    # cached per user (customers receive pseudonymised ids); `_token` is excluded from the cache key
    return Api(_token).dataset()


@st.cache_resource(show_spinner="Loading sales data…")
def _from_csv(path: str) -> pd.DataFrame:
    return _read_csv(Path(path))


def load(user: dict, token: str) -> pd.DataFrame:
    mode = os.getenv("DATA_SOURCE", "api").lower()
    if mode != "csv":
        try:
            df = _from_api(user["role"], user["id"], token)
            if len(df):
                return df
        except ApiError as e:
            if e.status == 401 or mode == "api":
                raise
        if mode == "api":
            st.info("The database has no sales data yet. Import it with "
                    "`python -m backend.scripts.import_dataset data/data.csv`.")
            st.stop()
    path = _csv_path()
    if path is None:
        st.error("No sales data found. Import the CSV into PostgreSQL or place it at data/data.csv.")
        st.stop()
    return _from_csv(str(path))
