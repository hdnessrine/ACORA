"""An old (v8) database must be upgraded in place without losing data."""
import sqlite3

from sqlalchemy import select

from database import database as dbm
from database.migrations import ADDED_COLUMNS, SCHEMA_VERSION, migrate
from database.models import Client, Request, SchemaInfo, User

OLD_DDL = [
    "CREATE TABLE firms (id INTEGER PRIMARY KEY, name VARCHAR(120) UNIQUE)",
    "CREATE TABLE clients (id INTEGER PRIMARY KEY, firm_id INT, name VARCHAR(120), reference VARCHAR(30))",
    "CREATE TABLE users (id INTEGER PRIMARY KEY, firm_id INT, client_id INT, name VARCHAR(120), role VARCHAR(20))",
    "CREATE TABLE requests (id INTEGER PRIMARY KEY, request_ref VARCHAR(20) UNIQUE, firm_id INT, client_id INT, channel VARCHAR(20),"
    " sender VARCHAR(120), subject VARCHAR(200), description TEXT, request_type VARCHAR(40), status VARCHAR(30), submitted_at DATETIME)",
    "CREATE TABLE verification_results (id INTEGER PRIMARY KEY, request_id INT, status VARCHAR(30), checks_json TEXT,"
    " duplicates_json TEXT, created_at DATETIME)",
    "CREATE TABLE schema_info (key VARCHAR(40) PRIMARY KEY, value VARCHAR(40))",
    "INSERT INTO schema_info VALUES ('schema_version', '8')",
    "INSERT INTO firms VALUES (1, 'Cabinet Ancien')",
    "INSERT INTO clients VALUES (1, 1, 'Client Ancien', 'CLI-001')",
    "INSERT INTO users VALUES (1, 1, NULL, 'Hana Ben Ali', 'accountant')",
    "INSERT INTO requests VALUES (1, 'REQ-2026-0001', 1, 1, 'inbox', 'old sender', 'Ancienne facture', 'texte', 'Invoice verification', 'pending_review', '2026-11-01 10:00:00')",
    "INSERT INTO verification_results VALUES (1, 1, 'verified', '[]', '{}', '2026-11-01 10:05:00')",
]


def test_v8_database_is_upgraded_in_place_and_keeps_its_data(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    for stmt in OLD_DDL:
        con.execute(stmt)
    con.commit(); con.close()
    from sqlalchemy.orm import sessionmaker
    eng = dbm.make_engine(f"sqlite:///{path}")
    monkeypatch.setattr(dbm, "engine", eng)
    monkeypatch.setattr(dbm, "SessionLocal", sessionmaker(bind=eng, expire_on_commit=False))
    monkeypatch.setenv("ACORA_DEMO_MODE", "true")
    dbm.init_db()
    dbm.init_db()                                                      # idempotent
    with dbm.session_scope() as s:
        assert s.get(SchemaInfo, "schema_version").value == str(SCHEMA_VERSION) == "10"
        r = s.scalars(select(Request)).one()
        assert r.subject == "Ancienne facture" and r.sender == "old sender" and r.message_id is None   # data kept
        assert s.scalars(select(Client)).one().contact_email == ""
        u = s.scalars(select(User)).one()
        assert u.username == "hana" and u.password_hash.startswith("scrypt$")                        # demo login prepared
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(users)")}
    assert {"username", "password_hash", "failed_logins", "locked_until"} <= cols
    assert migrate(eng) == []                                      # nothing left to apply


def test_every_declared_column_exists_in_a_fresh_database(tmp_path):
    from sqlalchemy import inspect
    from database.models import Base
    eng = dbm.make_engine(f"sqlite:///{tmp_path / 'f.db'}")
    Base.metadata.create_all(eng)
    insp = inspect(eng)
    for table, column, _ in ADDED_COLUMNS:
        assert column in {c["name"] for c in insp.get_columns(table)}, (table, column)
