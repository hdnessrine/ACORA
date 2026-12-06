"""ACORA UI components ("The Ledger Desk"). Pure presentation: no business logic.

Every piece of dynamic text goes through esc() before it is placed in HTML (document text, names and messages are untrusted).
HTML is built on ONE line: blank lines / indentation would make Markdown treat it as a code block.
"""
import html

import fitz  # PyMuPDF
import streamlit as st

from database.models import STATUS_LABELS
from frontend import icons
from frontend.i18n import t
from frontend.theme import inject_css  # noqa: F401  (re-exported: main.py calls components.inject_css)


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def md(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


# ---------------------------------------------------------------- chips
STATUS_KIND = {"received": ("neutral", False), "processing": ("info", True), "pending_review": ("warn", False),
               "approved": ("ok", False), "rejected": ("err", False), "requires_correction": ("rev", False)}
PRIORITY_KIND = {"high": ("err", "High"), "medium": ("warn", "Medium"), "low": ("ok", "Low")}
VERIFICATION_KIND = {"verified": ("ok", "Verified"), "warning": ("warn", "Warning"), "error": ("err", "Error"),
                     "needs_human_review": ("rev", "Needs human review")}


def chip(text: str, kind: str = "neutral", working: bool = False, dot: bool = True, title: str = "") -> str:
    ttl = f' title="{esc(title)}"' if title else ""
    return (f'<span class="chip {kind}{" working" if working else ""}"{ttl}>' + ('<i class="dot"></i>' if dot else "")
            + f"{esc(t(text))}</span>")


def status_badge(status: str) -> str:
    kind, working = STATUS_KIND.get(status, ("neutral", False))
    return chip(t(STATUS_LABELS.get(status, status)), kind, working)


def priority_badge(level: str, reason: str = "") -> str:
    kind, label = PRIORITY_KIND[level]
    return chip(t(label), kind, title=reason)


def verification_badge(status: str) -> str:
    kind, label = VERIFICATION_KIND.get(status, ("neutral", status))
    return chip(t(label), kind)


# ---------------------------------------------------------------- structure
def page_header(title: str, subtitle: str = "", eyebrow: str = "", ref: str = "", chips: str = "") -> None:
    title, subtitle, eyebrow = t(title), t(subtitle), t(eyebrow)
    md('<div class="ph rise">' + (f'<div class="eyebrow">{esc(eyebrow)}</div>' if eyebrow else "")
       + '<div class="titlerow">' + (f'<span class="ref mono">{esc(ref)}</span>' if ref else "")
       + f"<h1 dir=\"auto\">{esc(title)}</h1>{chips}</div>" + (f"<p>{esc(subtitle)}</p>" if subtitle else "") + "</div>")


def section(title: str, hint: str = "") -> None:
    title, hint = t(title), t(hint)
    md(f'<div class="sec">{esc(title)}' + (f'<span class="hint">{esc(hint)}</span>' if hint else "") + "</div>")


def stat_card(label: str, value, accent: str = "var(--brand)", sub: str = "", delay: int = 0) -> None:
    label, sub = t(label), t(sub)
    md(f'<div class="stat" style="--accent:{accent};--d:{delay}ms"><div class="lbl">{esc(label)}</div>'
       f'<div class="val">{esc(value)}</div>' + (f'<div class="sub">{esc(sub)}</div>' if sub else "") + "</div>")


def kv(rows: list[tuple[str, str]]) -> str:
    """rows: (label, value). Values are escaped; pass already-safe HTML via SafeHtml."""
    out = ""
    for k, v in rows:
        val = v.html if isinstance(v, SafeHtml) else esc(v)
        out += f'<div class="row"><span class="k">{esc(t(k))}</span><span class="lead"></span><span class="v">{val}</span></div>'
    return f'<div class="kv">{out}</div>'


class SafeHtml:
    """Marks a string as trusted HTML (built by this module only)."""

    def __init__(self, html_: str):
        self.html = html_


def ledger_table(headers: list[str], rows: list[list], numeric: set[int] | None = None, total_rows: set[int] | None = None,
                 empty: str = "Nothing to show.") -> str:
    """rows: lists of cell values (str → escaped, SafeHtml → raw). Column indexes in `numeric` right-align in mono."""
    numeric, total_rows = numeric or set(), total_rows or set()
    if not rows:
        return f'<div class="panel muted">{esc(t(empty))}</div>'
    head = "".join(f'<th class="{"num" if i in numeric else ""}">{esc(t(h))}</th>' for i, h in enumerate(headers))
    body = ""
    for r_i, row in enumerate(rows):
        cells = ""
        for i, c in enumerate(row):
            if isinstance(c, SafeHtml):
                inner, cls = c.html, ""
            elif c in (None, ""):
                inner, cls = "", ""
            else:
                inner, cls = esc(c), ""
            cells += f'<td class="{"num" if i in numeric else ""} {cls}">{inner}</td>'
        body += f'<tr class="{"tot" if r_i in total_rows else ""}">{cells}</tr>'
    return f'<div class="tw"><table class="lt"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def callout(kind: str, title: str, body: str = "") -> None:
    icon = {"ok": "check", "warn": "alert", "err": "alert", "rev": "user", "info": "info"}.get(kind, "info")
    md(f'<div class="callout {kind}"><span class="ci">{icons.svg(icon, 20)}</span><div><div class="ct">{esc(t(title))}</div>'
       + (f'<div class="cb">{esc(t(body))}</div>' if body else "") + "</div></div>")


def empty_state(title: str, body: str, steps: list[str] | None = None) -> None:
    title, body = t(title), t(body)
    ol = "<ol>" + "".join(f"<li>{esc(t(s))}</li>" for s in steps) + "</ol>" if steps else ""
    md(f'<div class="empty rise">{icons.EMPTY_SHEET}<div class="et">{esc(title)}</div><div class="eb">{esc(body)}</div>{ol}</div>')


def principle(text: str) -> None:
    md(f'<div class="principle">{icons.svg("lock", 20)}<span>{esc(text)}</span></div>')


def stepper(steps) -> None:
    """steps: backend.progress.Step list."""
    glyph = {"done": icons.svg("check", 14, 2.6), "attention": "!", "skipped": "–", "todo": "", "current": "●"}
    out = ""
    for i, s in enumerate(steps, start=1):
        node = glyph.get(s.state, "")
        out += (f'<div class="step {s.state}"><div class="node">{node or i}</div><div><div class="sl">{esc(t(s.label))}</div>'
                f'<div class="sd">{esc(s.detail)}</div></div></div>')
    md(f'<div class="stepper rise" role="list" aria-label="Pipeline progress">{out}</div>')


def stamp(text: str, kind: str = "ok") -> str:
    return f'<span class="stamp {kind}">{esc(text)}</span>'


def avatar(name: str) -> str:
    parts = [p for p in name.replace("(", " ").split() if p[:1].isalpha()]
    return f'<div class="avatar">{esc("".join(p[0] for p in parts[:2]).upper() or "?")}</div>'


def docchip(name: str, meta: str = "") -> str:
    return f'<span class="docchip">{icons.svg("file", 16)}<span dir="auto">{esc(name)}</span><span class="dm">{esc(meta)}</span></span>'


def meter(pct: float, low_below: float = 0.6) -> str:
    pct = max(0.0, min(1.0, pct))
    return f'<div class="meter {"low" if pct < low_below else ""}" style="--w:{pct * 100:.0f}%"><i></i></div>'


def quote(text: str) -> str:
    return f'<div class="quote" dir="auto">{esc(text)}</div>'


def timeline(items: list[tuple[str, str, str, str]]) -> str:
    """items: (kind, title, time, body)"""
    out = "".join(f'<div class="tl {k}"><div class="tt">{esc(t)}</div><div class="tm">{esc(m)}</div>'
                  + (f'<div class="tb">{esc(b)}</div>' if b else "") + "</div>" for k, t, m, b in items)
    return f'<div class="timeline">{out}</div>'


def brand_lockup(tagline: str = "Accounting document verification") -> str:
    return (f'<div class="brandlock">{icons.LOGO_MARK}<div><div class="wm">ACORA</div><div class="tg">{esc(tagline)}</div></div></div>')


def user_card(name: str, role: str, firm: str) -> str:
    return (f'<div class="usercard">{avatar(name)}<div><div class="un">{esc(name.split(" (")[0])}</div>'
            f'<div class="ur">{esc(role.capitalize())} · {esc(firm)}</div></div></div>')


def agent_working(text: str) -> str:
    return f'<div class="agent"><div style="flex:1"><div>{esc(text)}</div><div class="working-bar" style="margin-top:.5rem"></div></div></div>'


# ---------------------------------------------------------------- legend (popover content)
def legend() -> None:
    md("<b>Request status</b><br>" + " ".join(status_badge(s) for s in STATUS_LABELS)
       + "<br><br><b>Priority</b> (why is shown on hover)<br>" + " ".join(priority_badge(p) for p in PRIORITY_KIND)
       + "<br><br><b>Verification result</b><br>" + " ".join(verification_badge(v) for v in VERIFICATION_KIND)
       + '<br><br><span class="small">ACORA reports checks; it never calls a document fraudulent and never decides for you.</span>')


# ---------------------------------------------------------------- document preview
def preview_document(mime: str, content: bytes, max_pages: int = 3) -> None:
    """Show an image, or the first pages of a PDF rendered to images (styled as sheets of paper)."""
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
