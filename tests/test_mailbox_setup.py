import imaplib
import os

import pytest
from sqlalchemy import select

from backend import mailbox_setup as ms
from backend.security import PermissionDenied
from database.models import AuditEvent, User
from tests.test_requests import s, users  # noqa: F401


def test_connect_writes_env_activates_and_audits_without_secret(s, tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", os.environ.copy())      # connect() activates the values at once: keep them out of other tests
    acc, cli, _ = users(s)
    env = tmp_path / ".env"; env.write_text("ACORA_IMAP_USER=\n# ACORA_SMTP_HOST=old\nOTHER=1\n", encoding="utf-8")
    monkeypatch.setattr(ms.auto_import if hasattr(ms, "auto_import") else __import__("backend.auto_import", fromlist=["x"]), "start", lambda: True)
    ms.connect(s, acc, "Gmail", "Me@Gmail.com", "abcd efgh ijkl mnop", env_path=env, check=False); s.commit()
    text = env.read_text(encoding="utf-8")
    assert "ACORA_IMAP_USER=me@gmail.com" in text and "ACORA_IMAP_PASSWORD=abcdefghijklmnop" in text and "OTHER=1" in text
    assert "ACORA_IMAP_HOST=imap.gmail.com" in text and ms.is_connected() and acc.email == "me@gmail.com"
    ev = [e for e in s.scalars(select(AuditEvent)) if e.action == "mailbox_connected"]
    assert ev and "abcdefghijklmnop" not in ev[0].detail
    with pytest.raises(PermissionDenied):
        ms.connect(s, cli, "Gmail", "x@gmail.com", "abcdefghijklmnop", env_path=env, check=False)


@pytest.mark.parametrize("addr,pw", [("nope", "abcdefghijklmnop"), ("a@b.com", "short"), ("a@b.com\nX=1", "abcdefghijklmnop")])
def test_bad_input_has_friendly_message(addr, pw):
    with pytest.raises(ms.SetupError):
        ms._clean(addr, pw)


def test_wrong_password_message_is_plain(monkeypatch):
    class Box:
        def __init__(self, *a, **k): pass
        def login(self, u, p): raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")
        def logout(self): pass
    monkeypatch.setattr(ms.imaplib, "IMAP4_SSL", Box)
    with pytest.raises(ms.SetupError, match="APP password"):
        ms.test_connection("Gmail", "a@gmail.com", "abcdefghijklmnop")
