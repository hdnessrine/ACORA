import sqlite3
import zipfile
from datetime import datetime

import pytest

from tools.backup import create_backup, restore_backup, verify_backup


def make_db(path, rows):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE schema_info (key TEXT PRIMARY KEY, value TEXT)")
    con.execute("INSERT INTO schema_info VALUES ('schema_version','9')")
    con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t (v) VALUES (?)", [(r,) for r in rows])
    con.commit(); con.close()


def values(path):
    con = sqlite3.connect(path)
    try:
        return [r[0] for r in con.execute("SELECT v FROM t ORDER BY id")]
    finally:
        con.close()


def test_backup_then_restore_brings_back_data_and_files(tmp_path):
    db, up = tmp_path / "acora.db", tmp_path / "uploads"
    up.mkdir(); (up / "a.pdf").write_bytes(b"%PDF-original"); (up / ".gitkeep").write_text("")
    make_db(db, ["one", "two"])
    arc = create_backup(db, up, tmp_path / "bk", now=datetime(2026, 12, 5, 12, 0, 0))
    assert arc.name == "acora-backup-20261205-120000.zip"
    m = verify_backup(arc)
    assert m["schema_version"] == "9" and set(m["files"]) == {"acora.db", "uploads/a.pdf"}     # .gitkeep not included
    # disaster: data lost / changed
    con = sqlite3.connect(db); con.execute("DELETE FROM t"); con.commit(); con.close()
    (up / "a.pdf").write_bytes(b"corrupted")
    with pytest.raises(FileExistsError):                                                        # never silently overwrite
        restore_backup(arc, db, up)
    restore_backup(arc, db, up, force=True)
    assert values(db) == ["one", "two"] and (up / "a.pdf").read_bytes() == b"%PDF-original"
    assert list(tmp_path.glob("acora.db.before-restore-*"))                                     # old file kept aside


def test_restore_into_a_fresh_location(tmp_path):
    db, up = tmp_path / "acora.db", tmp_path / "uploads"
    up.mkdir(); make_db(db, ["x"])
    arc = create_backup(db, up, tmp_path / "bk")
    new_db, new_up = tmp_path / "new" / "acora.db", tmp_path / "new" / "uploads"
    restore_backup(arc, new_db, new_up)
    assert values(new_db) == ["x"]


def test_backup_taken_while_database_is_open_for_writing(tmp_path):
    db, up = tmp_path / "acora.db", tmp_path / "uploads"
    up.mkdir(); make_db(db, ["a"])
    writer = sqlite3.connect(db); writer.execute("INSERT INTO t (v) VALUES ('b')"); writer.commit()
    arc = create_backup(db, up, tmp_path / "bk")                                                # app still connected
    writer.close()
    restore_backup(arc, tmp_path / "r.db", tmp_path / "ru")
    assert values(tmp_path / "r.db") == ["a", "b"]


def test_tampered_or_invalid_archive_is_rejected_before_anything_is_touched(tmp_path):
    db, up = tmp_path / "acora.db", tmp_path / "uploads"
    up.mkdir(); make_db(db, ["keep"])
    arc = create_backup(db, up, tmp_path / "bk")
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(arc) as zin, zipfile.ZipFile(bad, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            zout.writestr(item, b"TAMPERED" if item.filename == "acora.db" else data)
    with pytest.raises(ValueError, match="Checksum mismatch"):
        restore_backup(bad, db, up, force=True)
    assert values(db) == ["keep"]                                                               # untouched
    (tmp_path / "junk.zip").write_bytes(b"not a zip")
    with pytest.raises(ValueError, match="Not a valid ACORA backup"):
        verify_backup(tmp_path / "junk.zip")
    with pytest.raises(ValueError):
        verify_backup(_zip_without_manifest(tmp_path))


def _zip_without_manifest(tmp_path):
    p = tmp_path / "nomanifest.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("acora.db", b"x")
    return p
