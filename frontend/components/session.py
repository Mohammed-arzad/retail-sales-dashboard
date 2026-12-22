"""Login state for the Streamlit app.

* The JWT lives in `st.session_state` (server-side memory of this browser tab's session).
* With "Remember me", the token is also stored in a browser cookie so a page refresh keeps the user signed in.
  Logout revokes the token on the server AND clears the cookie.
"""
import time

import streamlit as st

from .api import Api, ApiError, AuthExpired

COOKIE = "arzadzz_token"
REVALIDATE_SECONDS = 60


def init() -> None:
    ss = st.session_state
    ss.setdefault("token", None)
    ss.setdefault("user", None)
    ss.setdefault("cookie_action", None)
    ss.setdefault("auth_view", "login")
    ss.setdefault("flash", None)
    if ss["token"] and ss["user"] and time.time() - ss.get("checked_at", 0) > REVALIDATE_SECONDS:
        # Re-check the token with the API so revoked sessions, deactivated users and role changes take effect quickly.
        try:
            ss["user"] = Api(ss["token"]).me()
            ss["checked_at"] = time.time()
        except AuthExpired:
            expire_local("Your session has expired. Please sign in again.")
        except ApiError:
            pass  # API temporarily unreachable: keep the current page, pages will show the error
    if ss["token"] is None and not ss.get("logged_out"):
        saved = st.context.cookies.get(COOKIE)  # cookie sent by the browser when the session started
        if saved:
            try:
                ss["user"] = Api(saved).me()
                ss["token"] = saved
                ss["checked_at"] = time.time()
            except ApiError:
                ss["cookie_action"] = ("clear",)  # stale/revoked token


def is_authenticated() -> bool:
    return bool(st.session_state.get("token") and st.session_state.get("user"))


def current_user() -> dict:
    return st.session_state["user"]


def api() -> Api:
    return Api(st.session_state.get("token"))


def set_login(token_response: dict, remember: bool) -> None:
    ss = st.session_state
    ss["token"], ss["user"] = token_response["access_token"], token_response["user"]
    ss["checked_at"] = time.time()
    ss["logged_out"] = False
    ss["cookie_action"] = ("set", token_response["access_token"], token_response["expires_in"]) if remember else None
    for k in list(ss.keys()):  # forget anything cached for a previous user
        if k.startswith(("f_", "nav", "w_")):
            del ss[k]


def logout(message: str | None = None) -> None:
    ss = st.session_state
    if ss.get("token"):
        try:
            Api(ss["token"]).logout()  # revoke the session on the server
        except ApiError:
            pass
    expire_local(message)


def expire_local(message: str | None = None) -> None:
    """Drop local state (used after logout or when the API says the token is no longer valid)."""
    ss = st.session_state
    for k in list(ss.keys()):
        del ss[k]
    ss["token"], ss["user"] = None, None
    ss["logged_out"] = True  # do not silently log back in from the (stale) browser cookie
    ss["cookie_action"] = ("clear",)
    ss["flash"] = ("info", message or "You have been signed out.")
    ss["auth_view"] = "login"


def refresh_user() -> None:
    st.session_state["user"] = api().me()


def apply_cookie_action() -> None:
    """Emit a tiny script (once) that sets/clears the remember-me cookie in the parent page."""
    action = st.session_state.get("cookie_action")
    if not action:
        return
    st.session_state["cookie_action"] = None
    if action[0] == "set":
        token, seconds = action[1], int(action[2])
        js = f"window.parent.document.cookie='{COOKIE}={token}; path=/; max-age={seconds}; SameSite=Strict';"
    else:
        js = f"window.parent.document.cookie='{COOKIE}=; path=/; max-age=0; SameSite=Strict';"
    with st.container(key="cookie_frame"):  # visually collapsed (see CSS); the script still runs
        page = f"<script>{js}</script>"
        if hasattr(st, "iframe"):  # newer Streamlit
            st.iframe(page, height=1)
        else:  # Streamlit < 1.5x
            import streamlit.components.v1 as components
            components.html(page, height=1)


def call(fn, *args, **kwargs):
    """Run an API call; if the token has expired/been revoked, sign out locally and go back to the login page."""
    try:
        return fn(*args, **kwargs)
    except AuthExpired:
        expire_local("Your session has expired. Please sign in again.")
        st.rerun()
