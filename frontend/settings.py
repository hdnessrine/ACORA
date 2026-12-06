import os

import streamlit as st

from backend import auth
from backend.ai_engine import check_connection, use_api_backend
from backend import auto_import, mailbox_setup
from backend.mail_intake import drop_folder
from database.database import session_scope
from database.models import User
from frontend import notify
from frontend.components import SafeHtml, chip, ledger_table, md, page_header, section
from frontend.i18n import LANGS, t


def _on(flag: bool) -> SafeHtml:
    return SafeHtml(chip("Configured", "ok") if flag else chip("Not set", "neutral"))


def _mailbox(user) -> None:
    """Connect the mailbox in three easy steps (no technical knowledge needed)."""
    if mailbox_setup.is_connected():
        stt = auto_import.STATUS
        st.success(f"{t('Connected')}: {mailbox_setup.connected_address()}. " + t("ACORA checks it by itself and imports every new e-mail that has documents."))
        st.caption(f"{t('Last check')}: {stt['last_run'].strftime('%H:%M:%S') if stt['last_run'] else t('not yet')} · {stt['last_result']}")
        if st.button(t("Check my mailbox now"), icon=":material/refresh:"):
            with st.spinner(t("Checking...")):
                auto_import.run_once()
            st.rerun()
        if stt["error"]:
            st.warning(stt["error"])
        st.divider()
        st.caption(t("To use another mailbox, connect it below."))
    else:
        st.info(t("No mailbox is connected yet. It takes about 2 minutes: follow the 3 steps."))
    provider = st.selectbox(t("My e-mail service"), list(mailbox_setup.PROVIDERS), key="mb_provider")
    _, _, apw_link = mailbox_setup.PROVIDERS[provider]
    section("Step 1: turn on 2-step verification", "one time, on your e-mail service's website")
    st.caption(t("Your e-mail service needs it before it allows an app password. If it is already on, skip to step 2."))
    st.link_button(t("Open the page for step 1"), mailbox_setup.TWO_STEP_LINK[provider], icon=":material/open_in_new:")
    section("Step 2: create an app password", "a special 16-letter password just for ACORA")
    st.caption(t("On the page: type the name ACORA, click Create, then copy the 16 letters that appear."))
    st.link_button(t("Open the page for step 2"), apw_link, icon=":material/open_in_new:")
    section("Step 3: paste it here")
    with st.form("mb_form"):
        address = st.text_input(t("Your e-mail address"), placeholder="name@gmail.com")
        password = st.text_input(t("The 16-letter app password"), type="password")
        if st.form_submit_button(t("Connect my mailbox"), type="primary", icon=":material/mark_email_read:", width="stretch"):
            try:
                with st.spinner(t("Testing the connection...")):
                    with session_scope() as s:
                        mailbox_setup.connect(s, s.get(User, user.id), provider, address, password)
                notify.notify("Mailbox connected. ACORA now watches it.", "success")
                st.rerun()
            except mailbox_setup.SetupError as e:
                st.error(str(e))
            except PermissionError:
                st.error(t("Only an accountant can connect a mailbox."))
    st.caption(t("Your password is saved only on this computer and is never shown again. ACORA never deletes or sends anything without your approval."))


def render(user) -> None:
    page_header("Settings", "Your account, language, the AI engine and what is switched on. Secrets are never shown here.", eyebrow="Settings")
    uid = user.id
    tab_m, tab_a, tab_e, tab_s, tab_i = st.tabs([t("My mailbox"), t("Account and display"), t("AI engine"), t("Security"), t("Integrations")])
    with tab_m:
        _mailbox(user)
    with tab_a:
        section("Language")
        names = list(LANGS)
        curl = st.session_state.get("lang_choice", "English")
        st.selectbox(t("Interface language"), names, index=names.index(curl), key=f"lang_settings_{curl}",
                     on_change=lambda c=curl: st.session_state.update(lang_choice=st.session_state[f"lang_settings_{c}"]))
        st.caption("Documents, replies and the assistant already work in French, Arabic and English. Interface translations need a native review.")
        section("Appearance")
        cur = st.session_state.get("theme_choice") or "auto"
        pick = st.radio("Theme", ["auto", "light", "dark"], index=["auto", "light", "dark"].index(cur), horizontal=True, key=f"theme_radio_{cur}",
                        format_func=lambda x: {"auto": t("Follow my computer"), "light": t("Light (Sunlit Sand)"), "dark": t("Dark (Plum Night)")}[x])
        if pick != cur:
            st.session_state["theme_choice"] = None if pick == "auto" else pick
            st.rerun()
        section("Password")
        with st.form("chgpw", clear_on_submit=True):
            old = st.text_input("Current password", type="password")
            new = st.text_input("New password (10+ characters)", type="password")
            again = st.text_input("Type the new password again", type="password")
            if st.form_submit_button(t("Change password"), icon=":material/key:"):
                if new != again:
                    st.error(t("The two passwords are not the same."))
                else:
                    try:
                        with session_scope() as s:
                            auth.change_password(s, s.get(User, uid), old, new)
                        notify.notify("Password changed.", "success")
                        st.rerun()
                    except auth.AuthError as e:
                        st.error(str(e))
    with tab_e:
        section("AI engine")
        md(ledger_table(["Setting", "Value"], [["Mode", "Anthropic API (key in .env)" if use_api_backend() else "Claude via the Agent SDK (no API key, no tools)"],
                                                ["Model override", os.getenv("ACORA_MODEL", "") or "default"],
                                                ["Text sent to the AI", "masked: IBAN, RIB, card, e-mail, phone replaced by placeholders"]]))
        if st.button(t("Test Claude connection"), icon=":material/bolt:"):
            with st.spinner("Contacting Claude..."):
                r = check_connection()
            (st.success if r.ok else st.error)(r.message)
    with tab_s:
        section("Security")
        key_env = bool(os.getenv("ACORA_ENCRYPTION_KEY", "").strip())
        md(ledger_table(["Protection", "State"], [
            ["Encryption key", "from the environment" if key_env else "local file storage/.acora.key (set ACORA_ENCRYPTION_KEY in production)"],
            ["Stored files and message text", "encrypted at rest"],
            ["Session timeout", f"{os.getenv('ACORA_SESSION_MINUTES', '60')} minutes"],
            ["Your role", user.role], ["Your firm", user.firm.name],
            ["Sensitive actions", "always require your explicit approval"]]))
    with tab_i:
        section("Mailbox watcher", "new e-mails are imported and processed automatically")
        stt = auto_import.STATUS
        md(ledger_table(["Setting", "Value"], [["Automatic import", _on(auto_import.enabled())],
                                                ["Checks every", f"{os.getenv('ACORA_POLL_SECONDS', '60')} s"],
                                                ["Last check", stt["last_run"].strftime("%Y-%m-%d %H:%M:%S") if stt["last_run"] else "not yet"],
                                                ["Last result", stt["last_result"]], ["Last error", stt["error"] or "none"]]))
        section("Integrations", "values are never displayed")
        md(ledger_table(["Integration", "State"], [
            ["Mailbox (IMAP)", _on(bool(os.getenv("ACORA_IMAP_HOST", "").strip()))],
            ["Outgoing webhook (Zapier, Make, n8n)", _on(bool(os.getenv("ACORA_WEBHOOK_URL", "").strip()))],
            ["Webhook signature secret", _on(bool(os.getenv("ACORA_WEBHOOK_SECRET", "").strip()))],
            ["Drop folder", str(drop_folder())]]))
        st.caption("Configure these in the .env file, then restart ACORA. See docs/WORKFLOWS.md.")
