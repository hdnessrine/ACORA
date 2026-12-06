"""Authentication: scrypt password hashes, generic errors (no user enumeration), lockout after repeated
failures, audited logins. Passwords are never stored or logged."""
import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import AuditEvent, User

DEMO_PASSWORD = os.getenv("ACORA_DEMO_PASSWORD", "acora-demo-2026")   # DEMO ONLY: see ACORA_DEMO_MODE
MAX_FAILED = 5
LOCK_MINUTES = 5
MIN_PASSWORD = 10
_SCRYPT = dict(n=2 ** 14, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)
_COMMON = {"password", "motdepasse", "1234567890", "azertyuiop", "qwertyuiop", "acora-demo-2026"}


class AuthError(Exception):
    """Safe to show to the user: never reveals whether the username exists."""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, h = stored.split("$")
        if scheme != "scrypt":
            return False
        calc = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                              maxmem=64 * 1024 * 1024, dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


_DUMMY = hash_password("not-a-real-password")   # equalises timing for unknown usernames


def _audit(s: Session, user: User, action: str, detail: str) -> None:
    s.add(AuditEvent(firm_id=user.firm_id, request_id=None, actor=user.name, action=action, detail=detail))


def authenticate(s: Session, username: str, password: str, now: datetime | None = None) -> User:
    now = now or datetime.utcnow()
    username = (username or "").strip().lower()
    user = None
    if username:   # sign in with the username OR the account's e-mail address
        user = s.scalars(select(User).where(User.username == username)).first() or (
            s.scalars(select(User).where(User.email == username, User.role == "accountant")).first() if "@" in username else None)
    if user is None or not user.password_hash:
        verify_password(password or "", _DUMMY)
        raise AuthError("Invalid username or password.")
    if user.locked_until and user.locked_until > now:
        mins = int((user.locked_until - now).total_seconds() // 60) + 1
        raise AuthError(f"Too many failed attempts. Try again in {mins} minute(s).")
    if not verify_password(password or "", user.password_hash):
        user.failed_logins = (user.failed_logins or 0) + 1
        if user.failed_logins >= MAX_FAILED:
            user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
            user.failed_logins = 0
            _audit(s, user, "login_locked", f"locked for {LOCK_MINUTES} minutes after {MAX_FAILED} failures")
        else:
            _audit(s, user, "login_failed", f"failed attempt {user.failed_logins}")
        s.flush()
        raise AuthError("Invalid username or password.")
    if user.role != "accountant":      # the product is accountant-only; do not reveal the account exists
        raise AuthError("Invalid username or password.")
    user.failed_logins, user.locked_until = 0, None
    _audit(s, user, "login_success", "signed in")
    s.flush()
    return user


def check_password_policy(password: str, username: str = "") -> None:
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"Password must be at least {MIN_PASSWORD} characters.")
    if (password or "").lower() in _COMMON or (username and username.lower() in password.lower()):
        raise AuthError("Choose a less guessable password (not a common word or your username).")


def set_password(s: Session, user: User, new_password: str) -> None:
    check_password_policy(new_password, user.username or "")
    user.password_hash = hash_password(new_password)
    user.failed_logins, user.locked_until = 0, None
    from backend import remember
    remember.revoke_all(s, user.id)            # a new password signs the user out everywhere
    _audit(s, user, "password_changed", "password changed")
    s.flush()


def change_password(s: Session, user: User, old: str, new: str) -> None:
    if not verify_password(old or "", user.password_hash):
        raise AuthError("Current password is incorrect.")
    set_password(s, user, new)


def log_logout(s: Session, user: User) -> None:
    _audit(s, user, "logout", "signed out")
    s.flush()
