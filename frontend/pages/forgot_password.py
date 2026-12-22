import streamlit as st

from components import auth_ui
from components.api import Api, ApiError


def render_forgot() -> None:
    st.markdown('<div class="auth-title">Forgot your password?</div>'
                '<div class="auth-sub">Enter your e-mail and we\'ll send you a reset link.</div>', unsafe_allow_html=True)
    with st.form("forgot_form"):
        email = st.text_input("Email", placeholder="you@company.com", autocomplete="email")
        submitted = st.form_submit_button("Send reset link", type="primary", width="stretch")
    if submitted:
        if not email.strip():
            st.error("Enter your e-mail address.")
        else:
            try:
                st.session_state["forgot_result"] = Api().forgot_password(email.strip())
            except ApiError as e:
                st.error(str(e))
    # Shown on every rerun (a button inside `if submitted:` would disappear on its own click).
    if result := st.session_state.get("forgot_result"):
        st.success(result["message"])
        if result.get("dev_reset_token"):  # only when the backend runs with EXPOSE_RESET_TOKEN=true (development)
            st.info("Development mode: the reset token was filled in for you.")
            if st.button("Continue to reset password", type="primary"):
                st.session_state["reset_token"] = st.session_state.pop("forgot_result")["dev_reset_token"]
                auth_ui.switch("reset")
    if st.button("← Back to sign in", type="tertiary"):
        st.session_state.pop("forgot_result", None)
        auth_ui.switch("login")


def render_reset() -> None:
    st.markdown('<div class="auth-title">Choose a new password</div>'
                '<div class="auth-sub">Paste the token from your e-mail, or open the link we sent you.</div>',
                unsafe_allow_html=True)
    with st.form("reset_form"):
        token = st.text_input("Reset token", value=st.session_state.get("reset_token", ""), type="password")
        pw = st.text_input("New password", type="password", autocomplete="new-password")
        st.markdown('<div class="pw-hint">At least 8 characters, with upper-case, lower-case and a number.</div>',
                    unsafe_allow_html=True)
        pw2 = st.text_input("Confirm new password", type="password", autocomplete="new-password")
        submitted = st.form_submit_button("Update password", type="primary", width="stretch")
    if submitted:
        if not token.strip():
            st.error("Enter the reset token.")
        elif pw != pw2:
            st.error("The passwords do not match.")
        else:
            try:
                msg = Api().reset_password(token.strip(), pw)
            except ApiError as e:
                st.error(str(e))
            else:
                st.session_state.pop("reset_token", None)
                st.session_state["flash"] = ("success", msg["message"])
                st.query_params.clear()
                auth_ui.switch("login")
    if st.button("← Back to sign in", type="tertiary"):
        st.query_params.clear()
        auth_ui.switch("login")
