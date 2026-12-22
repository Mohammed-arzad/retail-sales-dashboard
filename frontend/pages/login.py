import streamlit as st

from components import auth_ui, session
from components.api import Api, ApiError


def render() -> None:
    st.markdown('<div class="auth-title">Welcome back 👋</div><div class="auth-sub">Sign in to your Arzadzz account.</div>',
                unsafe_allow_html=True)
    auth_ui.flash()
    with st.form("login_form", clear_on_submit=False):
        email = st.text_input("Email", placeholder="you@company.com", autocomplete="email")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        remember = st.checkbox("Keep me signed in on this browser (7 days)")
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
    if submitted:
        if not email.strip() or not password:
            st.error("Enter your e-mail and password.")
        else:
            try:
                resp = Api().login(email.strip(), password, remember)
            except ApiError as e:
                st.error(str(e))
            else:
                session.set_login(resp, remember)
                st.rerun()  # -> the dashboard
    c1, c2 = st.columns(2)
    if c1.button("Forgot password?", type="tertiary"):
        auth_ui.switch("forgot")
    if c2.button("Create an account", type="tertiary"):
        auth_ui.switch("register")
