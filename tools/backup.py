"""Backup and restore of the ACORA database and uploaded documents.

    python -m tools.backup create  [--out backups]          -> backups/acora-backup-YYYYmmdd-HHMMSS.zip
    python -m tools.backup restore backups/<file>.zip [--force]

The database is copied with SQLite's online backup API (consistent even while the app runs). A manifest
with SHA-256 of every file is stored; restore verifies it BEFORE touching anything and refuses to overwrite
an existing database without --force (the old one is first moved aside, never deleted).
Backups contain confidential client data: store them encrypted and access-controlled.
"""
import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def create_backup(db_path: Path, uploads_dir: Path, out_dir: Path, now: datetime | None = None) -> Path:
    now = now or datetime.now()
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"acora-backup-{now:%Y%m%d-%H%M%S}.zip"
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "acora.db"
        src = sqlite3.connect(str(db_path))
        dst = sqlite3.connect(str(snap))
        try:
            src.backup(dst)                                   # consistent snapshot, app may keep running
            version = dst.execute("SELECT value FROM schema_info WHERE key='schema_version'").fetchone()
        except sqlite3.OperationalError:
            version = None
        finally:
            dst.close(); src.close()
        files = {"acora.db": snap}
        for f in sorted(uploads_dir.glob("*")) if uploads_dir.exists() else []:
            if f.is_file() and f.name != ".gitkeep":
                files[f"uploads/{f.name}"] = f
        manifest = {"created": now.isoformat(timespec="seconds"), "schema_version": version[0] if version else None,
                    "files": {name: _sha(p) for name, p in files.items()}}
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            for name, p in files.items():
                z.write(p, name)
            z.writestr("manifest.json", json.dumps(manifest, indent=2))
    return target


def verify_backup(archive: Path) -> dict:
    """Raises ValueError if the archive is damaged or tampered with."""
    try:
        with zipfile.ZipFile(archive) as z:
            manifest = json.loads(z.read("manifest.json"))
            for name, digest in manifest["files"].items():
                if hashlib.sha256(z.read(name)).hexdigest() != digest:
                    raise ValueError(f"Checksum mismatch for {name}: the backup is damaged.")
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as e:
        raise ValueError("Not a valid ACORA backup (unreadable or missing manifest).") from e
    return manifest


def restore_backup(archive: Path, db_path: Path, uploads_dir: Path, force: bool = False) -> dict:
    manifest = verify_backup(archive)                         # nothing is touched before this passes
    if db_path.exists() and not force:
        raise FileExistsError(f"{db_path} already exists. Use --force to replace it (the old file is kept aside).")
    if db_path.exists():
        shutil.move(str(db_path), str(db_path.with_name(db_path.name + f".before-restore-{datetime.now():%Y%m%d-%H%M%S}")))
    for ext in ("-wal", "-shm"):
        leftover = Path(str(db_path) + ext)
        if leftover.exists():
            leftover.unlink()
    uploads_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db_path.write_bytes(z.read("acora.db"))
        for name in manifest["files"]:
            if name.startswith("uploads/"):
                (uploads_dir / Path(name).name).write_bytes(z.read(name))   # Path(...).name: no path traversal
    return manifest


def main() -> None:
    from config import settings
    from database.database import DB_PATH
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create"); c.add_argument("--out", default="backups")
    r = sub.add_parser("restore"); r.add_argument("archive"); r.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.cmd == "create":
        print("Backup written:", create_backup(DB_PATH, settings.upload_dir, Path(a.out)))
    else:
        m = restore_backup(Path(a.archive), DB_PATH, settings.upload_dir, a.force)
        print(f"Restored {len(m['files'])} file(s), schema version {m['schema_version']}.")


if __name__ == "__main__":
    main()
