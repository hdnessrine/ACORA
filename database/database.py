"""Engine/session handling and idempotent seeding of fictitious demo data."""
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
            _seed(s)
        _prepare_demo_logins(s)
        _prepare_emails(s)


def _prepare_emails(s: Session) -> None:
    """The first accountant uses the mailbox ACORA watches (ACORA_ACCOUNTANT_EMAIL, else ACORA_IMAP_USER);
    other users without an address get a clearly fictitious demo one in demo mode."""
    import os
    mailbox = (os.getenv("ACORA_ACCOUNTANT_EMAIL") or os.getenv("ACORA_IMAP_USER") or "").strip().lower()
    users = list(s.scalars(select(User).where(User.role == "accountant").order_by(User.id)))
    if mailbox and users and not any(u.email == mailbox for u in users):
        users[0].email = mailbox
    if os.getenv("ACORA_DEMO_MODE", "true").lower() == "true":
        for u in users:
            if not u.email and u.username:
                u.email = f"{u.username}@demo.acora.example"


def _prepare_demo_logins(s: Session) -> None:
    """Demo mode (default ON for the hackathon): give users without a login a username and the demo
    password. Set ACORA_DEMO_MODE=false in a real deployment and create users with tools/create_user.py."""
    import os
    if os.getenv("ACORA_DEMO_MODE", "true").lower() != "true":
        return
    from backend.auth import DEMO_PASSWORD, hash_password
    for u in s.scalars(select(User).where(User.password_hash == "")):
        if not u.username:
            u.username = u.name.split()[0].lower()
        u.password_hash = hash_password(DEMO_PASSWORD)


def _seed(s: Session) -> None:
    """Fictitious firms, clients and users only."""
    f1, f2 = Firm(name="Cabinet Atlas Conseil"), Firm(name="Cabinet Horizon Audit")
    s.add_all([f1, f2])
    s.flush()
    c1 = Client(firm_id=f1.id, name="Société Sahara Import SARL", reference="CLI-001", contact_email="contact@sahara-import.example")
    c2 = Client(firm_id=f1.id, name="Boulangerie El Amel", reference="CLI-002", contact_email="elamel@boulangerie.example")
    c3 = Client(firm_id=f2.id, name="Studio Nour Design", reference="CLI-001", contact_email="hello@nour-design.example")
    s.add_all([c1, c2, c3])
    s.flush()
    s.add_all([
        User(firm_id=f1.id, name="Amira Ben Salem (Accountant, Atlas)", role="accountant"),
        User(firm_id=f2.id, name="Sami Haddad (Accountant, Horizon)", role="accountant"),
    ])
