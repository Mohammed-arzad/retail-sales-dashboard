"""CSS loading. Styles live in frontend/assets/*.css."""
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def inject(name: str) -> None:
    css = (ASSETS / f"{name}.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
