import os

import streamlit as st

from backend import auth
from backend.ai_engine import check_connection, use_api_backend
from backend.mail_intake import drop_folder
from database.database import session_scope
from database.models import User
from frontend import notify
from frontend.components import SafeHtml, chip, ledger_table, md, page_header, section
from frontend.i18n import LANGS, t


def _on(flag: bool) -> SafeHtml:
    return SafeHtml(chip("Configured", "ok") if flag else chip("Not set", "neutral"))


def render(user) -> None:
    page_header("Settings", "Your account, language, the AI engine and what is switched on. Secrets are never shown here.", eyebrow="Settings")
    uid = user.id
    tab_a, tab_e, tab_s, tab_i = st.tabs([t("Account and display"), t("AI engine"), t("Security"), t("Integrations")])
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
            if st.form_submit_button(t("Change password"), icon=":material/key:"):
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
        from backend import auto_import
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
