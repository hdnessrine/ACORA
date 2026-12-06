"""ACORA design system: "The Ledger Desk".

Tokens (Paper / Ink), motion, and the restyling of every native Streamlit widget. Fonts, base colours and radii come from
.streamlit/config.toml (native light/dark themes); this file adds what config cannot express. All custom components read
the CSS variables below, so they follow whichever theme is active (Settings -> Theme, or the OS).
"""
import streamlit as st

from frontend import icons

TOKENS = {
    "light": dict(  # "Sunlit Sand": beige base, warm brown ink, a bouquet of friendly colours
        bg="#F6EBD9", surface="#FFF9EE", inset="#FAEFDC", ink="#3A2A22", ink2="#6B5547", ink3="#7A6556",
        rule="#E6D3B8", rule2="#D9BE98", brand="#0F8B7F", brand2="#12A397", brandsoft="#D6F0EA", onbrand="#FFFFFF",
        ok="#23824A", okbg="#DDF3E4", warn="#A85F00", warnbg="#FFEBC2", err="#C8372C", errbg="#FFE0DA",
        rev="#7B4BC4", revbg="#EBDDFB", info="#2468B8", infobg="#DCEBFB", neutral="#6B5547", neutralbg="#F0E2CB",
        side="#F3DFBE", sideink="#3A2A22", shadow="rgba(150,95,40,.30)", scrim="rgba(190,120,50,.10)",
        teal="#0F8B7F", coral="#F0653F", sun="#F2A91E", sky="#3B8FE0", leaf="#3FAE6A", plum="#9A52C7", rose="#E9558A"),
    "dark": dict(   # "Plum Night": deep aubergine, same bouquet lit from within
        bg="#1B1424", surface="#251B30", inset="#2D2139", ink="#F5E9D8", ink2="#CDBBA8", ink3="#A8968F",
        rule="#3A2C48", rule2="#4B3A5C", brand="#3FD0B9", brand2="#6BE0CC", brandsoft="#16403B", onbrand="#0F1F1C",
        ok="#7FDB8F", okbg="#17341F", warn="#FFC857", warnbg="#3B2B0C", err="#FF8A6B", errbg="#432019",
        rev="#C99BFF", revbg="#2F2147", info="#7DBBFF", infobg="#15293F", neutral="#CDBBA8", neutralbg="#33263F",
        side="#150F1D", sideink="#F5E9D8", shadow="rgba(0,0,0,.6)", scrim="rgba(255,255,255,.05)",
        teal="#3FD0B9", coral="#FF8A6B", sun="#FFC857", sky="#6DB7FF", leaf="#7FDB8F", plum="#C99BFF", rose="#FF8FB8"),
}

NAV_COLORS = ["teal", "sky", "sun", "coral", "plum", "leaf", "rose", "sun"]   # one colour per navigation item

NAV_ICONS = ["dashboard", "inbox", "folder", "file", "audit", "chart", "chat", "gear"]   # one per page, in PAGES order


def os_mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # noqa: BLE001  bare mode / old runtime
        return "light"


def theme_mode() -> str:
    """The accountant's own choice (sidebar button) wins over the operating system's."""
    return st.session_state.get("theme_choice") or os_mode()


FORCED_CSS = """
/* the choice differs from the OS theme: repaint Streamlit's own widgets with our tokens */
.stApp, [data-testid="stHeader"], [data-testid="stAppViewContainer"], [data-testid="stMain"] { background-color: var(--bg) !important; color: var(--ink) !important; }
.stApp p, .stApp label, .stApp li, .stApp span, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp small, .stApp div[data-testid="stMarkdownContainer"],
.stApp [data-testid="stWidgetLabel"] p, .stApp [data-testid="stCaptionContainer"] { color: var(--ink); }
[data-testid="stSidebar"] { background: var(--side) !important; } [data-testid="stSidebar"] * { color: var(--sideink); }
[data-baseweb="input"], [data-baseweb="input"] input, [data-baseweb="textarea"], [data-baseweb="textarea"] textarea, [data-baseweb="select"] > div,
[data-testid="stChatInput"], [data-testid="stChatInput"] textarea, [data-testid="stDateInput"] input { background-color: var(--surface) !important; color: var(--ink) !important; }
[data-baseweb="popover"] > div, [data-baseweb="menu"], [data-baseweb="calendar"], [data-baseweb="select"] ul { background-color: var(--surface) !important; color: var(--ink) !important; }
[data-baseweb="menu"] li, [data-baseweb="select"] li { color: var(--ink) !important; }
[data-testid="stExpander"], [data-testid="stForm"], [data-testid="stMetric"], [data-testid="stAlert"] { background-color: var(--surface) !important; border-color: var(--rule) !important; }
[data-testid="stExpander"] summary, [data-testid="stExpander"] summary * { color: var(--ink) !important; }
button[data-baseweb="tab"] { color: var(--ink2) !important; } button[data-baseweb="tab"][aria-selected="true"] { color: var(--coral) !important; }
button[data-testid^="stBaseButton-secondary"] { background: var(--surface); } button[data-testid^="stBaseButton-secondary"], button[data-testid^="stBaseButton-secondary"] * { color: var(--ink) !important; }
button[data-testid^="stBaseButton-primary"], button[data-testid^="stBaseButton-primary"] * { color: var(--onbrand) !important; }
[data-testid="stSelectbox"] *, [data-baseweb="select"] *, [data-baseweb="select"] input { color: var(--ink) !important; -webkit-text-fill-color: var(--ink); }
[data-testid="stSidebar"] [data-testid="stSelectbox"] div, [data-testid="stSidebar"] button[data-testid="stPopoverButton"] { background-color: var(--inset) !important; color: var(--ink) !important; }
[data-testid="stChatMessage"] { background-color: var(--surface) !important; }
[data-testid="stToast"] { background-color: var(--surface) !important; color: var(--ink) !important; }
"""


def _vars(mode: str) -> str:
    return ":root{" + "".join(f"--{k}:{v};" for k, v in TOKENS[mode].items()) + "}"


def _nav_icon_css() -> str:
    out = []
    for i, name in enumerate(NAV_ICONS, start=1):
        uri = icons.data_uri(name)
        out.append(f'[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child({i}) [data-testid="stRadioOption"]::before{{-webkit-mask-image:url({uri});mask-image:url({uri});background-color:var(--{NAV_COLORS[i - 1]}) !important;}}')
    return "".join(out)


BASE_CSS = """
/* ---------- foundations ---------- */
html, body, .stApp { background: var(--bg); color: var(--ink); }
.stApp, .stApp p, .stApp label, .stApp li, .stApp input, .stApp textarea, .stApp button { font-feature-settings: "tnum" 1, "lnum" 1; }
.block-container, [data-testid="stMainBlockContainer"] { max-width: 1180px; padding: 2.4rem 2.2rem 5rem; }
[data-testid="stHeader"] { background: transparent; }
h1, h2, h3, h4 { letter-spacing: -.012em; color: var(--ink); }
::selection { background: var(--brandsoft); color: var(--ink); }
a { text-underline-offset: 3px; }
hr { border-color: var(--rule); }
.fig, .mono, code, .ref { font-family: "IBM Plex Mono", ui-monospace, Consolas, monospace; font-variant-numeric: tabular-nums; }
.muted { color: var(--ink2); }
.small { font-size: .82rem; color: var(--ink3); }
.rtl, [dir="auto"] { unicode-bidi: plaintext; text-align: start; }
*:focus-visible { outline: 2px solid var(--brand); outline-offset: 2px; border-radius: 4px; }
@keyframes rise { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
@keyframes stampin { 0% { opacity: 0; transform: rotate(-9deg) scale(1.55); } 60% { opacity: 1; transform: rotate(-4deg) scale(.96); } 100% { opacity: 1; transform: rotate(-4deg) scale(1); } }
@keyframes pulse { 0%,100% { box-shadow: 0 0 0 0 color-mix(in srgb, var(--info) 45%, transparent); } 50% { box-shadow: 0 0 0 5px transparent; } }
@keyframes shimmer { from { background-position: 200% 0; } to { background-position: -200% 0; } }
@keyframes slide { from { transform: translateX(-100%); } to { transform: translateX(100%); } }
.rise { animation: rise .26s cubic-bezier(.2,.7,.2,1) both; }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; transition: none !important; } }

/* ---------- page header ---------- */
.ph { margin: 0 0 1.6rem; }
.ph .eyebrow { font-size: .74rem; letter-spacing: .14em; text-transform: uppercase; color: var(--ink3); font-weight: 600; margin-bottom: .35rem; }
.ph h1 { font-family: "Fraunces", "IBM Plex Sans Arabic", Georgia, serif; font-weight: 600; font-size: 2.15rem; line-height: 1.15; margin: 0; padding: 0; }
.ph p { color: var(--ink2); margin: .45rem 0 0; font-size: .98rem; }
.ph .titlerow { display: flex; align-items: baseline; gap: .8rem; flex-wrap: wrap; }
.ph .ref { font-size: .92rem; color: var(--ink3); }
.sec { display: flex; align-items: center; gap: .6rem; margin: 2.1rem 0 .8rem; font-family: "Fraunces", Georgia, serif; font-weight: 600; font-size: 1.28rem; color: var(--ink); }
.sec::after { content: ""; flex: 1; height: 1px; background: var(--rule); }
.sec .hint { font-family: "IBM Plex Sans", sans-serif; font-weight: 400; font-size: .82rem; color: var(--ink3); order: 3; }

/* ---------- chips ---------- */
.chip { display: inline-flex; align-items: center; gap: .38rem; padding: .16rem .62rem; border-radius: 999px; font-size: .76rem; font-weight: 600; letter-spacing: .01em; white-space: nowrap; line-height: 1.5; border: 1px solid transparent; }
.chip .dot { width: .46rem; height: .46rem; border-radius: 50%; background: currentColor; }
.chip.ok { color: var(--ok); background: var(--okbg); } .chip.warn { color: var(--warn); background: var(--warnbg); }
.chip.err { color: var(--err); background: var(--errbg); } .chip.rev { color: var(--rev); background: var(--revbg); }
.chip.info { color: var(--info); background: var(--infobg); } .chip.neutral { color: var(--neutral); background: var(--neutralbg); }
.chip.working .dot { animation: pulse 1.6s ease-in-out infinite; }
.chip.outline { background: transparent; border-color: var(--rule2); color: var(--ink2); }

/* ---------- stat cards ---------- */
.stat { background: var(--surface); border: 1px solid var(--rule); border-top: 3px solid var(--accent, var(--brand)); border-radius: 10px; padding: 1rem 1.1rem 1.05rem; animation: rise .3s cubic-bezier(.2,.7,.2,1) both; animation-delay: var(--d, 0ms); transition: transform .18s ease, box-shadow .18s ease; min-height: 138px; }
.stat:hover { transform: translateY(-2px); box-shadow: 0 10px 24px -14px var(--shadow); }
.stat .lbl { font-size: .72rem; letter-spacing: .1em; text-transform: uppercase; color: var(--ink3); font-weight: 600; }
.stat .val { font-family: "Fraunces", Georgia, serif; font-weight: 600; font-size: 2.6rem; line-height: 1.1; margin-top: .35rem; font-variant-numeric: tabular-nums lining-nums; color: var(--ink); }
.stat .sub { font-size: .8rem; color: var(--ink3); margin-top: .1rem; }

/* ---------- panels, callouts, quotes ---------- */
.panel { background: var(--surface); border: 1px solid var(--rule); border-radius: 12px; padding: 1.1rem 1.3rem; }
.panel.inset { background: var(--inset); }
.callout { display: flex; gap: .8rem; background: var(--surface); border: 1px solid var(--rule); border-left: 4px solid var(--c, var(--brand)); border-radius: 10px; padding: .85rem 1.1rem; margin: .5rem 0 1rem; }
.callout .ci { color: var(--c, var(--brand)); flex: none; margin-top: 2px; }
.callout .ct { font-weight: 600; color: var(--ink); } .callout .cb { color: var(--ink2); font-size: .93rem; }
.callout.ok { --c: var(--ok); background: var(--okbg); } .callout.warn { --c: var(--warn); background: var(--warnbg); }
.callout.err { --c: var(--err); background: var(--errbg); } .callout.rev { --c: var(--rev); background: var(--revbg); }
.callout.info { --c: var(--info); background: var(--infobg); }
.quote { background: var(--inset); border: 1px solid var(--rule); border-left: 3px solid var(--rule2); border-radius: 8px; padding: .8rem 1rem; line-height: 1.6; white-space: pre-wrap; unicode-bidi: plaintext; text-align: start; }
.principle { display: flex; align-items: center; gap: .7rem; margin-top: 2rem; padding: .8rem 1.1rem; border: 1px dashed var(--rule2); border-radius: 10px; color: var(--ink2); font-size: .9rem; }
.principle svg { color: var(--brand); flex: none; }

/* ---------- key/value with dotted leaders ---------- */
.kv { display: grid; grid-template-columns: 1fr; gap: .1rem; }
.kv .row { display: flex; align-items: baseline; gap: .5rem; padding: .28rem 0; }
.kv .k { color: var(--ink2); font-size: .9rem; white-space: nowrap; }
.kv .lead { flex: 1; border-bottom: 1px dotted var(--rule2); transform: translateY(-3px); min-width: 1rem; }
.kv .v { color: var(--ink); font-weight: 500; text-align: right; }

/* ---------- ledger tables ---------- */
.tw { overflow-x: auto; border: 1px solid var(--rule); border-radius: 12px; background: var(--surface); }
table.lt { width: 100%; border-collapse: collapse; font-size: .9rem; }
.lt th { text-align: left; font-size: .7rem; letter-spacing: .1em; text-transform: uppercase; color: var(--ink3); font-weight: 600; padding: .7rem .9rem; background: var(--inset); border-bottom: 1px solid var(--rule2); position: sticky; top: 0; white-space: nowrap; }
.lt td { padding: .62rem .9rem; border-bottom: 1px solid var(--rule); vertical-align: top; color: var(--ink); }
.lt tr:last-child td { border-bottom: 0; }
.lt tbody tr { transition: background .12s ease; } .lt tbody tr:hover { background: var(--scrim); }
.lt .num { text-align: right; font-family: "IBM Plex Mono", monospace; font-variant-numeric: tabular-nums; white-space: nowrap; }
.lt .mono { white-space: nowrap; }
.lt .missing { color: var(--ink3); font-style: italic; }
.lt .qt { font-family: "Fraunces", Georgia, serif; font-style: italic; color: var(--ink2); max-width: 28rem; unicode-bidi: plaintext; }
.lt tr.tot td { border-top: 4px double var(--ink); font-weight: 600; background: var(--inset); }

/* ---------- verification checks ---------- */
.checks { display: grid; gap: .45rem; }
.check { display: flex; gap: .75rem; align-items: flex-start; background: var(--surface); border: 1px solid var(--rule); border-left: 4px solid var(--c); border-radius: 8px; padding: .62rem .9rem; animation: rise .24s ease both; animation-delay: var(--d, 0ms); }
.check .ci { color: var(--c); flex: none; margin-top: 2px; } .check .doc { color: var(--ink3); font-size: .82rem; font-family: "IBM Plex Mono", monospace; }
.check.err { --c: var(--err); } .check.warn { --c: var(--warn); } .check.info { --c: var(--info); } .check.ok { --c: var(--ok); }
.banner { display: flex; align-items: center; gap: 1rem; padding: 1rem 1.3rem; border-radius: 12px; border: 1px solid var(--rule); background: var(--surface); border-left: 6px solid var(--c); margin-bottom: 1rem; }
.banner .bt { font-family: "Fraunces", Georgia, serif; font-weight: 600; font-size: 1.35rem; color: var(--ink); } .banner .bs { color: var(--ink2); font-size: .9rem; }
.banner.ok { --c: var(--ok); } .banner.warn { --c: var(--warn); } .banner.err { --c: var(--err); } .banner.rev { --c: var(--rev); }

/* ---------- stepper ---------- */
.stepper { display: flex; gap: 0; background: var(--surface); border: 1px solid var(--rule); border-radius: 12px; padding: .9rem 1rem; margin: .4rem 0 1.2rem; overflow-x: auto; }
.step { flex: 1; min-width: 108px; position: relative; padding-top: .1rem; text-align: left; }
.step::before { content: ""; position: absolute; top: 12px; left: 28px; right: -4px; height: 2px; background: var(--rule2); }
.step:last-child::before { display: none; }
.step.done::before { background: var(--brand); }
.step .node { width: 26px; height: 26px; border-radius: 50%; border: 2px solid var(--rule2); background: var(--surface); display: grid; place-items: center; color: var(--ink3); font-size: .72rem; font-weight: 700; position: relative; z-index: 1; }
.step.done .node { background: var(--brand); border-color: var(--brand); color: var(--onbrand); }
.step.attention .node { background: var(--warnbg); border-color: var(--warn); color: var(--warn); }
.step.current .node { border-color: var(--brand); color: var(--brand); box-shadow: 0 0 0 4px var(--brandsoft); }
.step.skipped .node { border-style: dashed; opacity: .6; }
.step .sl { font-size: .84rem; font-weight: 600; margin-top: .4rem; color: var(--ink); } .step .sd { font-size: .74rem; color: var(--ink3); line-height: 1.3; padding-right: .5rem; }
.step.todo .sl, .step.skipped .sl { color: var(--ink3); }

/* ---------- stamp ---------- */
.stamp { display: inline-block; border: 3px double var(--c); color: var(--c); padding: .3rem .95rem; border-radius: 6px; font-family: "IBM Plex Mono", monospace; font-weight: 600; letter-spacing: .14em; text-transform: uppercase; font-size: 1.05rem; transform: rotate(-4deg); animation: stampin .5s cubic-bezier(.2,.8,.2,1) both; opacity: .95; }
.stamp.ok { --c: var(--ok); } .stamp.err { --c: var(--err); } .stamp.warn { --c: var(--warn); } .stamp.info { --c: var(--info); }

/* ---------- empty state ---------- */
.empty { text-align: center; padding: 2.4rem 1rem; background: var(--surface); border: 1px dashed var(--rule2); border-radius: 14px; }
.empty .et { font-family: "Fraunces", Georgia, serif; font-weight: 600; font-size: 1.25rem; margin-top: .8rem; } .empty .eb { color: var(--ink2); max-width: 36rem; margin: .35rem auto 0; }
.empty ol { text-align: left; display: inline-block; margin: 1rem 0 0; color: var(--ink2); line-height: 1.9; padding-left: 1.2rem; }

/* ---------- request cards, queue, doc chips, avatar, brand ---------- */
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] > [data-testid="stMarkdown"] .pri-high) { border-left: 5px solid var(--err) !important; }
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] > [data-testid="stMarkdown"] .pri-medium) { border-left: 5px solid var(--warn) !important; }
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] > [data-testid="stMarkdown"] .pri-low) { border-left: 5px solid var(--ok) !important; }
[data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] .pri-marker) { height: 0; margin: 0 0 -1rem; }
.cc { animation: rise .28s ease both; } .cc .subj { font-family: "Fraunces", "IBM Plex Sans Arabic", Georgia, serif; font-weight: 600; font-size: 1.15rem; color: var(--ink); unicode-bidi: plaintext; margin-bottom: .1rem; }
.cc .meta { color: var(--ink3); font-size: .82rem; margin: 0 0 .35rem; display: flex; gap: .6rem; flex-wrap: wrap; align-items: center; } .cc .meta .ref { color: var(--ink2); }
.rc { animation: rise .28s ease both; animation-delay: var(--d, 0ms); }
.rc .subj { font-family: "Fraunces", "IBM Plex Sans Arabic", Georgia, serif; font-weight: 600; font-size: 1.12rem; color: var(--ink); unicode-bidi: plaintext; }
.rc .meta { color: var(--ink3); font-size: .82rem; margin: .1rem 0 .45rem; display: flex; gap: .6rem; flex-wrap: wrap; align-items: center; }
.rc .meta .ref { color: var(--ink2); } .rc .meta svg { vertical-align: -3px; } .rc .why { color: var(--ink3); font-size: .78rem; }
.rc .snippet { color: var(--ink2); font-size: .93rem; line-height: 1.5; unicode-bidi: plaintext; text-align: start; }
.docchip { display: inline-flex; align-items: center; gap: .5rem; background: var(--inset); border: 1px solid var(--rule); border-radius: 8px; padding: .4rem .7rem; margin: 0 .4rem .4rem 0; font-size: .86rem; }
.docchip svg { color: var(--brand); } .docchip .dm { color: var(--ink3); font-family: "IBM Plex Mono", monospace; font-size: .74rem; }
.avatar { width: 38px; height: 38px; border-radius: 50%; background: var(--brand); color: var(--onbrand); display: grid; place-items: center; font-weight: 600; font-size: .9rem; flex: none; letter-spacing: .02em; }
.usercard { display: flex; align-items: center; gap: .75rem; padding: .7rem .75rem; border: 1px solid var(--rule); border-radius: 12px; background: var(--surface); margin: .2rem 0 1rem; }
.usercard .un { font-weight: 600; line-height: 1.2; color: var(--ink); } .usercard .ur { font-size: .78rem; color: var(--ink3); }
.brandlock { display: flex; align-items: center; gap: .7rem; margin: .2rem 0 1.1rem; }
.brandlock .wm { font-family: "Fraunces", Georgia, serif; font-weight: 600; font-size: 1.5rem; letter-spacing: .08em; color: var(--ink); line-height: 1; }
.brandlock .tg { font-size: .72rem; color: var(--ink3); letter-spacing: .02em; margin-top: 3px; }
.meter { height: 6px; background: var(--rule); border-radius: 99px; overflow: hidden; margin-top: .35rem; }
.meter > i { display: block; height: 100%; background: var(--brand); border-radius: 99px; width: var(--w, 50%); transition: width .5s ease; }
.meter.low > i { background: var(--warn); }
.timeline { border-left: 2px solid var(--rule2); margin-left: .4rem; padding-left: 1.1rem; display: grid; gap: .85rem; }
.tl { position: relative; } .tl::before { content: ""; position: absolute; left: -1.62rem; top: .35rem; width: 11px; height: 11px; border-radius: 50%; background: var(--c, var(--rule2)); border: 2px solid var(--bg); }
.tl .tt { font-weight: 600; color: var(--ink); } .tl .tm { color: var(--ink3); font-size: .8rem; font-family: "IBM Plex Mono", monospace; } .tl .tb { color: var(--ink2); font-size: .92rem; }
.tl.ok { --c: var(--ok); } .tl.err { --c: var(--err); } .tl.warn { --c: var(--warn); } .tl.info { --c: var(--info); }
.note { background: var(--warnbg); border: 1px solid var(--rule); border-radius: 4px 10px 10px 10px; padding: .7rem .95rem; margin-bottom: .6rem; unicode-bidi: plaintext; text-align: start; }
.note .nh { font-size: .78rem; color: var(--ink3); margin-bottom: .2rem; }
.mailhead { background: var(--inset); border: 1px solid var(--rule); border-radius: 10px 10px 0 0; padding: .7rem 1rem; display: grid; grid-template-columns: 4.5rem 1fr; gap: .25rem .8rem; font-size: .9rem; }
.mailhead .k { color: var(--ink3); } .mailhead .v { color: var(--ink); font-weight: 500; }
.sent { display: flex; gap: .8rem; align-items: center; background: var(--okbg); border: 1px solid var(--rule); border-left: 4px solid var(--ok); border-radius: 10px; padding: .7rem 1rem; margin: .5rem 0; }
.agent { display: flex; gap: .8rem; align-items: center; color: var(--ink2); }
.working-bar { height: 3px; background: var(--rule); border-radius: 99px; overflow: hidden; position: relative; } .working-bar::after { content: ""; position: absolute; inset: 0; width: 40%; background: var(--brand); animation: slide 1.3s ease-in-out infinite; }

/* ---------- native widgets ---------- */
button[data-testid^="stBaseButton"] { min-height: 2.5rem; font-weight: 500; letter-spacing: .005em; transition: transform .12s ease, box-shadow .15s ease, background-color .15s ease, border-color .15s ease; }
button[data-testid^="stBaseButton"]:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 6px 14px -8px var(--shadow); }
button[data-testid^="stBaseButton"]:active:not(:disabled) { transform: translateY(0) scale(.985); box-shadow: none; }
button[data-testid^="stBaseButton-primary"] { background: var(--brand); color: var(--onbrand); border: 1px solid var(--brand); }
button[data-testid^="stBaseButton-primary"]:hover:not(:disabled) { background: var(--brand2); border-color: var(--brand2); }
button[data-testid^="stBaseButton-primary"] p, button[data-testid^="stBaseButton-primary"] span { color: var(--onbrand) !important; }
button[data-testid^="stBaseButton-secondary"] { background: var(--surface); color: var(--ink); border: 1px solid var(--rule2); }
button[data-testid^="stBaseButton-secondary"]:hover:not(:disabled) { border-color: var(--brand); color: var(--brand); }
button[data-testid^="stBaseButton"]:disabled { opacity: .5; cursor: not-allowed; }
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div { background: var(--surface) !important; border-color: var(--rule2) !important; border-radius: 8px !important; transition: border-color .15s ease, box-shadow .15s ease; }
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within, [data-baseweb="select"] > div:focus-within { border-color: var(--brand) !important; box-shadow: 0 0 0 3px var(--brandsoft); }
[data-baseweb="input"] input, [data-baseweb="textarea"] textarea { color: var(--ink) !important; -webkit-text-fill-color: var(--ink) !important; }
[data-testid="stWidgetLabel"] p { font-weight: 500; color: var(--ink2); font-size: .88rem; }
[data-testid="stCheckbox"] label span[data-baseweb="checkbox"] > div:first-child { border-radius: 5px; }
[data-testid="stForm"] { border: 1px solid var(--rule); background: var(--surface); border-radius: 12px; padding: 1.1rem 1.2rem; }
[data-testid="stExpander"] { border: 1px solid var(--rule) !important; border-radius: 12px !important; background: var(--surface); }
[data-testid="stExpander"] summary { font-weight: 500; }
[data-testid="stFileUploaderDropzone"] { border: 1.5px dashed var(--rule2); background: var(--inset); border-radius: 12px; transition: border-color .15s ease, background .15s ease; }
[data-testid="stFileUploaderDropzone"]:hover { border-color: var(--brand); background: var(--brandsoft); }
[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 12px; }
/* tabs */
[data-baseweb="tab-list"] { gap: .4rem; border-bottom: 1px solid var(--rule); }
button[data-baseweb="tab"] { padding: .7rem .9rem; color: var(--ink2); font-weight: 500; transition: color .15s ease, background .15s ease; border-radius: 8px 8px 0 0; }
button[data-baseweb="tab"]:hover { background: var(--scrim); color: var(--ink); }
button[data-baseweb="tab"][aria-selected="true"] { color: var(--brand); font-weight: 600; }
[data-baseweb="tab-highlight"] { background: var(--brand) !important; height: 3px !important; border-radius: 3px 3px 0 0; }
[data-baseweb="tab-border"] { display: none; }
/* alerts (st.info/success/warning/error) -> callouts */
[data-testid="stAlert"] { border-radius: 10px; border: 1px solid var(--rule); border-left: 4px solid var(--info); background: var(--infobg); color: var(--ink); }
[data-testid="stAlert"]:has([data-testid="stAlertContentSuccess"]) { border-left-color: var(--ok); background: var(--okbg); }
[data-testid="stAlert"]:has([data-testid="stAlertContentWarning"]) { border-left-color: var(--warn); background: var(--warnbg); }
[data-testid="stAlert"]:has([data-testid="stAlertContentError"]) { border-left-color: var(--err); background: var(--errbg); }
[data-testid="stAlert"] p { color: var(--ink); }
/* metrics */
[data-testid="stMetric"] { background: var(--surface); border: 1px solid var(--rule); border-radius: 12px; padding: .8rem 1rem; }
[data-testid="stMetricLabel"] p { font-size: .72rem; letter-spacing: .1em; text-transform: uppercase; color: var(--ink3); font-weight: 600; }
[data-testid="stMetricValue"] { font-family: "Fraunces", Georgia, serif; font-weight: 600; font-variant-numeric: tabular-nums; font-size: 1.7rem; }
[data-testid="stMetricValue"] > div { white-space: normal !important; overflow: visible !important; text-overflow: clip !important; line-height: 1.2; }
/* spinner + toast */
[data-testid="stSpinner"] { background: var(--surface); border: 1px solid var(--rule); border-left: 4px solid var(--brand); border-radius: 10px; padding: .75rem 1rem; color: var(--ink2); }
[data-testid="stToast"] { background: var(--surface); border: 1px solid var(--rule2); border-left: 4px solid var(--brand); border-radius: 10px; box-shadow: 0 14px 30px -14px var(--shadow); color: var(--ink); animation: rise .25s ease both; }
/* images (document pages) as sheets of paper */
[data-testid="stImage"] img { border: 1px solid var(--rule2); border-radius: 4px; box-shadow: 0 14px 28px -18px var(--shadow); background: #fff; }
/* scrollbars */
* { scrollbar-width: thin; scrollbar-color: var(--rule2) transparent; }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { background: var(--side); border-right: 1px solid var(--rule); }
[data-testid="stSidebar"] [data-testid="stRadioGroup"] { gap: .15rem; }
[data-testid="stSidebar"] [data-testid="stRadioOption"] { position: relative; display: flex; align-items: center; padding: .55rem .75rem .55rem .9rem; border-radius: 8px; cursor: pointer; transition: background .15s ease, color .15s ease; color: var(--ink2); width: 100%; }
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div { display: flex; align-items: center; gap: .7rem; }
[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child { display: none; }
[data-testid="stSidebar"] [data-testid="stRadioOption"]::before { content: ""; order: -1; width: 18px; height: 18px; margin-right: .7rem; background-color: currentColor; -webkit-mask-size: contain; mask-size: contain; -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat; flex: none; }
[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover { background: var(--scrim); color: var(--ink); }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] { background: var(--surface); color: var(--brand); box-shadow: 0 1px 0 var(--rule), 0 0 0 1px var(--rule); }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p { font-weight: 600; }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"]::after { content: ""; position: absolute; left: -9px; top: 24%; bottom: 24%; width: 4px; border-radius: 4px; background: var(--err); }
[data-testid="stSidebar"] [data-testid="stRadioOption"] p { color: inherit; margin: 0; }
/* horizontal radio in the main area = segmented control */
[data-testid="stMain"] [data-testid="stRadioGroup"] { gap: 0; background: var(--inset); border: 1px solid var(--rule2); border-radius: 9px; padding: 3px; width: fit-content; }
[data-testid="stMain"] [data-testid="stRadioOption"] { padding: .28rem .9rem; border-radius: 7px; margin: 0; cursor: pointer; transition: background .15s ease, box-shadow .15s ease; }
[data-testid="stMain"] [data-testid="stRadioOption"] > div > div:first-child { display: none; }
[data-testid="stMain"] [data-testid="stRadioOption"][data-selected="true"] { background: var(--surface); box-shadow: 0 1px 2px var(--shadow); }
[data-testid="stMain"] [data-testid="stRadioOption"][data-selected="true"] p { font-weight: 600; color: var(--brand); }

/* ---------- login ---------- */
.loginpanel { background: linear-gradient(160deg, #123A34 0%, #17463F 60%, #1F6B5E 100%); color: #FBF8F1; border-radius: 18px; padding: 2.6rem 2.4rem; min-height: 520px; position: relative; overflow: hidden; }
.loginpanel::before { content: ""; position: absolute; inset: 0; background: repeating-linear-gradient(0deg, transparent 0 31px, rgba(251,248,241,.07) 31px 32px); }
.loginpanel > * { position: relative; }
.loginpanel h2 { font-family: "Fraunces", Georgia, serif; font-weight: 600; font-size: 2.1rem; line-height: 1.2; color: #FBF8F1; margin: 2.4rem 0 .8rem; }
.loginpanel .lead { color: rgba(251,248,241,.82); font-size: 1.02rem; line-height: 1.6; max-width: 26rem; }
.loginpanel ul { list-style: none !important; padding: 0 !important; margin: 2rem 0 0 !important; display: grid; gap: .8rem; }
.loginpanel li { margin: 0 !important; padding: 0 !important; }
.loginpanel li { display: flex; gap: .7rem; align-items: flex-start; color: rgba(251,248,241,.9); font-size: .94rem; }
.loginpanel li svg { flex: none; margin-top: 2px; color: #9FE0CD; }
.loginpanel .brandrow { display: flex; align-items: center; gap: .8rem; }
.loginpanel .wm { font-family: "Fraunces", Georgia, serif; font-weight: 600; letter-spacing: .1em; font-size: 1.6rem; color: #FBF8F1; }
.demo { margin-top: 1rem; padding: .75rem 1rem; border: 1px dashed var(--rule2); border-radius: 10px; color: var(--ink2); font-size: .85rem; background: var(--inset); }
.demo b { color: var(--ink); } .demo code { background: var(--surface); padding: .05rem .35rem; border-radius: 4px; border: 1px solid var(--rule); }

/* ---------- responsive ---------- */
@media (max-width: 900px) {
  .block-container, [data-testid="stMainBlockContainer"] { padding: 1.4rem 1rem 4rem; }
  .ph h1 { font-size: 1.7rem; } .stat .val { font-size: 2.1rem; }
  .stepper { flex-direction: column; gap: .5rem; } .step { min-width: 0; display: grid; grid-template-columns: 34px 1fr; column-gap: .6rem; }
  .step::before { display: none; } .step .node { grid-row: span 2; }
  .loginpanel { min-height: 0; padding: 1.6rem 1.4rem; } .loginpanel h2 { margin-top: 1.2rem; font-size: 1.6rem; }
  .mailhead { grid-template-columns: 3.6rem 1fr; }
}
"""


ALIVE_CSS = """
/* ======================= v2 "Sunlit Sand": alive, warm, colourful ======================= */
.stApp { background-color: var(--bg);
  background-image: radial-gradient(820px 520px at 6% -6%, color-mix(in srgb, var(--coral) 17%, transparent), transparent 62%),
                    radial-gradient(760px 520px at 100% 0%, color-mix(in srgb, var(--teal) 15%, transparent), transparent 58%),
                    radial-gradient(900px 560px at 72% 112%, color-mix(in srgb, var(--sun) 20%, transparent), transparent 62%);
  background-attachment: fixed; }
html, body, .stApp { font-family: "Nunito", "IBM Plex Sans Arabic", system-ui, sans-serif; }
.ph h1 { font-weight: 700; font-size: 2.45rem; letter-spacing: -.02em; }
.ph h1::after { content: ""; display: block; width: 74px; height: 7px; margin-top: .5rem; border-radius: 99px; background: linear-gradient(90deg, var(--coral), var(--sun), var(--leaf), var(--sky)); }
.ph .eyebrow { color: var(--coral); font-weight: 800; letter-spacing: .16em; }
.sec { font-weight: 700; font-size: 1.4rem; }
.sec::before { content: ""; width: 12px; height: 12px; border-radius: 50%; background: var(--coral); box-shadow: 14px 0 0 -2px var(--sun), 26px 0 0 -4px var(--teal); margin-right: 1.6rem; flex: none; }
.sec::after { background: linear-gradient(90deg, var(--rule2), transparent); height: 2px; }
/* cards: soft, rounded, a little lift */
.panel, .check, .callout, .tw, .stepper, .docchip, .usercard, .sent, .note, [data-testid="stExpander"], [data-testid="stForm"], [data-testid="stMetric"], .empty {
  border-radius: 18px !important; box-shadow: 0 8px 22px -16px var(--shadow); }
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] > [data-testid="stMarkdown"] .rc), [data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] > [data-testid="stMarkdown"] .pri-marker) { box-shadow: 0 10px 26px -18px var(--shadow); transition: transform .2s cubic-bezier(.3,1.4,.5,1), box-shadow .2s ease; }
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] > [data-testid="stMarkdown"] .pri-marker):hover { transform: translateY(-3px) rotate(-.15deg); box-shadow: 0 18px 34px -18px var(--shadow); }
/* stat cards: each its own colour */
.stat { border: 0 !important; border-radius: 22px; position: relative; overflow: hidden; color: var(--ink);
  background: linear-gradient(145deg, color-mix(in srgb, var(--accent) 26%, var(--surface)) 0%, color-mix(in srgb, var(--accent) 9%, var(--surface)) 100%);
  box-shadow: 0 14px 28px -18px var(--accent); transition: transform .25s cubic-bezier(.3,1.5,.5,1), box-shadow .25s ease; }
.stat::after { content: ""; position: absolute; right: -26px; top: -26px; width: 96px; height: 96px; border-radius: 50%; background: color-mix(in srgb, var(--accent) 30%, transparent); }
.stat > * { position: relative; z-index: 1; }
.stat:hover { transform: translateY(-4px) scale(1.015); box-shadow: 0 22px 36px -18px var(--accent); }
.stat .val { font-size: 3rem; color: color-mix(in srgb, var(--accent) 62%, var(--ink)); font-weight: 700; }
.stat .lbl { color: color-mix(in srgb, var(--accent) 45%, var(--ink2)); font-weight: 800; }
/* chips: bold little pills */
.chip { font-weight: 800; border-radius: 999px; padding: .2rem .72rem; border: 1px solid color-mix(in srgb, currentColor 22%, transparent); }
/* buttons: pills with colour and bounce */
button[data-testid^="stBaseButton"] { border-radius: 999px !important; font-weight: 700; transition: transform .18s cubic-bezier(.3,1.6,.5,1), box-shadow .2s ease, filter .2s ease; }
button[data-testid^="stBaseButton"]:hover:not(:disabled) { transform: translateY(-2px) scale(1.02); }
button[data-testid^="stBaseButton-primary"] { background: linear-gradient(135deg, var(--teal), var(--leaf)) !important; border: 0 !important; box-shadow: 0 10px 22px -10px var(--teal); }
button[data-testid^="stBaseButton-primary"]:hover:not(:disabled) { filter: brightness(1.06) saturate(1.1); box-shadow: 0 16px 28px -10px var(--teal); }
button[data-testid^="stBaseButton-secondary"] { border: 2px solid color-mix(in srgb, var(--coral) 45%, var(--rule2)) !important; background: var(--surface) !important; }
button[data-testid^="stBaseButton-secondary"]:hover:not(:disabled) { border-color: var(--coral) !important; color: var(--coral) !important; background: color-mix(in srgb, var(--coral) 8%, var(--surface)) !important; }
button[data-testid^="stBaseButton"]:focus:not(:focus-visible) { box-shadow: none !important; outline: none !important; }
button[data-testid^="stBaseButton"]:focus-visible { outline: 3px solid color-mix(in srgb, var(--teal) 55%, transparent) !important; outline-offset: 2px; }
/* password fields: exactly ONE eye. Edge/IE draw their own reveal icon on top of Streamlit's: hide it; keep Streamlit's visible in every theme */
input[type="password"]::-ms-reveal, input[type="password"]::-ms-clear { display: none !important; }
[data-testid="stTextInput"] button[kind="borderless"], [data-testid="stTextInput"] button[kind="borderlessIcon"], [data-baseweb="input"] button { color: var(--ink2) !important; background: transparent !important; opacity: 1 !important; }
[data-baseweb="input"] button svg { color: var(--ink2) !important; fill: var(--ink2) !important; width: 1.1rem; height: 1.1rem; }
/* inputs */
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div { border-radius: 14px !important; border: 2px solid var(--rule) !important; }
[data-baseweb="input"]:focus-within, [data-baseweb="textarea"]:focus-within, [data-baseweb="select"] > div:focus-within { border-color: var(--teal) !important; box-shadow: 0 0 0 4px color-mix(in srgb, var(--teal) 20%, transparent) !important; }
/* tabs */
button[data-baseweb="tab"] { border-radius: 14px 14px 0 0; font-weight: 700; }
button[data-baseweb="tab"][aria-selected="true"] { color: var(--coral); background: color-mix(in srgb, var(--coral) 9%, transparent); }
[data-baseweb="tab-highlight"] { background: linear-gradient(90deg, var(--coral), var(--sun)) !important; height: 4px !important; }
/* sidebar: a warm gradient, a coloured active pill */
[data-testid="stSidebar"] { background: linear-gradient(180deg, color-mix(in srgb, var(--sun) 22%, var(--side)) 0%, var(--side) 38%, color-mix(in srgb, var(--coral) 10%, var(--side)) 100%); }
[data-testid="stSidebar"] [data-testid="stRadioOption"] { border-radius: 14px; font-weight: 700; }
[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover { transform: translateX(3px); background: var(--scrim); }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] { background: var(--surface); color: var(--ink); box-shadow: 0 8px 18px -12px var(--shadow), inset 0 0 0 2px var(--rule); }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"]::after { background: linear-gradient(180deg, var(--coral), var(--sun)); left: -10px; }
[data-testid="stSidebar"] [data-testid="stRadioOption"]::before { transition: transform .25s cubic-bezier(.3,1.6,.5,1); }
[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover::before { transform: rotate(-10deg) scale(1.2); }
.avatar { background: linear-gradient(135deg, var(--coral), var(--sun)); color: #fff; box-shadow: 0 6px 14px -6px var(--coral); }
.brandlock .wm { font-weight: 700; color: var(--ink); }
/* stepper, checks, banners */
.step.done .node { background: linear-gradient(135deg, var(--teal), var(--leaf)); border-color: transparent; }
.step.done::before { background: linear-gradient(90deg, var(--teal), var(--leaf)); height: 3px; }
.step.current .node { border-color: var(--coral); color: var(--coral); box-shadow: 0 0 0 5px color-mix(in srgb, var(--coral) 20%, transparent); animation: pulse2 1.8s ease-in-out infinite; }
@keyframes pulse2 { 0%,100% { box-shadow: 0 0 0 4px color-mix(in srgb, var(--coral) 24%, transparent); } 50% { box-shadow: 0 0 0 9px transparent; } }
.check { background: color-mix(in srgb, var(--c) 7%, var(--surface)); border-left-width: 6px; }
.banner { background: linear-gradient(100deg, color-mix(in srgb, var(--c) 16%, var(--surface)), var(--surface)); border-radius: 18px; }
.callout { background: color-mix(in srgb, var(--c, var(--brand)) 10%, var(--surface)); }
.lt th { background: color-mix(in srgb, var(--sun) 24%, var(--inset)); color: var(--ink2); font-weight: 800; }
.lt tbody tr:hover { background: color-mix(in srgb, var(--sun) 14%, transparent); }
.lt tr.tot td { background: color-mix(in srgb, var(--teal) 10%, var(--inset)); border-top-color: var(--teal); }
.principle { border: 2px dashed color-mix(in srgb, var(--teal) 45%, var(--rule2)); border-radius: 18px; background: color-mix(in srgb, var(--teal) 7%, var(--surface)); }
.principle svg { color: var(--teal); }
.demo { border: 2px dashed color-mix(in srgb, var(--sun) 60%, var(--rule2)); background: color-mix(in srgb, var(--sun) 12%, var(--surface)); border-radius: 16px; }
.meter { height: 9px; background: color-mix(in srgb, var(--sun) 25%, var(--rule)); } .meter > i { background: linear-gradient(90deg, var(--teal), var(--leaf)); }
.meter.low > i { background: linear-gradient(90deg, var(--coral), var(--sun)); }
.tl::before { border-color: var(--surface); box-shadow: 0 0 0 2px var(--c, var(--rule2)); }
.note { background: color-mix(in srgb, var(--sun) 24%, var(--surface)); transform: rotate(-.4deg); }
.stamp { font-size: 1.15rem; }
.empty { background: radial-gradient(500px 220px at 50% 0%, color-mix(in srgb, var(--sun) 22%, transparent), transparent 70%), var(--surface); border: 2px dashed var(--rule2) !important; }
[data-testid="stAlert"] { border-radius: 16px; border-left-width: 6px; }
[data-testid="stMetric"] { background: linear-gradient(145deg, color-mix(in srgb, var(--sky) 12%, var(--surface)), var(--surface)); }
[data-testid="stToast"] { border-radius: 16px; border-left: 6px solid var(--coral); }
[data-testid="stImage"] img { border-radius: 8px; }
/* login: a sunrise */
.loginpanel { background: linear-gradient(150deg, #0B756D 0%, #139488 38%, #2BB3A0 62%, #F4A56E 100%); background-size: 160% 160%; animation: sunrise 14s ease-in-out infinite; border-radius: 28px; box-shadow: 0 30px 60px -28px rgba(15,139,127,.75); }
@keyframes sunrise { 0%,100% { background-position: 0% 40%; } 50% { background-position: 100% 60%; } }
.loginpanel::before { background: repeating-linear-gradient(0deg, transparent 0 31px, rgba(255,249,238,.10) 31px 32px); }
.loginpanel li svg { color: #FFE9A8; }
@media (prefers-reduced-motion: reduce) { .loginpanel, .step.current .node { animation: none !important; } }
"""


def inject_css() -> None:
    mode = theme_mode()
    from frontend.i18n import direction_css
    forced = FORCED_CSS if mode != os_mode() else ""
    st.markdown(f"<style>{_vars(mode)}{BASE_CSS}{ALIVE_CSS}{_nav_icon_css()}{forced}</style>{direction_css()}", unsafe_allow_html=True)
