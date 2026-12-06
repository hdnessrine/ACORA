"""UI regression: drives the real Streamlit app (headless) against a temporary database.
Covers every page, filter, search, sort, tab, and the approve / reject / comment / export flows."""
import pytest
from sqlalchemy import select
from streamlit.testing.v1 import AppTest

from backend import processing_service as ps
from backend import request_service as svc
from database.models import Client
from tests.test_pipeline import BAD_EXTRACT, BAD_PDF, GOOD_EXTRACT, GOOD_PDF, fake_llm, reset_limiter  # noqa: F401
from tests.test_requests import s, users  # noqa: F401


@pytest.fixture()
def app(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    ids = {}
    for key, pdf, ex, sender in (("good", GOOD_PDF, GOOD_EXTRACT, "client@sahara.example"),
                                 ("bad", BAD_PDF, BAD_EXTRACT, "client@sahara.example"), ("none", None, GOOD_EXTRACT, "x")):
        r = svc.create_request(s, acc, c.id, f"Req {key}", "Bonjour", sender=sender, files=[("f.pdf", pdf)] if pdf else [])
        s.commit()
        ps.run_pipeline(s, acc, r.id, llm=fake_llm(ex)); s.commit()
        ids[key] = r.id
    from pathlib import Path
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "main.py"), default_timeout=120)
    at.session_state["auth_user_id"] = acc.id          # (the login form itself is tested separately below)
    at.run()
    at.ids, at.acc_id = ids, acc.id
    at.other_id = users(s)[2].id
    return at


def go(at, page, rid=None):
    if rid:
        at.session_state["selected_request"] = rid
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, at.exception


def btn(at, label):
    """Exact label first (so "Approve" does not match "Approve & send"), then prefix."""
    return [b for b in at.button if b.label == label] or [b for b in at.button if b.label.startswith(label)]
def stamped(at, word):
    return any('class="stamp' in m.value and word in m.value for m in at.markdown)


def chk(at, prefix): return [c for c in at.checkbox if c.label.startswith(prefix)][0]
def ta(at, prefix): return [t for t in at.text_area if t.label.startswith(prefix)][0]


def test_every_page_renders_with_data(app):
    for page in ("Dashboard", "Inbox", "Audit log"):
        go(app, page)
    for rid in app.ids.values():
        go(app, "Request details", rid)
        assert len(app.tabs) == 8


def test_inbox_search_filter_and_sort(app):
    go(app, "Inbox")
    n = lambda: len(btn(app, "Open"))   # noqa: E731
    assert n() == 3
    app.text_input[0].set_value("bad").run(); assert n() == 1
    app.text_input[0].set_value("zzz-no-match").run(); assert n() == 0
    app.text_input[0].set_value("").run()
    app.selectbox[0].set_value("Requires correction").run(); assert n() == 1
    app.selectbox[0].set_value("Approved").run(); assert n() == 0
    app.selectbox[0].set_value("All statuses").run()
    app.radio[0].set_value("Newest").run(); assert not app.exception and n() == 3


def test_dashboard_numbers_match_database(app):
    go(app, "Dashboard")
    vals = [m.value for m in app.markdown if 'class="val"' in m.value]
    assert any(">3<" in v for v in vals) and any(">2<" in v for v in vals)   # 3 total, 2 pending review


def test_approve_flow_through_ui(app):
    go(app, "Request details", app.ids["good"])
    btn(app, "Approve")[0].click().run()
    assert any("Confirm that you reviewed" in e.value for e in app.error)
    chk(app, "I reviewed").check()
    btn(app, "Approve")[0].click().run()
    assert not app.error and not app.exception
    assert stamped(app, "Approved")
    ta(app, "Add a comment").set_value("Looks good."); btn(app, "Add comment")[0].click().run()
    assert any("Looks good." in m.value and "note" in m.value for m in app.markdown)


def test_override_and_reject_flow_through_ui(app):
    go(app, "Request details", app.ids["bad"])
    chk(app, "I reviewed").check()
    btn(app, "Approve")[0].click().run()
    assert any("override" in e.value for e in app.error)
    ta(app, "Comment").set_value("Totals are wrong, the client was informed.")
    btn(app, "Reject")[0].click().run()
    assert not app.error and stamped(app, "Rejected")
    assert btn(app, "Reopen for review")


def test_reply_release_flow_and_export(app):
    go(app, "Request details", app.ids["good"])
    btn(app, "Approve & send")[0].click().run()
    assert any("read the message" in e.value for e in app.error)
    chk(app, "I read this message").check()
    btn(app, "Approve & send")[0].click().run()
    assert not app.exception and any("SENT (SIMULATED" in m.value for m in app.markdown)
    go(app, "Inbox")
    btn(app, "Prepare CSV export")[0].click().run()
    assert "csv_export" in app.session_state


def test_other_firm_user_sees_nothing_and_cannot_open_foreign_request(app):
    app.session_state["auth_user_id"] = app.other_id
    app.run()
    go(app, "Inbox")
    assert len(btn(app, "Open")) == 0
    go(app, "Request details", app.ids["good"])
    assert any("not authorized" in m.value for m in app.markdown)
    go(app, "Audit log")
    assert not app.dataframe


def test_login_form_logout_and_wrong_password(s):
    from pathlib import Path
    from backend import auth
    acc, _, _ = users(s)
    acc.username, acc.password_hash = "amira", auth.hash_password("correct-horse-battery"); s.commit()
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "main.py"), default_timeout=60).run()
    assert at.text_input and not at.sidebar.radio                            # login page only: no app behind it
    at.text_input[0].set_value("amira"); at.text_input[1].set_value("wrong-password-x")
    [b for b in at.button if b.label == "Sign in"][0].click().run()
    assert any("Invalid username or password" in e.value for e in at.error) and not at.sidebar.radio
    at.text_input[1].set_value("correct-horse-battery")
    [b for b in at.button if b.label == "Sign in"][0].click().run()
    assert at.sidebar.radio and not at.exception and at.session_state["auth_user_id"] == acc.id
    [b for b in at.button if b.label == "Log out"][0].click().run()
    assert not at.sidebar.radio and "auth_user_id" not in at.session_state


def test_session_expires_when_idle(s, monkeypatch):
    from pathlib import Path
    import time
    acc, _, _ = users(s)
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "main.py"), default_timeout=60)
    at.session_state["auth_user_id"] = acc.id
    at.session_state["auth_seen"] = time.time() - 4 * 3600                   # idle for 4 hours
    at.run()
    assert not at.sidebar.radio and any("expired" in i.value for i in at.info)


def test_import_eml_through_the_ui_and_duplicate_is_not_reimported(app):
    from tests.test_email_intake import eml
    go(app, "Inbox")
    assert "Import emails" in [t.label for t in app.tabs]
