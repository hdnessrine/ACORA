"""'Keep me signed in': a random token kept in the browser cookie; only its hash is stored here.
Expires after ACORA_REMEMBER_DAYS (default 14), is deleted at logout, and ALL tokens of a user die when the password changes."""
import hashlib
import os
import secrets
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database.models import AuditEvent, RememberToken, User

COOKIE = "acora_session"


def days() -> int:
    return max(1, int(float(os.getenv("ACORA_REMEMBER_DAYS", "14"))))


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue(s: Session, user: User, now: datetime | None = None) -> str:
    now = now or datetime.utcnow()
    token = secrets.token_urlsafe(32)
    s.execute(delete(RememberToken).where(RememberToken.expires_at < now))          # housekeeping
    s.add(RememberToken(user_id=user.id, token_hash=_h(token), expires_at=now + timedelta(days=days()), created_at=now))
    s.add(AuditEvent(firm_id=user.firm_id, request_id=None, actor=user.name, action="remember_enabled", detail=f"kept signed in for {days()} days on one browser"))
    s.flush()
    return token


def validate(s: Session, token: str | None, now: datetime | None = None) -> User | None:
    now = now or datetime.utcnow()
    if not isinstance(token, str) or len(token) < 20:
        return None
    row = s.scalars(select(RememberToken).where(RememberToken.token_hash == _h(token))).first()
    if row is None or row.expires_at < now:
        return None
    user = s.get(User, row.user_id)
    if user is None or user.role != "accountant" or (user.locked_until and user.locked_until > now):
        return None
    s.add(AuditEvent(firm_id=user.firm_id, request_id=None, actor=user.name, action="login_remembered", detail="signed in with the 'keep me signed in' cookie"))
    s.flush()
    return user


def revoke(s: Session, token: str | None) -> None:
    if isinstance(token, str) and token:
        s.execute(delete(RememberToken).where(RememberToken.token_hash == _h(token)))


def revoke_all(s: Session, user_id: int) -> None:
    s.execute(delete(RememberToken).where(RememberToken.user_id == user_id))
