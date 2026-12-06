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
        st.selectbox(t("Interface language"), list(LANGS), key="lang_choice")
        st.caption("Documents, replies and the assistant already work in French, Arabic and English. Interface translations need a native review.")
        section("Appearance")
        md('<div class="panel inset">Light "Sunlit Sand" or dark "Plum Night": open the <b>⋮</b> menu (top right) → <b>Settings</b> → <b>Theme</b>. '
           'The default follows your computer.</div>')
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
        section("Integrations", "values are never displayed")
        md(ledger_table(["Integration", "State"], [
            ["Mailbox (IMAP)", _on(bool(os.getenv("ACORA_IMAP_HOST", "").strip()))],
            ["Outgoing webhook (Zapier, Make, n8n)", _on(bool(os.getenv("ACORA_WEBHOOK_URL", "").strip()))],
            ["Webhook signature secret", _on(bool(os.getenv("ACORA_WEBHOOK_SECRET", "").strip()))],
            ["Drop folder", str(drop_folder())]]))
        st.caption("Configure these in the .env file, then restart ACORA. See docs/WORKFLOWS.md.")
