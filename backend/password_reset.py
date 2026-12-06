"""Forgotten password with a one-time code (OTP) sent to the account's own mailbox.

* The answer never reveals whether an address has an account (no user enumeration).
* The code is 6 digits, valid 10 minutes, single use, at most 5 wrong tries; only a salted hash is stored.
* At most 3 codes per account per 15 minutes. Every step is audited (never the code or the password).
* The code is delivered by e-mail (SMTP). With no SMTP configured it is NEVER shown, except in demo mode where it is
  returned so the hackathon demo still works (and the screen says so)."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend import auth
from backend.email_connector import SimulatedConnector, get_connector
from database.models import AuditEvent, PasswordReset, User

CODE_MINUTES = 10
MAX_ATTEMPTS = 5
MAX_CODES = 3
WINDOW_MINUTES = 15


class ResetError(Exception):
    pass


def _hash(code: str, salt: str) -> str:
    return hashlib.sha256((salt + code).encode()).hexdigest()


def _audit(s: Session, user: User, action: str, detail: str) -> None:
    s.add(AuditEvent(firm_id=user.firm_id, request_id=None, actor=user.name, action=action, detail=detail))


def request_code(s: Session, email: str, demo: bool = False, now: datetime | None = None, connector=None) -> str | None:
    """Sends a code if the address belongs to an accountant. Returns the code ONLY in demo mode with no real mail server,
    otherwise None. The caller shows the same neutral message in every case."""
    now = now or datetime.utcnow()
    email = (email or "").strip().lower()
    user = s.scalars(select(User).where(User.email == email, User.role == "accountant")).first() if "@" in email else None
    if user is None:
        return None
    recent = s.scalar(select(func.count()).select_from(PasswordReset).where(
        PasswordReset.user_id == user.id, PasswordReset.created_at > now - timedelta(minutes=WINDOW_MINUTES)))
    if recent >= MAX_CODES:
        raise ResetError(f"Too many codes requested. Try again in {WINDOW_MINUTES} minutes.")
    code = f"{secrets.randbelow(10 ** 6):06d}"
    salt = secrets.token_hex(8)
    s.add(PasswordReset(user_id=user.id, salt=salt, code_hash=_hash(code, salt), expires_at=now + timedelta(minutes=CODE_MINUTES), created_at=now))
    connector = connector or get_connector()
    body = (f"Your ACORA password-reset code is {code}.\nIt is valid for {CODE_MINUTES} minutes and can be used once.\n"
            "If you did not ask for it, ignore this message: your password has not changed.")
    simulated = isinstance(connector, SimulatedConnector)
    if not simulated:
        connector.send(user.email, "ACORA: your password-reset code", body)
    _audit(s, user, "password_reset_requested", "one-time code " + ("e-mailed" if not simulated else "generated (no mail server configured)"))
    s.flush()
    return code if (simulated and demo) else None


def reset_password(s: Session, email: str, code: str, new_password: str, now: datetime | None = None) -> User:
    now = now or datetime.utcnow()
    email = (email or "").strip().lower()
    user = s.scalars(select(User).where(User.email == email, User.role == "accountant")).first() if "@" in email else None
    row = s.scalars(select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used == False)  # noqa: E712
                    .order_by(PasswordReset.id.desc())).first() if user else None
    generic = ResetError("This code is not valid or has expired. Ask for a new one.")
    if row is None or row.expires_at < now or row.attempts >= MAX_ATTEMPTS:
        raise generic
    row.attempts += 1
    if not hmac.compare_digest(_hash((code or "").strip(), row.salt), row.code_hash):
        _audit(s, user, "password_reset_failed", f"wrong code (attempt {row.attempts})")
        s.flush()
        raise generic
    try:
        auth.set_password(s, user, new_password)      # policy check, clears lockout, audits "password_changed"
    except auth.AuthError as e:
        row.attempts -= 1                              # a weak password does not burn a try
        raise ResetError(str(e)) from e
    row.used = True
    _audit(s, user, "password_reset_done", "password reset with a one-time code")
    s.flush()
    return user
