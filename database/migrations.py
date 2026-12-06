"""Additive schema migrations. Existing tables are never dropped or rewritten: missing columns are added
in place, so databases created by earlier versions keep all their data. The level is stored in schema_info.

v8 -> v9: users.username/password_hash/failed_logins/locked_until (authentication),
          requests.message_id (email de-duplication), clients.contact_email (sender matching),
          verification_results.processing_seconds (time-saved metric).
"""
from sqlalchemy import inspect, text

SCHEMA_VERSION = 10

ADDED_COLUMNS = [  # (table, column, DDL type)
    ("users", "username", "VARCHAR(60)"),
    ("users", "password_hash", "VARCHAR(255) DEFAULT ''"),
    ("users", "email", "VARCHAR(200) DEFAULT ''"),   # v10: the account's own mailbox address (password-reset code, mailbox watcher)
    ("users", "failed_logins", "INTEGER DEFAULT 0"),
    ("users", "locked_until", "DATETIME"),
    ("requests", "message_id", "VARCHAR(255)"),
    ("clients", "contact_email", "VARCHAR(200) DEFAULT ''"),
    ("verification_results", "processing_seconds", "FLOAT DEFAULT 0"),
]
INDEXES = [
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_users_username ON users (username)",
    "CREATE INDEX IF NOT EXISTS ix_requests_message_id ON requests (message_id)",
]


def migrate(engine) -> list[str]:
    """Adds whatever is missing. Returns the list of applied changes (empty if already up to date)."""
    applied = []
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, column, ddl in ADDED_COLUMNS:
            if table in insp.get_table_names() and column not in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
                applied.append(f"{table}.{column}")
    return applied


def create_indexes(engine) -> None:
    """Run after Base.metadata.create_all: indexes that older databases lack (idempotent)."""
    with engine.begin() as conn:
        for stmt in INDEXES:
            conn.execute(text(stmt))
