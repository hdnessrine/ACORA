import streamlit as st

from backend import processing_service as ps
from database.database import session_scope


def render(user) -> None:
    st.title("Audit log")
    st.caption("Every action ACORA and its users take, with time and outcome. Document contents are never logged.")
    try:
        with session_scope() as s:
            events = ps.list_audit(s, user)
            rows = [{"Time": e.created_at.strftime("%Y-%m-%d %H:%M:%S"), "Actor": e.actor, "Action": e.action,
                     "Request": e.request_id or "", "Detail": e.detail} for e in events]
    except PermissionError as e:
        st.error(str(e))
        return
    actions = sorted({r["Action"] for r in rows})
    chosen = st.multiselect("Filter by action", actions)
    shown = [r for r in rows if not chosen or r["Action"] in chosen]
    if shown:
        st.dataframe(shown, hide_index=True, width="stretch")
    else:
        st.info("No audit events yet.")
