"""ACORA design system: "The Ledger Desk".

Tokens (Paper / Ink), motion, and the restyling of every native Streamlit widget. Fonts, base colours and radii come from
.streamlit/config.toml (native light/dark themes); this file adds what config cannot express. All custom components read
the CSS variables below, so they follow whichever theme is active (Settings -> Theme, or the OS).
"""
import streamlit as st

from frontend import icons

TOKENS = {
    "light": dict(
        bg="#F4F0E8", surface="#FFFDF9", inset="#FAF6EE", ink="#1B2430", ink2="#4A5565", ink3="#5F6978",
        rule="#DDD5C5", rule2="#C9BFAA", brand="#17463F", brand2="#1F6B5E", brandsoft="#E3EFEA", onbrand="#FBF8F1",
        ok="#1E6B3A", okbg="#E4F2E7", warn="#8A5600", warnbg="#FCF1D8", err="#B3261E", errbg="#FBE9E6",
        rev="#5B3FA0", revbg="#EEE8F8", info="#1F4E8C", infobg="#E6EEF8", neutral="#4A5565", neutralbg="#ECE7DB",
        side="#EAE3D4", sideink="#1B2430", shadow="rgba(27,36,48,.16)", scrim="rgba(27,36,48,.06)"),
    "dark": dict(
        bg="#0F141B", surface="#161D26", inset="#1B2430", ink="#ECE7DB", ink2="#B5BDC9", ink3="#8E98A6",
        rule="#2A3442", rule2="#3A4657", brand="#5BC0A8", brand2="#7AD3BD", brandsoft="#123630", onbrand="#0B1016",
        ok="#6FCB8C", okbg="#12301F", warn="#E3B04B", warnbg="#33270D", err="#F0867D", errbg="#3A1714",
        rev="#B7A2EA", revbg="#271F3F", info="#8DB6EA", infobg="#15263D", neutral="#B5BDC9", neutralbg="#232D3A",
        side="#0B1016", sideink="#ECE7DB", shadow="rgba(0,0,0,.55)", scrim="rgba(255,255,255,.04)"),
}

NAV_ICONS = ["dashboard", "inbox", "folder", "file", "audit", "chart", "chat"]   # one per page, in PAGES order


def theme_mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:  # noqa: BLE001  bare mode / old runtime
        return "light"


def _vars(mode: str) -> str:
    return ":root{" + "".join(f"--{k}:{v};" for k, v in TOKENS[mode].items()) + "}"


def _nav_icon_css() -> str:
    out = []
    for i, name in enumerate(NAV_ICONS, start=1):
        uri = icons.data_uri(name)
        out.append(f'[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div:nth-child({i}) [data-testid="stRadioOption"]::before{{-webkit-mask-image:url({uri});mask-image:url({uri});}}')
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
.ph h1 { font-family: "Source Serif 4", "IBM Plex Sans Arabic", Georgia, serif; font-weight: 600; font-size: 2.15rem; line-height: 1.15; margin: 0; padding: 0; }
.ph p { color: var(--ink2); margin: .45rem 0 0; font-size: .98rem; }
.ph .titlerow { display: flex; align-items: baseline; gap: .8rem; flex-wrap: wrap; }
.ph .ref { font-size: .92rem; color: var(--ink3); }
.sec { display: flex; align-items: center; gap: .6rem; margin: 2.1rem 0 .8rem; font-family: "Source Serif 4", Georgia, serif; font-weight: 600; font-size: 1.28rem; color: var(--ink); }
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
.stat .val { font-family: "Source Serif 4", Georgia, serif; font-weight: 600; font-size: 2.6rem; line-height: 1.1; margin-top: .35rem; font-variant-numeric: tabular-nums lining-nums; color: var(--ink); }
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
.lt .qt { font-family: "Source Serif 4", Georgia, serif; font-style: italic; color: var(--ink2); max-width: 28rem; unicode-bidi: plaintext; }
.lt tr.tot td { border-top: 4px double var(--ink); font-weight: 600; background: var(--inset); }

/* ---------- verification checks ---------- */
.checks { display: grid; gap: .45rem; }
.check { display: flex; gap: .75rem; align-items: flex-start; background: var(--surface); border: 1px solid var(--rule); border-left: 4px solid var(--c); border-radius: 8px; padding: .62rem .9rem; animation: rise .24s ease both; animation-delay: var(--d, 0ms); }
.check .ci { color: var(--c); flex: none; margin-top: 2px; } .check .doc { color: var(--ink3); font-size: .82rem; font-family: "IBM Plex Mono", monospace; }
.check.err { --c: var(--err); } .check.warn { --c: var(--warn); } .check.info { --c: var(--info); } .check.ok { --c: var(--ok); }
.banner { display: flex; align-items: center; gap: 1rem; padding: 1rem 1.3rem; border-radius: 12px; border: 1px solid var(--rule); background: var(--surface); border-left: 6px solid var(--c); margin-bottom: 1rem; }
.banner .bt { font-family: "Source Serif 4", Georgia, serif; font-weight: 600; font-size: 1.35rem; color: var(--ink); } .banner .bs { color: var(--ink2); font-size: .9rem; }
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
.empty .et { font-family: "Source Serif 4", Georgia, serif; font-weight: 600; font-size: 1.25rem; margin-top: .8rem; } .empty .eb { color: var(--ink2); max-width: 36rem; margin: .35rem auto 0; }
.empty ol { text-align: left; display: inline-block; margin: 1rem 0 0; color: var(--ink2); line-height: 1.9; padding-left: 1.2rem; }

/* ---------- request cards, queue, doc chips, avatar, brand ---------- */
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] > [data-testid="stMarkdown"] .pri-high) { border-left: 5px solid var(--err) !important; }
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] > [data-testid="stMarkdown"] .pri-medium) { border-left: 5px solid var(--warn) !important; }
[data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] > [data-testid="stMarkdown"] .pri-low) { border-left: 5px solid var(--ok) !important; }
[data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] .pri-marker) { height: 0; margin: 0 0 -1rem; }
.rc { animation: rise .28s ease both; animation-delay: var(--d, 0ms); }
.rc .subj { font-family: "Source Serif 4", "IBM Plex Sans Arabic", Georgia, serif; font-weight: 600; font-size: 1.12rem; color: var(--ink); unicode-bidi: plaintext; }
.rc .meta { color: var(--ink3); font-size: .82rem; margin: .1rem 0 .45rem; display: flex; gap: .6rem; flex-wrap: wrap; align-items: center; }
.rc .meta .ref { color: var(--ink2); } .rc .meta svg { vertical-align: -3px; } .rc .why { color: var(--ink3); font-size: .78rem; }
.rc .snippet { color: var(--ink2); font-size: .93rem; line-height: 1.5; unicode-bidi: plaintext; text-align: start; }
.docchip { display: inline-flex; align-items: center; gap: .5rem; background: var(--inset); border: 1px solid var(--rule); border-radius: 8px; padding: .4rem .7rem; margin: 0 .4rem .4rem 0; font-size: .86rem; }
.docchip svg { color: var(--brand); } .docchip .dm { color: var(--ink3); font-family: "IBM Plex Mono", monospace; font-size: .74rem; }
.avatar { width: 38px; height: 38px; border-radius: 50%; background: var(--brand); color: var(--onbrand); display: grid; place-items: center; font-weight: 600; font-size: .9rem; flex: none; letter-spacing: .02em; }
.usercard { display: flex; align-items: center; gap: .75rem; padding: .7rem .75rem; border: 1px solid var(--rule); border-radius: 12px; background: var(--surface); margin: .2rem 0 1rem; }
.usercard .un { font-weight: 600; line-height: 1.2; color: var(--ink); } .usercard .ur { font-size: .78rem; color: var(--ink3); }
.brandlock { display: flex; align-items: center; gap: .7rem; margin: .2rem 0 1.1rem; }
.brandlock .wm { font-family: "Source Serif 4", Georgia, serif; font-weight: 600; font-size: 1.5rem; letter-spacing: .08em; color: var(--ink); line-height: 1; }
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
[data-testid="stMetricValue"] { font-family: "Source Serif 4", Georgia, serif; font-weight: 600; font-variant-numeric: tabular-nums; font-size: 1.7rem; }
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
.loginpanel h2 { font-family: "Source Serif 4", Georgia, serif; font-weight: 600; font-size: 2.1rem; line-height: 1.2; color: #FBF8F1; margin: 2.4rem 0 .8rem; }
.loginpanel .lead { color: rgba(251,248,241,.82); font-size: 1.02rem; line-height: 1.6; max-width: 26rem; }
.loginpanel ul { list-style: none !important; padding: 0 !important; margin: 2rem 0 0 !important; display: grid; gap: .8rem; }
.loginpanel li { margin: 0 !important; padding: 0 !important; }
.loginpanel li { display: flex; gap: .7rem; align-items: flex-start; color: rgba(251,248,241,.9); font-size: .94rem; }
.loginpanel li svg { flex: none; margin-top: 2px; color: #9FE0CD; }
.loginpanel .brandrow { display: flex; align-items: center; gap: .8rem; }
.loginpanel .wm { font-family: "Source Serif 4", Georgia, serif; font-weight: 600; letter-spacing: .1em; font-size: 1.6rem; color: #FBF8F1; }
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


def inject_css() -> None:
    mode = theme_mode()
    from frontend.i18n import direction_css
    st.markdown(f"<style>{_vars(mode)}{BASE_CSS}{_nav_icon_css()}</style>{direction_css()}", unsafe_allow_html=True)
