"""ACORA entry point. Run: streamlit run main.py"""
import os
import time

import streamlit as st

from backend import auth
from backend.ai_engine import check_connection
from database.database import init_db, session_scope
from database.models import User
from frontend import audit_log, dashboard, inbox, request_details
from frontend.components import inject_css

st.set_page_config(page_title="ACORA", page_icon="🧾", layout="wide")
inject_css()
init_db()

PAGES = ["Dashboard", "Inbox", "Request details", "Audit log"]
SESSION_SECONDS = int(float(os.getenv("ACORA_SESSION_MINUTES", "60")) * 60)
DEMO_MODE = os.getenv("ACORA_DEMO_MODE", "true").lower() == "true"
st.session_state.setdefault("nav", "Dashboard")


def logout(reason: str = "") -> None:
    uid = st.session_state.pop("auth_user_id", None)
    if uid:
        with session_scope() as s:
            u = s.get(User, uid)
            if u is not None:
                auth.log_logout(s, u)
    for key in ("auth_seen", "selected_request", "csv_export", "_uid"):
        st.session_state.pop(key, None)
    if reason:
        st.session_state["login_notice"] = reason


def login_page() -> None:
    st.markdown('<div class="acora-brand" style="color:#0B1F3A !important;font-size:2.4rem">ACORA</div>'
                '<div class="muted">Accounting document verification · accountants only</div>', unsafe_allow_html=True)
    if "login_notice" in st.session_state:
        st.info(st.session_state.pop("login_notice"))
    _, mid, _ = st.columns([1, 1.2, 1])
    with mid, st.form("login"):
        st.subheader("Sign in")
        username = st.text_input("Username", autocomplete="username")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        if st.form_submit_button("Sign in", type="primary"):
            try:
                with session_scope() as s:
                    user = auth.authenticate(s, username, password)
                    uid = user.id
            except auth.AuthError as e:
                st.error(str(e))
            else:
                st.session_state["auth_user_id"] = uid
                st.session_state["auth_seen"] = time.time()
                st.rerun()
        if DEMO_MODE:
            st.caption(f"Demo mode · users: amira (firm Atlas), sami (firm Horizon) · password: {auth.DEMO_PASSWORD}")


uid = st.session_state.get("auth_user_id")
if uid is None:
    login_page()
    st.stop()
seen = st.session_state.get("auth_seen")
if seen is not None and time.time() - seen > SESSION_SECONDS:     # idle session expiry
    logout("Your session expired. Please sign in again.")
    st.rerun()
st.session_state["auth_seen"] = time.time()

with session_scope() as s:
    user = s.get(User, uid)
    if user is None:                                                # user deleted while signed in
        logout("Your account no longer exists.")
        st.rerun()
    _ = user.firm
    display = (user.name, user.role, user.firm.name)

with st.sidebar:
    st.markdown('<div class="acora-brand">ACORA</div><div class="acora-tag">Accounting document verification</div>',
                unsafe_allow_html=True)
    st.markdown(f"**{display[0]}**  \n{display[1].capitalize()} · {display[2]}")
    st.radio("Navigation", PAGES, key="nav")
    st.divider()
    with st.expander("Change password"):
        with st.form("chgpw", clear_on_submit=True):
            old = st.text_input("Current password", type="password")
            new = st.text_input("New password (10+ characters)", type="password")
            if st.form_submit_button("Change"):
                try:
                    with session_scope() as s:
                        auth.change_password(s, s.get(User, uid), old, new)
                    st.success("Password changed.")
                except auth.AuthError as e:
                    st.error(str(e))
    if st.button("Test Claude connection"):
        with st.spinner("Contacting Claude..."):
            r = check_connection()
        (st.success if r.ok else st.error)(r.message)
    if st.button("Log out"):
        logout()
        st.rerun()
    st.caption("Fictitious data only")

with session_scope() as s:
    user = s.get(User, uid)
    _ = user.firm
    if st.session_state.get("_uid") != uid:
        st.session_state["_uid"] = uid
        st.session_state.pop("selected_request", None)
    page = st.session_state["nav"]
    {"Dashboard": dashboard.render, "Inbox": inbox.render, "Request details": request_details.render,
     "Audit log": audit_log.render}[page](user)
