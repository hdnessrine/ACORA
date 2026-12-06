"""ACORA entry point. Run: streamlit run main.py"""
import os
import time
from pathlib import Path

import streamlit as st

from frontend.i18n import LANGS, t

from backend import auth
from backend.ai_engine import check_connection
from database.database import init_db, session_scope
from database.models import User
from frontend import assistant, audit_log, clients, dashboard, inbox, notify, reports, request_details
from frontend.components import brand_lockup, esc, inject_css, legend, md, user_card
from frontend.icons import LOGO_MARK_LIGHT, svg

st.session_state["lang"] = LANGS.get(st.session_state.get("lang_choice", "English"), "en")   # before any translated text
st.set_page_config(page_title="ACORA · Accounting document verification", page_icon=str(Path(__file__).parent / "frontend" / "assets" / "favicon.png"),
                   layout="wide", initial_sidebar_state="expanded")
inject_css()
init_db()

PAGES = ["Dashboard", "Inbox", "Client files", "Request details", "Audit log", "Reports", "Assistant"]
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
    for key in ("auth_seen", "selected_request", "csv_export", "_uid", "_toasts"):
        st.session_state.pop(key, None)
    if reason:
        st.session_state["login_notice"] = reason


def login_page() -> None:
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        md('<div style="height:2vh"></div>')
        md(f'<div class="loginpanel rise"><div class="brandrow">{LOGO_MARK_LIGHT}<div class="wm">ACORA</div></div>'
           '<h2>The accountant decides.<br>ACORA prepares the file.</h2>'
           '<div class="lead">Client documents arrive by email. ACORA reads them, extracts the figures with their source, '
           'checks the arithmetic and drafts the reply. Nothing is approved or sent without you.</div><ul>'
           f'<li>{svg("search", 18)}<span>Every figure shows the page and quote it came from</span></li>'
           f'<li>{svg("audit", 18)}<span>Every action is logged, and decisions cannot be edited</span></li>'
           f'<li>{svg("lock", 18)}<span>Fictitious data only, firm-isolated, no keys in the repository</span></li></ul></div>')
    with right:
        md('<div style="height:calc(2vh + 1.6rem)"></div>')
        md(brand_lockup("Sign in to your firm's workspace"))
        if "login_notice" in st.session_state:
            st.info(st.session_state.pop("login_notice"))
        with st.form("login"):
            username = st.text_input("Username", autocomplete="username")
            password = st.text_input("Password", type="password", autocomplete="current-password")
            if st.form_submit_button(t("Sign in"), type="primary", icon=":material/login:", width="stretch"):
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
            md('<div class="demo"><b>Demo mode.</b> Users <code>amira</code> (firm Atlas) and <code>sami</code> (firm Horizon) · '
               f'password <code>{esc(auth.DEMO_PASSWORD)}</code></div>')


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
    md(brand_lockup())
    md(user_card(*display))
    st.radio("Navigation", PAGES, key="nav", label_visibility="collapsed", format_func=t)
    st.selectbox(t("Language"), list(LANGS), key="lang_choice")
    md('<div style="height:1rem"></div>')
    with st.popover("Legend", icon=":material/help:", width="stretch"):
        legend()
    with st.expander("Change password", icon=":material/key:"):
        with st.form("chgpw", clear_on_submit=True):
            old = st.text_input("Current password", type="password")
            new = st.text_input("New password (10+ characters)", type="password")
            if st.form_submit_button("Change"):
                try:
                    with session_scope() as s:
                        auth.change_password(s, s.get(User, uid), old, new)
                    notify.notify("Password changed.", "success")
                    st.rerun()
                except auth.AuthError as e:
                    st.error(str(e))
    if st.button(t("Test Claude connection"), icon=":material/bolt:", width="stretch"):
        with st.spinner("Contacting Claude..."):
            r = check_connection()
        (st.success if r.ok else st.error)(r.message)
    if st.button(t("Log out"), icon=":material/logout:", width="stretch"):
        logout()
        st.rerun()
    md('<div class="small" style="margin-top:1.2rem">Fictitious data only<br>Appearance: ⋮ menu → Settings → Theme</div>')

notify.flush()

with session_scope() as s:
    user = s.get(User, uid)
    _ = user.firm
    if st.session_state.get("_uid") != uid:
        st.session_state["_uid"] = uid
        st.session_state.pop("selected_request", None)
    page = st.session_state["nav"]
    {"Dashboard": dashboard.render, "Inbox": inbox.render, "Client files": clients.render, "Request details": request_details.render,
     "Audit log": audit_log.render, "Reports": reports.render, "Assistant": assistant.render}[page](user)
