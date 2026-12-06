"""Authentication: hashing, lockout, no user enumeration, policy, audit, session helpers."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from backend import auth
from backend.auth import AuthError
from database.models import AuditEvent, User
from tests.test_requests import s, users  # noqa: F401


def acc(s):
    u = users(s)[0]
    u.username = "amira"
    u.password_hash = auth.hash_password("correct-horse-battery")
    s.commit()
    return u


def test_hash_is_salted_slow_and_verifiable():
    a, b = auth.hash_password("same-password-1"), auth.hash_password("same-password-1")
    assert a != b and a.startswith("scrypt$") and "same-password-1" not in a
    assert auth.verify_password("same-password-1", a) and not auth.verify_password("wrong", a)
    assert not auth.verify_password("x", "garbage") and not auth.verify_password("x", "scrypt$1$2$3$4$5")


def test_login_success_resets_counter_and_is_audited(s):
    u = acc(s)
    u.failed_logins = 3
    assert auth.authenticate(s, " AMIRA ", "correct-horse-battery").id == u.id      # username is case/space-insensitive
    s.commit()
    assert u.failed_logins == 0 and "login_success" in [e.action for e in s.scalars(select(AuditEvent))]


def test_errors_are_identical_for_unknown_user_and_wrong_password(s):
    acc(s)
    msgs = set()
    for name, pw in (("amira", "nope-nope-nope"), ("ghost", "correct-horse-battery"), ("", ""), ("amira", "")):
        with pytest.raises(AuthError) as e:
            auth.authenticate(s, name, pw)
        msgs.add(str(e.value))
    assert msgs == {"Invalid username or password."}                                 # no user enumeration


def test_lockout_after_five_failures_then_recovery(s):
    u = acc(s)
    t0 = datetime(2026, 12, 5, 10, 0)
    for i in range(5):
        with pytest.raises(AuthError):
            auth.authenticate(s, "amira", "bad-bad-bad-bad", now=t0)
    s.commit()
    assert u.locked_until == t0 + timedelta(minutes=5)
    with pytest.raises(AuthError, match="Too many failed attempts"):                  # even the RIGHT password is refused
        auth.authenticate(s, "amira", "correct-horse-battery", now=t0 + timedelta(minutes=1))
    assert auth.authenticate(s, "amira", "correct-horse-battery", now=t0 + timedelta(minutes=6)).id == u.id
    actions = [e.action for e in s.scalars(select(AuditEvent))]
    assert "login_locked" in actions and actions.count("login_failed") == 4


def test_client_role_and_passwordless_users_cannot_log_in(s):
    _, cli, other = users(s)
    cli.username, cli.password_hash = "karim", auth.hash_password("correct-horse-battery")
    other.username = "sami"                                                           # no password set
    s.commit()
    for name in ("karim", "sami"):
        with pytest.raises(AuthError, match="Invalid username or password"):
            auth.authenticate(s, name, "correct-horse-battery")


@pytest.mark.parametrize("bad", ["short", "password", "password1234", "amira-amira-1"])
def test_password_policy(s, bad):
    u = acc(s)
    with pytest.raises(AuthError):
        auth.set_password(s, u, bad)


def test_change_password_needs_old_one_and_audits_without_secrets(s):
    u = acc(s)
    with pytest.raises(AuthError, match="Current password"):
        auth.change_password(s, u, "wrong-old-password", "brand-new-secret-9")
    auth.change_password(s, u, "correct-horse-battery", "brand-new-secret-9"); s.commit()
    assert auth.authenticate(s, "amira", "brand-new-secret-9").id == u.id
    with pytest.raises(AuthError):
        auth.authenticate(s, "amira", "correct-horse-battery")
    blob = " ".join(e.detail for e in s.scalars(select(AuditEvent)))
    assert "brand-new-secret-9" not in blob and "correct-horse-battery" not in blob


def test_first_run_creates_one_firm_and_the_configured_accountant(tmp_path, monkeypatch):
    from database import database as dbm
    from sqlalchemy.orm import sessionmaker
    monkeypatch.setattr(dbm, "engine", dbm.make_engine(f"sqlite:///{tmp_path / 'n.db'}"))
    monkeypatch.setattr(dbm, "SessionLocal", sessionmaker(bind=dbm.engine, expire_on_commit=False))
    monkeypatch.setenv("ACORA_ACCOUNTANT_EMAIL", "boss@firm.example"); monkeypatch.setenv("ACORA_INITIAL_PASSWORD", "first-run-pass-1")
    dbm.init_db()
    with dbm.session_scope() as sess:
        us = list(sess.scalars(select(User)))
        assert [(u.username, u.email) for u in us] == [("boss", "boss@firm.example")]
        assert auth.authenticate(sess, "boss@firm.example", "first-run-pass-1").role == "accountant"
    monkeypatch.setattr(dbm, "engine", dbm.make_engine(f"sqlite:///{tmp_path / 'p.db'}"))
    monkeypatch.setattr(dbm, "SessionLocal", sessionmaker(bind=dbm.engine, expire_on_commit=False))
    monkeypatch.setenv("ACORA_ACCOUNTANT_EMAIL", "")
    dbm.init_db()
    with dbm.session_scope() as sess:
        assert not list(sess.scalars(select(User)))                      # no address configured: nobody, create one with tools.create_user
