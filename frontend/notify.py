"""Notifications that survive Streamlit reruns (a success message set just before st.rerun() used to vanish).

    notify("Decision recorded", "success")      # anywhere, before st.rerun()
    flush()                                     # once per run, at the top of main.py: shows queued toasts
Persistent problems (validation errors, failures) stay inline with st.error; toasts are for outcomes.
"""
import streamlit as st

ICONS = {"success": ":material/check_circle:", "info": ":material/info:", "warning": ":material/warning:",
         "error": ":material/error:"}


def notify(message: str, kind: str = "success") -> None:
    st.session_state.setdefault("_toasts", []).append((kind, message))


def flush() -> None:
    for kind, message in st.session_state.pop("_toasts", []):
        st.toast(message, icon=ICONS.get(kind, ICONS["info"]))
