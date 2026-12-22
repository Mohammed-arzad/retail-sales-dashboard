"""Shared layout for the logged-out screens (login / register / forgot / reset)."""
import streamlit as st

from . import styles
from .branding import logo_row


def shell():
    """Draws the brand panel on the left and returns a container for the form card on the right."""
    styles.inject("auth")
    left, right = st.columns([1.05, 1], gap="large")
    with left:
        st.markdown(
            f'<div class="auth-hero"><div>{logo_row(40)}</div><div><h1>Retail analytics that your whole team can trust.</h1>'
            '<p>Track revenue, orders, customers and products in one secure workspace.</p><ul>'
            '<li>Real-time sales dashboards and reports</li><li>Role-based access for admins and customers</li>'
            '<li>Secure sign-in with encrypted passwords</li></ul></div>'
            '<div class="auth-foot">© Arzadzz · Retail Sales Analytics</div></div>', unsafe_allow_html=True)
    card = right.container(key="auth_card")
    return card


def flash() -> None:
    msg = st.session_state.pop("flash", None)
    if msg:
        getattr(st, msg[0])(msg[1])


def switch(view: str) -> None:
    st.session_state["auth_view"] = view
    st.rerun()
