"""ACORA entry point. Run: streamlit run main.py"""
import os
import time
from pathlib import Path

import streamlit as st

from frontend.i18n import LANGS, install as install_i18n, t
from frontend.theme import os_mode, theme_mode

import streamlit.components.v1 as components

from backend import auth, auto_import, password_reset, remember
from backend.ai_engine import check_connection
from database.database import init_db, session_scope
from database.models import User
from frontend import assistant, audit_log, clients, dashboard, inbox, notify, reports, request_details, settings
from frontend.components import brand_lockup, esc, inject_css, legend, md, section, user_card
from frontend.icons import LOGO_MARK_LIGHT, svg

st.session_state["lang"] = LANGS.get(st.session_state.get("lang_choice", "English"), "en")   # before any translated text
install_i18n()
st.set_page_config(page_title="ACORA · Accounting document verification", page_icon=str(Path(__file__).parent / "frontend" / "assets" / "favicon.png"),
                   layout="wide", initial_sidebar_state="expanded")
inject_css()
init_db()
_watcher_on = auto_import.start()   # keeps waiting for new e-mails (one thread per process)

PAGES = ["Dashboard", "Inbox", "Client files", "Request details", "Audit log", "Reports", "Assistant", "Settings"]
SESSION_SECONDS = int(float(os.getenv("ACORA_SESSION_MINUTES", "60")) * 60)
DEMO_MODE = os.getenv("ACORA_DEMO_MODE", "true").lower() == "true"
st.session_state.setdefault("nav", "Dashboard")


def _cookie() -> str | None:
    try:
        return st.context.cookies.get(remember.COOKIE)
    except Exception:  # noqa: BLE001  (bare mode)
        return None


def _write_cookie(value: str | None) -> None:
    """Sets (or clears) the browser cookie. Runs once, in the page that follows the sign-in / sign-out."""
    age = remember.days() * 86400 if value else 0
    components.html(f"<script>try{{window.parent.document.cookie='{remember.COOKIE}={value or ''}; max-age={age}; path=/; SameSite=Strict';}}catch(e){{}}</script>", height=0)


def logout(reason: str = "") -> None:
    uid = st.session_state.pop("auth_user_id", None)
    if uid:
        with session_scope() as s:
            u = s.get(User, uid)
            if u is not None:
                auth.log_logout(s, u)
            remember.revoke(s, _cookie())
    st.session_state["_cookie_value"] = ""         # clear the cookie in the next page
    for key in ("auth_seen", "remembered", "selected_request", "csv_export", "_uid", "_toasts"):
        st.session_state.pop(key, None)
    if reason:
        st.session_state["login_notice"] = reason


def forgot_view() -> None:
    """The only other page of the login area: forgotten password, secured by a one-time code sent to the account's mailbox."""
    section("Forgot your password?", "a one-time code is sent to your mailbox")
    step = st.session_state.get("reset_step", 1)
    if step == 1:
        with st.form("forgot1"):
            email = st.text_input("Your account e-mail")
            if st.form_submit_button(t("Send me a code"), type="primary", icon=":material/mail:", width="stretch"):
                try:
                    with session_scope() as s:
                        shown = password_reset.request_code(s, email, demo=DEMO_MODE)
                except password_reset.ResetError as e:
                    st.error(str(e))
                except Exception as e:  # noqa: BLE001
                    st.error(f"The code could not be sent ({e.__class__.__name__}). Check the SMTP settings.")
                else:
                    st.session_state.update(reset_step=2, reset_email=email, reset_demo_code=shown)
                    st.rerun()
    else:
        st.info("If this address belongs to an account, a 6-digit code was sent to it. It is valid for 10 minutes.")
        if st.session_state.get("reset_demo_code"):
            st.warning(f"Demo mode, no mail server configured: your code is {st.session_state['reset_demo_code']}. In a real deployment it is only e-mailed.")
        with st.form("forgot2"):
            code = st.text_input("6-digit code", max_chars=6)
            new = st.text_input("New password (10+ characters)", type="password", autocomplete="new-password")
            again = st.text_input("Type the new password again", type="password", autocomplete="new-password")
            if st.form_submit_button(t("Set the new password"), type="primary", icon=":material/lock_reset:", width="stretch"):
                if new != again:
                    st.error(t("The two passwords are not the same."))
                else:
                    try:
                        with session_scope() as s:
                            password_reset.reset_password(s, st.session_state.get("reset_email", ""), code, new)
                    except (password_reset.ResetError, auth.AuthError) as e:
                        st.error(str(e))
                    else:
                        for k in ("reset_step", "reset_email", "reset_demo_code", "login_view"):
                            st.session_state.pop(k, None)
                        st.session_state["login_notice"] = "Password changed. Sign in with your new password."
                        st.rerun()
    if st.button(t("Back to sign in"), icon=":material/arrow_back:", key="back_login"):
        for k in ("reset_step", "reset_email", "reset_demo_code", "login_view"):
            st.session_state.pop(k, None)
        st.rerun()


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
        if st.session_state.get("login_view") == "forgot":
            forgot_view()
            return
        with st.form("login"):
            username = st.text_input("Username or e-mail", autocomplete="username")
            password = st.text_input("Password", type="password", autocomplete="current-password")
            keep = st.checkbox("Keep me signed in on this computer")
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
                    if keep:
                        with session_scope() as s:
                            st.session_state["_cookie_value"] = remember.issue(s, s.get(User, uid))
                        st.session_state["remembered"] = True
                    st.rerun()
        if st.button(t("Forgot password?"), type="tertiary", key="to_forgot"):
            st.session_state["login_view"] = "forgot"
            st.rerun()
        if DEMO_MODE:
            md('<div class="demo"><b>Demo mode.</b> Users <code>amira</code> (firm Atlas) and <code>sami</code> (firm Horizon). '
               f'Demo password of <code>sami</code>: <code>{esc(auth.DEMO_PASSWORD)}</code></div>')


uid = st.session_state.get("auth_user_id")
if uid is None and "_cookie_value" not in st.session_state:      # a returning visitor who chose "keep me signed in"
    with session_scope() as s:
        back = remember.validate(s, _cookie())
        if back is not None:
            st.session_state.update(auth_user_id=back.id, auth_seen=time.time(), remembered=True)
            uid = back.id
if uid is None:
    login_page()
    if "_cookie_value" in st.session_state:                        # just signed out: forget the cookie in the browser
        _write_cookie(st.session_state.pop("_cookie_value") or None)
    st.stop()
if st.session_state.get("_cookie_value"):                          # just signed in with "keep me signed in": store the cookie once
    _write_cookie(st.session_state.pop("_cookie_value"))
seen = st.session_state.get("auth_seen")
if seen is not None and not st.session_state.get("remembered") and time.time() - seen > SESSION_SECONDS:     # idle expiry (not for "keep me signed in")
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
    md('<div style="height:1rem"></div>')
    with st.popover("Legend", icon=":material/help:", width="stretch"):
        legend()
    if st.button(t("Log out"), icon=":material/logout:", width="stretch"):
        logout()
        st.rerun()
    md('<div class="small" style="margin-top:1.2rem">Fictitious data only</div>')

notify.flush()

with session_scope() as s:
    user = s.get(User, uid)
    _ = user.firm
    if st.session_state.get("_uid") != uid:
        st.session_state["_uid"] = uid
        st.session_state.pop("selected_request", None)
    page = st.session_state["nav"]
    {"Dashboard": dashboard.render, "Inbox": inbox.render, "Client files": clients.render, "Request details": request_details.render,
     "Audit log": audit_log.render, "Reports": reports.render, "Assistant": assistant.render, "Settings": settings.render}[page](user)
