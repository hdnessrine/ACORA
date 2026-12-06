"""Records the 2-3 minute backup demo video from the REAL running app (headless Chrome, on-screen captions).

    python -m tools.record_demo            # starts its own Streamlit on a fresh temporary database
Output: docs/ACORA_backup_demo.webm   (silent: captions explain each step; narrate over it if you like)
Needs: Chrome, playwright (pip install playwright), the Claude Code login (the processing step calls real Claude).
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PORT = 8597
CAPTION_JS = """(t) => { let d = document.getElementById('acora-cap');
  if (!d) { d = document.createElement('div'); d.id = 'acora-cap';
    d.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:2147483647;background:rgba(11,31,58,.94);color:#fff;'
      + 'font:600 22px Segoe UI,Arial;padding:14px 28px;text-align:center;letter-spacing:.2px'; document.body.appendChild(d); }
  d.textContent = t; }"""


def jsclick(locator) -> None:
    """Click through the DOM: immune to Streamlit's sticky header covering the element."""
    locator.first.scroll_into_view_if_needed()
    locator.first.evaluate("e => e.click()")


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    env = dict(os.environ, ACORA_DB_PATH=str(tmp / "video.db"), ACORA_DEMO_MODE="true", PYTHONIOENCODING="utf-8")
    server = subprocess.Popen([sys.executable, "-m", "streamlit", "run", "main.py", "--server.port", str(PORT),
                               "--server.headless", "true", "--browser.gatherUsageStats", "false"],
                              cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(8)
    out_dir = tmp / "video"
    pg = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome")
            ctx = browser.new_context(viewport={"width": 1280, "height": 720}, record_video_dir=str(out_dir),
                                      record_video_size={"width": 1280, "height": 720})
            pg = ctx.new_page()
            cap = lambda text, secs=2.5: (pg.evaluate(CAPTION_JS, text), pg.wait_for_timeout(int(secs * 1000)))   # noqa: E731
            pg.goto(f"http://localhost:{PORT}")
            pg.wait_for_selector("text=Sign in", timeout=30000)
            cap("ACORA: AI assistant for accountants. The accountant always decides. (fictitious data)", 3)
            pg.locator("input[type=text]").first.fill("amira"); pg.locator("input[type=password]").first.fill("acora-demo-2026")
            cap("Real login: hashed passwords, lockout, session expiry")
            jsclick(pg.get_by_role("button", name="Sign in")); pg.wait_for_selector("text=Dashboard", timeout=30000)
            jsclick(pg.get_by_text("Inbox", exact=True)); pg.wait_for_selector("text=Incoming requests", timeout=20000)
            cap("Clients email their documents. Here: the firm mailbox (6 fictitious emails)")
            jsclick(pg.get_by_role("button", name="Load demo inbox")); pg.wait_for_selector("text=simulated messages received", timeout=30000)
            cap("5 real RFC-822 emails imported, never twice (Message-ID)")
            jsclick(pg.get_by_role("button", name="Process new requests"))
            cap("ACORA processes the requests in parallel: understand, read, extract, verify, draft (real Claude, real time)", 4)
            pg.wait_for_selector("text=/Processed \d+ request/", timeout=300000)
            cap("Done. Priorities with reasons: errors first")
            pg.get_by_placeholder("Reference, subject or text").fill("garage"); pg.keyboard.press("Enter"); pg.wait_for_timeout(2500)
            jsclick(pg.locator(".stButton button", has_text="Open")); pg.wait_for_selector("text=ACORA AI understanding", timeout=30000)
            cap("Wrong invoice detected: HT + VAT does not equal TTC. ACORA never says 'fraud'", 4)
            jsclick(pg.get_by_role("tab", name="Extracted data"))
            cap("Every value shows its source page and quote, and whether it matches the document", 4)
            jsclick(pg.get_by_role("tab", name="Client reply"))
            cap("Drafted reply to the client, from verified facts only. Nothing is sent without approval", 4)
            jsclick(pg.get_by_role("tab", name="Accountant approval"))
            cap("The human gate: reason required, override explicit, decision recorded", 3)
            pg.get_by_role("checkbox", name="I reviewed the documents and the extracted data").check(force=True); pg.wait_for_timeout(600)
            box = pg.get_by_label("Comment / reason (required to reject, send back, or override)")
            box.fill("Totals do not add up: corrected invoice requested.")
            box.blur(); pg.wait_for_timeout(700)          # a Streamlit form commits the text area on blur
            jsclick(pg.get_by_role("button", name="Reject"))
            try:
                pg.wait_for_selector("text=REJECTED", state="attached", timeout=30000)
            except Exception:
                pg.screenshot(path=str(ROOT / "docs" / "record_failure.png")); raise
            pg.wait_for_timeout(1500); jsclick(pg.get_by_role("tab", name="Accountant approval"))   # the page returns to the first tab after a decision
            cap("Rejected by the accountant: immutable, audited record", 3)
            jsclick(pg.get_by_text("Audit log", exact=True)); pg.wait_for_selector("text=Every action ACORA", timeout=20000)
            cap("Audit log: who, what, when. No document content is ever logged", 4)
            ctx.close()
            browser.close()
        vid = next(out_dir.glob("*.webm"))
        target = ROOT / "docs" / "ACORA_backup_demo.webm"
        target.write_bytes(vid.read_bytes())
        print("Video written:", target, f"({target.stat().st_size // 1024} KB)")
    except Exception:
        if pg is not None:
            pg.screenshot(path=str(ROOT / "docs" / "record_failure.png"))
        raise
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
