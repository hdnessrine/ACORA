import streamlit as st


def open_request(rid: int) -> None:
    """on_click callback: runs before the sidebar radio is re-created, so changing "nav" is allowed."""
    st.session_state["selected_request"] = rid
    st.session_state["nav"] = "Request details"
