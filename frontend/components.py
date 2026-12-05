"""Shared UI pieces: theme CSS, status badges, stat cards, document preview."""
import fitz  # PyMuPDF
import streamlit as st

from database.models import STATUS_LABELS

STATUS_COLORS = {  # (background, text) all >= 4.5:1 contrast
    "received": ("#E0E7FF", "#312E81"),
    "processing": ("#DBEAFE", "#1E3A8A"),
    "pending_review": ("#FEF3C7", "#78350F"),
    "approved": ("#D1FAE5", "#065F46"),
    "rejected": ("#FEE2E2", "#7F1D1D"),
    "requires_correction": ("#FFEDD5", "#7C2D12"),
}

CSS = """
<style>
html, body, [class*="css"] { font-family: 'Segoe UI', system-ui, sans-serif; }
[data-testid="stSidebar"] { background: #0B1F3A; }
[data-testid="stSidebar"] * { color: #E6EDF7 !important; }
[data-testid="stSidebar"] .stRadio label { padding: 4px 0; }
/* white controls inside the dark sidebar must keep DARK text (the rule above makes everything light) */
[data-testid="stSidebar"] [data-baseweb="select"] *,
[data-testid="stSidebar"] [data-testid="stSelectbox"] div[data-baseweb] *, [data-testid="stSidebar"] [data-testid="stSelectbox"] input { color: #0F172A !important; -webkit-text-fill-color: #0F172A !important; opacity: 1 !important; }
[data-testid="stSidebar"] [data-testid="stSelectbox"] svg { fill: #0F172A !important; }
[data-testid="stSidebar"] .stButton button { background: #FFFFFF; border: 1px solid #CBD5E1; }
[data-testid="stSidebar"] .stButton button * { color: #0B1F3A !important; font-weight: 600; }
.block-container { padding-top: 2rem; max-width: 1200px; }
h1, h2, h3 { color: #0B1F3A; letter-spacing: -0.01em; }
.acora-brand { font-size: 1.6rem; font-weight: 800; letter-spacing: .08em; color: #fff !important; }
.acora-tag { font-size: .75rem; opacity: .8; margin-bottom: 1rem; }
.stat-card { background:#fff; border:1px solid #E2E8F0; border-radius:12px; padding:16px 18px;
             border-left:5px solid var(--accent,#0F766E); box-shadow:0 1px 2px rgba(15,23,42,.05); }
.stat-label { font-size:.78rem; text-transform:uppercase; letter-spacing:.06em; color:#475569; font-weight:600; }
.stat-value { font-size:2rem; font-weight:800; color:#0B1F3A; line-height:1.2; }
.badge { display:inline-block; padding:2px 10px; border-radius:999px; font-size:.78rem; font-weight:700; }
.card { background:#fff; border:1px solid #E2E8F0; border-radius:12px; padding:16px 18px; margin-bottom:10px; }
.muted { color:#475569; font-size:.85rem; }
.safety { background:#ECFDF5; border:1px solid #A7F3D0; color:#064E3B; border-radius:10px; padding:10px 14px; font-size:.88rem; }
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def status_badge(status: str) -> str:
    bg, fg = STATUS_COLORS.get(status, ("#E2E8F0", "#0F172A"))
    return f'<span class="badge" style="background:{bg};color:{fg}">{STATUS_LABELS.get(status, status)}</span>'


PRIORITY_COLORS = {"high": ("#FEE2E2", "#7F1D1D", "● High"), "medium": ("#FEF3C7", "#78350F", "● Medium"),
                   "low": ("#D1FAE5", "#065F46", "● Low")}


def priority_badge(level: str, reason: str) -> str:
    bg, fg, label = PRIORITY_COLORS[level]
    return f'<span class="badge" style="background:{bg};color:{fg}" title="{reason}">{label}</span>'


def stat_card(label: str, value: int, accent: str) -> None:
    st.markdown(f'<div class="stat-card" style="--accent:{accent}"><div class="stat-label">{label}</div>'
                f'<div class="stat-value">{value}</div></div>', unsafe_allow_html=True)


def preview_document(mime: str, content: bytes, max_pages: int = 3) -> None:
    """Show an image, or the first pages of a PDF rendered to images."""
    if mime.startswith("image/"):
        st.image(content, width="stretch")
        return
    try:
        with fitz.open(stream=content, filetype="pdf") as pdf:
            for i, page in enumerate(pdf):
                if i >= max_pages:
                    st.caption(f"Preview limited to first {max_pages} of {len(pdf)} pages.")
                    break
                st.image(page.get_pixmap(dpi=90).tobytes("png"), caption=f"Page {i + 1}", width="stretch")
    except Exception:  # noqa: BLE001
        st.warning("This PDF could not be previewed. It may be corrupted — flag it for human review.")
