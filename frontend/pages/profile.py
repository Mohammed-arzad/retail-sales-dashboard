"""User profile: personal details, security (password + sessions) and account deletion."""
import html
from datetime import datetime

import streamlit as st

from components import session
from components.api import ApiError


def _fmt(ts: str | None) -> str:
    if not ts:
        return "—"
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).strftime("%d %b %Y, %H:%M")


def render(user: dict) -> None:
    api = session.api()
    st.markdown(
        f'<div class="page-head"><h1>My profile</h1><p>Manage your personal details and account security.</p></div>',
        unsafe_allow_html=True)
    tab_profile, tab_security, tab_account = st.tabs(["Profile", "Security", "Account"])

    with tab_profile:
        left, right = st.columns([1, 2])
        initials = "".join(w[0] for w in user["full_name"].split()[:2]).upper() or "U"
        left.markdown(
            f'<div class="ins" style="text-align:center"><div class="avatar" style="width:84px;height:84px;font-size:2rem;'
            f'margin:0 auto 12px auto;border-radius:50%;background:linear-gradient(135deg,#3B6BE8,#A3CF3B);color:#fff;'
            f'display:flex;align-items:center;justify-content:center;font-weight:600">{html.escape(initials)}</div>'
            f'<h4 style="margin-bottom:4px">{html.escape(user["full_name"])}</h4>'
            f'<p>{html.escape(user["email"])}</p><span class="role-badge {html.escape(user["role"])}">'
            f'{html.escape(user["role"].title())}</span></div>', unsafe_allow_html=True)
        with right.form("profile_form"):
            name = st.text_input("Full name", value=user["full_name"], max_chars=100)
            email = st.text_input("Email", value=user["email"], max_chars=255)
            if st.form_submit_button("Save changes", type="primary"):
                payload = {}
                if name.strip() != user["full_name"]:
                    payload["full_name"] = name.strip()
                if email.strip().lower() != user["email"]:
                    payload["email"] = email.strip()
                if not payload:
                    st.info("Nothing to update.")
                else:
                    try:
                        st.session_state["user"] = session.call(api.patch, "/users/me", payload)
                        st.session_state["flash_profile"] = "Profile updated."
                        st.rerun()
                    except ApiError as e:
                        st.error(str(e))
        if msg := st.session_state.pop("flash_profile", None):
            right.success(msg)

    with tab_security:
        st.markdown("##### Change password")
        with st.form("pw_form", clear_on_submit=True):
            cur = st.text_input("Current password", type="password", autocomplete="current-password")
            new = st.text_input("New password", type="password", autocomplete="new-password",
                                help="At least 8 characters with upper-case, lower-case and a number.")
            new2 = st.text_input("Confirm new password", type="password", autocomplete="new-password")
            if st.form_submit_button("Update password", type="primary"):
                if new != new2:
                    st.error("The new passwords do not match.")
                else:
                    try:
                        session.call(api.change_password, cur, new)
                        st.success("Password changed. Your other devices have been signed out.")
                    except ApiError as e:
                        st.error(str(e))

        st.markdown("##### Active sessions")
        try:
            sessions = session.call(api.get, "/auth/sessions")
        except ApiError as e:
            st.error(str(e))
            sessions = []
        for s in sessions:
            c1, c2, c3 = st.columns([5, 2.2, 1.4], vertical_alignment="center")
            device = (s.get("user_agent") or "Unknown device")[:70]
            c1.markdown(f"**{html.escape(device)}**" + ("  \n:green[This device]" if s["current"] else "")
                        + f"  \n<small>IP {html.escape(s.get('ip_address') or '—')} · signed in {_fmt(s['created_at'])}</small>",
                        unsafe_allow_html=True)
            c2.caption(f"Expires {_fmt(s['expires_at'])}")
            if not s["current"] and c3.button("Revoke", key=f"rev_{s['id']}"):
                try:
                    session.call(api.delete, f"/auth/sessions/{s['id']}")
                    st.rerun()
                except ApiError as e:
                    st.error(str(e))
        if st.button("Sign out of all devices", icon=":material/logout:"):
            session.call(api.post, "/auth/logout-all")
            session.expire_local("Signed out of all devices.")
            st.rerun()

    with tab_account:
        st.markdown(
            f'<div class="ins"><h4>Account details</h4><p><b>Role:</b> {html.escape(user["role"].title())}</p>'
            f'<p><b>Member since:</b> {_fmt(user.get("created_at"))}</p>'
            f'<p><b>Last sign-in:</b> {_fmt(user.get("last_login_at"))}</p></div>', unsafe_allow_html=True)
        st.write("")
        with st.expander("Danger zone: delete my account"):
            st.warning("This permanently deletes your account and signs you out. It cannot be undone.")
            pw = st.text_input("Confirm with your password", type="password", key="del_pw")
            sure = st.checkbox("I understand this is permanent", key="del_sure")
            if st.button("Delete my account", type="primary", disabled=not (sure and pw)):
                try:
                    session.call(api.delete, "/users/me", {"password": pw})
                except ApiError as e:
                    st.error(str(e))
                else:
                    session.expire_local("Your account has been deleted.")
                    st.rerun()
