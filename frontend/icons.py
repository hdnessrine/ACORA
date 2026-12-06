"""Hand-drawn 24x24 line icons (stroke-based, inherit currentColor). One icon family for the whole app."""
import base64

PATHS = {
    "dashboard": "M3 3h8v8H3z M13 3h8v5h-8z M13 10h8v11h-8z M3 13h8v8H3z",
    "inbox": "M3 13l3-8h12l3 8v6a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z M3 13h5l1 3h6l1-3h5",
    "file": "M6 3h8l5 5v13H6z M14 3v5h5 M9 13h6 M9 17h6",
    "audit": "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z M8.5 12l2.5 2.5 4.5-5",
    "check": "M5 12.5l4.5 4.5L19 7.5",
    "alert": "M12 4l9 16H3z M12 10v4 M12 17.2v.1",
    "clock": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 7v5l3 2",
    "lock": "M6 11h12v9H6z M8.5 11V8a3.5 3.5 0 0 1 7 0v3",
    "mail": "M3 6h18v12H3z M3 7l9 6 9-6",
    "search": "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14z M20 20l-4-4",
    "user": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4 21c.8-4 4-6 8-6s7.2 2 8 6",
    "upload": "M12 16V4 M7 9l5-5 5 5 M4 20h16",
    "clip": "M20 11l-8.5 8.5a5 5 0 0 1-7-7L13 4a3.3 3.3 0 0 1 4.7 4.7L9.5 17a1.7 1.7 0 0 1-2.4-2.4L14.5 7",
    "arrow": "M5 12h14 M13 6l6 6-6 6",
    "help": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 1-1 1.7 M12 17v.1",
    "x": "M6 6l12 12 M18 6L6 18",
    "gear": "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M12 2v3 M12 19v3 M2 12h3 M19 12h3 M5 5l2 2 M17 17l2 2 M19 5l-2 2 M7 17l-2 2",
    "folder": "M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z",
    "chart": "M4 20V4 M4 20h16 M8 16v-5 M13 16V8 M18 16v-8",
    "chat": "M4 5h16v11H9l-5 4z M8 9h8 M8 12h5",
    "info": "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 11v5 M12 7.8v.1",
}


def svg(name: str, size: int = 18, stroke: float = 1.7, cls: str = "") -> str:
    return (f'<svg class="ic {cls}" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="{PATHS[name]}"/></svg>')


def data_uri(name: str, stroke: float = 1.7) -> str:
    """For CSS mask-image: the icon takes the colour of `background-color`."""
    raw = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="{stroke}" '
           f'stroke-linecap="round" stroke-linejoin="round"><path d="{PATHS[name]}"/></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(raw.encode()).decode()


LOGO_MARK = ('<svg class="logo" width="38" height="38" viewBox="0 0 256 256" aria-hidden="true"><defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1">'
             '<stop offset="0" stop-color="#0F8B7F"/><stop offset="1" stop-color="#46BE96"/></linearGradient></defs><rect width="256" height="256" rx="66" fill="url(#lg)"/>'
             '<path d="M70 200L128 60L186 200" fill="none" stroke="#FFF9EE" stroke-width="22" stroke-linecap="round" stroke-linejoin="round"/>'
             '<path d="M96 154h64" stroke="#FFB347" stroke-width="12" stroke-linecap="round"/><path d="M90 178h76" stroke="#FF7A59" stroke-width="12" stroke-linecap="round"/></svg>')

EMPTY_SHEET = ('<svg width="120" height="96" viewBox="0 0 120 96" fill="none" aria-hidden="true"><rect x="18" y="8" width="72" height="80" rx="6" '
               'fill="var(--surface)" stroke="var(--rule2)" stroke-width="1.5"/><path d="M30 28h48M30 40h48M30 52h30" stroke="var(--rule2)" '
               'stroke-width="1.5" stroke-linecap="round"/><path d="M30 70h30" stroke="var(--brand)" stroke-width="2" stroke-linecap="round"/>'
               '<path d="M30 76h30" stroke="var(--brand)" stroke-width="2" stroke-linecap="round"/><circle cx="92" cy="66" r="16" '
               'fill="var(--brandsoft)" stroke="var(--brand)" stroke-width="1.5"/><path d="M85 66l5 5 9-10" stroke="var(--brand)" '
               'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>')


LOGO_MARK_LIGHT = ('<svg class="logo" width="38" height="38" viewBox="0 0 256 256" aria-hidden="true"><rect width="256" height="256" rx="58" '
                   'fill="#FBF8F1"/><path d="M72 196L128 64L184 196" fill="none" stroke="#0F8B7F" stroke-width="20" stroke-linecap="round" '
                   'stroke-linejoin="round"/><path d="M96 152h64M92 174h72" stroke="#0F8B7F" stroke-width="10" stroke-linecap="round"/></svg>')
