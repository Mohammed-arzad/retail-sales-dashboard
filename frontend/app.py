"""Arzadzz Retail Sales Analytics: Streamlit entry point.

Run from the project root:   streamlit run frontend/app.py

Signed-out visitors see the login / register / password-reset screens. After a successful login the user lands
on the Retail Sales Dashboard (frontend/pages/dashboard.py). Every page behind the login is protected.
"""
import os
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Arzadzz · Retail Sales Analytics", page_icon="📊", layout="wide")

# The frontend only needs two non-secret settings from .env (it never receives DB credentials or the JWT secret).
from dotenv import dotenv_values  # noqa: E402

for _k, _v in dotenv_values(Path(__file__).resolve().parents[1] / ".env").items():
    if _k in ("BACKEND_URL", "DATA_SOURCE") and _v:
        os.environ.setdefault(_k, _v)

from components import auth_ui, session  # noqa: E402
from components.api import AuthExpired  # noqa: E402
from pages import forgot_password, login, register  # noqa: E402


def auth_router() -> None:
    token = st.query_params.get("reset_token")  # link from the password-reset e-mail
    if token and st.session_state.get("auth_view") not in ("reset",):
        st.session_state["reset_token"] = token
        st.session_state["auth_view"] = "reset"
    with auth_ui.shell():
        views = {"login": login.render, "register": register.render, "forgot": forgot_password.render_forgot,
                 "reset": forgot_password.render_reset}
        views.get(st.session_state.get("auth_view", "login"), login.render)()


def main() -> None:
    session.init()
    if not session.is_authenticated():  # protected: nothing below is reachable without a valid session
        auth_router()
        session.apply_cookie_action()
        return
    from pages import dashboard  # imported lazily so signed-out users never load the analytics code
    try:
        dashboard.render(session.current_user(), st.session_state["token"])
    except AuthExpired:
        session.expire_local("Your session has expired. Please sign in again.")
        st.rerun()


# Using st.navigation (with a hidden menu) turns off Streamlit's automatic "pages/" menu: the app has its own sidebar.
st.navigation([st.Page(main, title="Arzadzz", default=True)], position="hidden").run()
