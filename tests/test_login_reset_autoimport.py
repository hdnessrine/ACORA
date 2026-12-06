"""One-time-code password reset and the automatic mailbox watcher."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from backend import auth, auto_import, password_reset as pr
from backend.demo_data import demo_emails
from backend.email_connector import SimulatedConnector
from database.models import AuditEvent, Request, User
from tests.test_requests import s  # noqa: F401


class Spy:
    def __init__(self): self.sent = []
    def send(self, to, subject, body):
        self.sent.append((to, body)); return type("R", (), {"status": "sent", "message_id": "x"})()


def accountant(s):
    u = s.scalars(select(User).where(User.name.like("Amira%"))).one()
    u.email = "amira@gmail.example"; u.username = u.username or "amira"; s.commit()
    return u


def code_of(spy): return spy.sent[-1][1].split("code is ")[1][:6]


def test_code_reset_flow_and_single_use(s):
    u = accountant(s); spy = Spy()
    assert pr.request_code(s, "Amira@Gmail.example", connector=spy) is None            # never returned when really e-mailed
    assert spy.sent[0][0] == "amira@gmail.example"
    pr.reset_password(s, "amira@gmail.example", code_of(spy), "a-brand-new-pass-77"); s.commit()
    assert auth.authenticate(s, u.username, "a-brand-new-pass-77").id == u.id
    with pytest.raises(pr.ResetError):
        pr.reset_password(s, "amira@gmail.example", code_of(spy), "another-new-pass-88")   # single use
    acts = {e.action for e in s.scalars(select(AuditEvent))}
    assert {"password_reset_requested", "password_reset_done"} <= acts
    assert all(code_of(spy) not in e.detail for e in s.scalars(select(AuditEvent)))


def test_wrong_code_expiry_attempts_and_unknown_address(s):
    accountant(s); spy = Spy(); now = datetime.utcnow()
    assert pr.request_code(s, "nobody@x.example", connector=spy) is None and not spy.sent    # no enumeration, nothing sent
    pr.request_code(s, "amira@gmail.example", connector=spy, now=now); good = code_of(spy)
    for _ in range(5):
        with pytest.raises(pr.ResetError):
            pr.reset_password(s, "amira@gmail.example", "000000" if good != "000000" else "111111", "a-brand-new-pass-77", now=now)
    with pytest.raises(pr.ResetError):                                                       # 5 tries used: even the right code fails
        pr.reset_password(s, "amira@gmail.example", good, "a-brand-new-pass-77", now=now)
    pr.request_code(s, "amira@gmail.example", connector=spy, now=now); fresh = code_of(spy)
    with pytest.raises(pr.ResetError):
        pr.reset_password(s, "amira@gmail.example", fresh, "a-brand-new-pass-77", now=now + timedelta(minutes=11))   # expired


def test_weak_password_does_not_burn_the_code_and_rate_limit(s):
    accountant(s); spy = Spy()
    pr.request_code(s, "amira@gmail.example", connector=spy)
    with pytest.raises(pr.ResetError):
        pr.reset_password(s, "amira@gmail.example", code_of(spy), "short")
    pr.reset_password(s, "amira@gmail.example", code_of(spy), "a-brand-new-pass-77")
    pr.request_code(s, "amira@gmail.example", connector=spy); pr.request_code(s, "amira@gmail.example", connector=spy)
    with pytest.raises(pr.ResetError):
        pr.request_code(s, "amira@gmail.example", connector=spy)                              # 4th code in 15 minutes


def test_demo_mode_shows_code_only_without_mail_server(s):
    accountant(s)
    assert pr.request_code(s, "amira@gmail.example", demo=True, connector=SimulatedConnector())
    assert pr.request_code(s, "amira@gmail.example", demo=False, connector=SimulatedConnector()) is None


def test_watcher_imports_and_processes_without_any_click(s, monkeypatch):
    u = accountant(s)
    raw = demo_emails("contact@sahara-import.example", "Client", "z")[0]

    class FakeBox:
        def fetch_unseen(self): return [(b"1", raw)]
        def mark_seen(self, ids): pass
    monkeypatch.setattr(auto_import.mail_intake, "fetch_and_import", lambda sess, actor, conn: {"imported": 1, "duplicates": 0, "unassigned": 0, "rejected": 0, "skipped_attachments": 0})
    monkeypatch.setattr(auto_import.ps, "process_all_unprocessed", lambda sess, actor, llm=None: (1, 0, ""))
    monkeypatch.setenv("ACORA_ACCOUNTANT_EMAIL", "amira@gmail.example")
    r = auto_import.run_once(connector=FakeBox())
    assert r == {"imported": 1, "processed": 1, "failed": 0} and auto_import.STATUS["runs"] >= 1 and auto_import.STATUS["error"] == ""


def test_watcher_survives_errors(s, monkeypatch):
    accountant(s)
    def boom(*a, **k): raise RuntimeError("imap down")
    monkeypatch.setattr(auto_import.mail_intake, "fetch_and_import", boom)
    assert auto_import.run_once(connector=object())["imported"] == 0 and "imap down" in auto_import.STATUS["error"]


def test_sign_in_with_email_or_username(s):
    u = accountant(s)
    from backend.auth import DEMO_PASSWORD, hash_password
    u.password_hash = hash_password(DEMO_PASSWORD); s.commit()
    assert auth.authenticate(s, "amira@gmail.example", DEMO_PASSWORD).id == u.id
    assert auth.authenticate(s, u.username, DEMO_PASSWORD).id == u.id
    with pytest.raises(auth.AuthError):
        auth.authenticate(s, "nobody@gmail.example", DEMO_PASSWORD)


def test_remember_token_lifecycle(s):
    from backend import remember
    u = accountant(s); now = datetime.utcnow()
    tok = remember.issue(s, u, now=now); s.commit()
    assert remember.validate(s, tok, now=now).id == u.id
    assert remember.validate(s, tok + "x", now=now) is None and remember.validate(s, "", now=now) is None
    assert remember.validate(s, tok, now=now + timedelta(days=remember.days() + 1)) is None          # expired
    assert tok not in " ".join(e.detail for e in s.scalars(select(AuditEvent)))
    remember.revoke(s, tok); assert remember.validate(s, tok, now=now) is None
    tok2 = remember.issue(s, u, now=now); auth.set_password(s, u, "a-brand-new-pass-77")            # new password = signed out everywhere
    assert remember.validate(s, tok2, now=now) is None
