import re

import streamlit as st

from components import auth_ui, session
from components.api import Api, ApiError


def render() -> None:
    st.markdown('<div class="auth-title">Create your account</div>'
                '<div class="auth-sub">It takes less than a minute.</div>', unsafe_allow_html=True)
    with st.form("register_form"):
        name = st.text_input("Full name", placeholder="Jane Doe", autocomplete="name")
        email = st.text_input("Email", placeholder="you@company.com", autocomplete="email")
        pw = st.text_input("Password", type="password", autocomplete="new-password")
        st.markdown('<div class="pw-hint">At least 8 characters, with upper-case, lower-case and a number.</div>',
                    unsafe_allow_html=True)
        pw2 = st.text_input("Confirm password", type="password", autocomplete="new-password")
        submitted = st.form_submit_button("Create account", type="primary", width="stretch")
    if submitted:
        err = None
        if len(name.strip()) < 2:
            err = "Enter your full name."
        elif not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()):
            err = "Enter a valid e-mail address."
        elif pw != pw2:
            err = "The passwords do not match."
        if err:
            st.error(err)
        else:
            try:
                Api().register(email.strip(), name.strip(), pw)
                resp = Api().login(email.strip(), pw, False)  # sign the new user straight in
            except ApiError as e:
                st.error(str(e))
            else:
                session.set_login(resp, False)
                st.rerun()
    if st.button("Already have an account? Sign in", type="tertiary"):
        auth_ui.switch("login")
