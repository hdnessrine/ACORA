"""Engine/session handling and first-run setup."""
import os
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from config import BASE_DIR
from database.models import Base, Client, Firm, SchemaInfo, User

from database.migrations import SCHEMA_VERSION, create_indexes, migrate

DB_PATH = Path(os.getenv("ACORA_DB_PATH") or BASE_DIR / "storage" / "acora.db")
def make_engine(url: str):
    """SQLite engine safe for parallel workers: foreign keys on, WAL journal (readers never block the
    writer), 30 s busy timeout (a writer waits for another instead of failing)."""
    eng = create_engine(url, future=True, connect_args={"timeout": 30})

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")
        dbapi_conn.execute("PRAGMA journal_mode=WAL")
        dbapi_conn.execute("PRAGMA synchronous=NORMAL")
    return eng


engine = make_engine(f"sqlite:///{DB_PATH}")


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope():
    session: Session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """Create missing tables (additive migrations only) and record the schema version.
    Existing tables are never altered or dropped, so existing data survives upgrades."""
    migrate(engine)                       # add columns that older databases lack (before any ORM query)
    Base.metadata.create_all(engine)
    create_indexes(engine)
    with session_scope() as s:
        row = s.get(SchemaInfo, "schema_version")
        if row is None:
            s.add(SchemaInfo(key="schema_version", value=str(SCHEMA_VERSION)))
        elif int(row.value) < SCHEMA_VERSION:
            row.value = str(SCHEMA_VERSION)
        if s.scalar(select(Firm.id).limit(1)) is None:
            _first_run(s)
        _prepare_emails(s)


def _prepare_emails(s: Session) -> None:
    """The first accountant uses the mailbox ACORA watches (ACORA_ACCOUNTANT_EMAIL, else ACORA_IMAP_USER)."""
    import os
    mailbox = (os.getenv("ACORA_ACCOUNTANT_EMAIL") or os.getenv("ACORA_IMAP_USER") or "").strip().lower()
    users = list(s.scalars(select(User).where(User.role == "accountant").order_by(User.id)))
    if mailbox and users and not any(u.email == mailbox for u in users):
        users[0].email = mailbox


def _first_run(s: Session) -> None:
    """Brand-new installation: one firm and, if ACORA_ACCOUNTANT_EMAIL is set, the first accountant (signs in with that address and
    ACORA_INITIAL_PASSWORD). Without them, create the account with: python -m tools.create_user."""
    import os
    from backend.auth import hash_password
    firm = Firm(name=os.getenv("ACORA_FIRM_NAME", "").strip() or "My firm")
    s.add(firm)
    s.flush()
    email = os.getenv("ACORA_ACCOUNTANT_EMAIL", "").strip().lower()
    if "@" in email:
        local = email.split("@")[0]
        pw = os.getenv("ACORA_INITIAL_PASSWORD", "")
        s.add(User(firm_id=firm.id, name=os.getenv("ACORA_ACCOUNTANT_NAME", "").strip() or local, role="accountant", username=local,
                   email=email, password_hash=hash_password(pw) if pw else ""))
