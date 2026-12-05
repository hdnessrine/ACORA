import pandas as pd
import streamlit as st

from backend import processing_service as ps
from backend import request_service as svc
from database.database import session_scope
from database.models import STATUS_LABELS
from frontend.components import stat_card


def render(user) -> None:
    st.title("Dashboard")
    st.caption(f"{user.firm.name} — overview of client requests")
    with session_scope() as s:
        stats = svc.dashboard_stats(s, user)
        recent = svc.list_requests(s, user)[:8]
        rows = [{"Request": r.request_ref, "Client": r.client.name, "Subject": r.subject,
                 "Status": STATUS_LABELS[r.status], "Received": r.submitted_at.strftime("%Y-%m-%d %H:%M")}
                for r in recent]
    cols = st.columns(5)
    items = [("Total requests", stats["total"], "#0B1F3A"), ("Pending", stats["pending"], "#B45309"),
             ("Processed", stats["processed"], "#0F766E"), ("Needs attention", stats["attention"], "#B91C1C"),
             ("Approved", stats["approved"], "#047857")]
    for col, (label, value, color) in zip(cols, items):
        with col:
            stat_card(label, value, color)
    with session_scope() as s:
        imp = ps.impact_stats(s, user)
    if imp["documents"]:
        st.markdown(f"**Agent time** · {imp['documents']} document(s) in {imp['requests']} request(s) processed in "
                    f"**{imp['machine_minutes']} min** (measured). By hand, at an assumed {imp['manual_minutes_per_doc']:g} min per "
                    f"document, that would be ~{imp['assumed_manual_minutes']:g} min: **~{imp['assumed_saved_minutes']:g} min saved (estimate)**.")
        st.caption("The saved time is an estimate: the manual duration is an assumption you can change "
                   "(ACORA_MANUAL_MINUTES_PER_DOC) until a pilot measures it.")
    st.subheader("Latest requests")
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    else:
        st.info("No requests yet. Open the Inbox and load the demo inbox, or upload documents.")
    st.markdown('<div class="safety">🔒 ACORA assists only. It never approves invoices, pays, or files anything: '
                'every sensitive action requires an accountant’s explicit approval.</div>', unsafe_allow_html=True)
