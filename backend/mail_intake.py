"""Real email intake: RFC 822 (.eml) parsing and an IMAP connector.

A client emails the firm; ACORA turns each message into a request (sender matched to a client by its
contact address, otherwise parked under 'Unassigned sender' for the accountant to reassign). The same
email is never imported twice (Message-ID). Only PDF/JPG/PNG attachments are kept, after the same
validation as uploads; everything skipped is reported, never silently dropped.
The sender address of an email is NOT authenticated here: a failed SPF/DKIM result is flagged, and the
accountant must always confirm who the client is.
"""
import email
import imaplib
import re
from dataclasses import dataclass, field
from email import policy
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import request_service as svc
from backend.security import PermissionDenied, require_accountant
from database.models import Client, Request, User
from utils.file_validator import InvalidUpload, validate_upload

MAX_EMAIL_BYTES = 30 * 1024 * 1024
MAX_ATTACHMENTS = 10
MAX_BODY_CHARS = 20000
SIGNATURE_IMAGE_BYTES = 30 * 1024
UNASSIGNED_REF = "UNASSIGNED"


class EmailRejected(ValueError):
    pass


@dataclass
class ParsedEmail:
    message_id: str | None
    sender_email: str
    sender_name: str
    subject: str
    body: str
    attachments: list[tuple[str, bytes]] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    auth_failed: bool = False


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in ("br", "p", "div", "li", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    return re.sub(r"\n{3,}", "\n\n", "".join(p.parts)).strip()


def parse_email(raw: bytes) -> ParsedEmail:
    if len(raw) > MAX_EMAIL_BYTES:
        raise EmailRejected(f"Email exceeds {MAX_EMAIL_BYTES // (1024 * 1024)} MB.")
    try:
        msg = email.message_from_bytes(raw, policy=policy.default)
    except Exception as e:  # noqa: BLE001
        raise EmailRejected("Not a readable email message.") from e
    name, addr = parseaddr(str(msg.get("From", "")))
    if not addr or "@" not in addr:
        raise EmailRejected("The email has no valid sender address.")
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = ""
    if body_part is not None:
        content = body_part.get_content()
        body = html_to_text(content) if body_part.get_content_type() == "text/html" else content
    parsed = ParsedEmail(message_id=(str(msg.get("Message-ID", "")).strip() or None), sender_email=addr.lower(),
                         sender_name=name, subject=str(msg.get("Subject", "")).strip()[:200],
                         body=body.strip()[:MAX_BODY_CHARS])
    auth_results = str(msg.get("Authentication-Results", "")).lower() + str(msg.get("Received-SPF", "")).lower()
    parsed.auth_failed = bool(re.search(r"(dkim|spf|dmarc)=(fail|softfail|none)|^fail", auth_results)) if auth_results else False
    for part in msg.iter_attachments():
        fname = part.get_filename() or ""
        data = part.get_payload(decode=True) or b""
        if len(parsed.attachments) >= MAX_ATTACHMENTS:
            parsed.skipped.append((fname or "(unnamed)", f"more than {MAX_ATTACHMENTS} attachments"))
            continue
        if part.get("Content-ID") and part.get_content_maintype() == "image" and len(data) < SIGNATURE_IMAGE_BYTES:
            continue                                     # inline logo / signature image: not a document
        try:
            validate_upload(fname, data)
        except InvalidUpload as e:
            parsed.skipped.append((fname or "(unnamed)", str(e)))
            continue
        parsed.attachments.append((fname, data))
    return parsed


@dataclass
class IntakeResult:
    request: Request | None
    duplicate: bool = False
    unassigned: bool = False
    skipped: list[tuple[str, str]] = field(default_factory=list)


def _unassigned_client(s: Session, firm_id: int) -> Client:
    c = s.scalars(select(Client).where(Client.firm_id == firm_id, Client.reference == UNASSIGNED_REF)).first()
    if c is None:
        c = Client(firm_id=firm_id, name="Unassigned sender", reference=UNASSIGNED_REF)
        s.add(c)
        s.flush()
    return c


def intake_email(s: Session, user: User, raw: bytes, source: str = "email") -> IntakeResult:
    require_accountant(user)
    parsed = parse_email(raw)
    if parsed.message_id:
        dup = s.scalars(select(Request).where(Request.firm_id == user.firm_id,
                                              Request.message_id == parsed.message_id)).first()
        if dup is not None:
            return IntakeResult(dup, duplicate=True)
    client = s.scalars(select(Client).where(Client.firm_id == user.firm_id,
                                            Client.contact_email != "")).all()
    match = next((c for c in client if c.contact_email.lower() == parsed.sender_email), None)
    unassigned = match is None
    target = match or _unassigned_client(s, user.firm_id)
    body = parsed.body
    if parsed.auth_failed:
        body = "[Warning: the sender authentication (SPF/DKIM) did not pass: verify who really sent this.]\n\n" + body
    req = svc.create_request(s, user, target.id, parsed.subject, body, channel=source, sender=parsed.sender_email,
                             files=parsed.attachments)
    req.message_id = parsed.message_id
    svc._audit(s, user, "email_imported", f"from @{parsed.sender_email.split('@')[-1]}; {len(parsed.attachments)} "
               f"attachment(s), {len(parsed.skipped)} skipped; client {'matched' if match else 'unassigned'}", req)
    s.flush()
    return IntakeResult(req, unassigned=unassigned, skipped=parsed.skipped)


def reassign_client(s: Session, user: User, request_id: int, client_id: int) -> Request:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    client = s.get(Client, client_id)
    if client is None or client.firm_id != user.firm_id:
        raise PermissionDenied("You cannot assign a request to this client.")
    if req.status in ("approved", "rejected"):
        raise ValueError("A closed request cannot be reassigned. Reopen it first.")
    old = req.client.reference
    req.client_id = client.id
    svc._audit(s, user, "client_reassigned", f"{old} -> {client.reference}", req)
    s.flush()
    s.refresh(req)
    return req


class IMAPConnector:
    """Reads unseen messages over IMAP (SSL by default). Credentials come from the environment."""

    def __init__(self, host: str, user: str, password: str, folder: str = "INBOX", port: int = 993,
                 ssl: bool = True, factory: Callable | None = None):
        self.host, self.user, self.password, self.folder, self.port, self.ssl = host, user, password, folder, port, ssl
        self._factory = factory or (imaplib.IMAP4_SSL if ssl else imaplib.IMAP4)

    def fetch_unseen(self, limit: int = 50) -> list[tuple[bytes, bytes]]:
        box = self._factory(self.host, self.port)
        try:
            box.login(self.user, self.password)
            box.select(self.folder)
            typ, data = box.search(None, "UNSEEN")
            ids = (data[0].split() if typ == "OK" and data and data[0] else [])[:limit]
            out = []
            for i in ids:
                typ, msg = box.fetch(i, "(BODY.PEEK[])")     # PEEK: do not mark as read until imported
                if typ == "OK" and msg and isinstance(msg[0], tuple):
                    out.append((i, msg[0][1]))
            return out
        finally:
            try:
                box.logout()
            except Exception:  # noqa: BLE001
                pass

    def mark_seen(self, ids: list[bytes]) -> None:
        if not ids:
            return
        box = self._factory(self.host, self.port)
        try:
            box.login(self.user, self.password)
            box.select(self.folder)
            for i in ids:
                box.store(i, "+FLAGS", "\\Seen")
        finally:
            try:
                box.logout()
            except Exception:  # noqa: BLE001
                pass


def imap_from_env() -> IMAPConnector | None:
    import os
    host = os.getenv("ACORA_IMAP_HOST", "").strip()
    if not host:
        return None
    return IMAPConnector(host, os.getenv("ACORA_IMAP_USER", ""), os.getenv("ACORA_IMAP_PASSWORD", ""),
                         os.getenv("ACORA_IMAP_FOLDER", "INBOX"), int(os.getenv("ACORA_IMAP_PORT", "993")),
                         os.getenv("ACORA_IMAP_SSL", "true").lower() == "true")


def fetch_and_import(s: Session, user: User, connector: IMAPConnector) -> dict:
    """Imports unseen mails; marks as seen only those successfully stored (or already known)."""
    summary = {"imported": 0, "duplicates": 0, "unassigned": 0, "rejected": 0, "skipped_attachments": 0}
    done: list[bytes] = []
    for uid, raw in connector.fetch_unseen():
        try:
            res = intake_email(s, user, raw, source="email")
            s.commit()
        except EmailRejected:
            s.rollback()
            summary["rejected"] += 1
            continue
        summary["duplicates" if res.duplicate else "imported"] += 1
        summary["unassigned"] += bool(res.unassigned and not res.duplicate)
        summary["skipped_attachments"] += len(res.skipped)
        done.append(uid)
    connector.mark_seen(done)
    return summary


def drop_folder() -> "Path":
    import os
    from pathlib import Path
    from config import BASE_DIR
    return Path(os.getenv("ACORA_DROP_FOLDER") or BASE_DIR / "storage" / "inbox_drop")


def pending_in_drop_folder() -> int:
    f = drop_folder()
    return sum(1 for p in f.glob("*.eml") if p.is_file() and not p.is_symlink()) if f.exists() else 0


def import_drop_folder(s: Session, user: User) -> dict:
    """Workflow tools (Zapier + a synced Dropbox/Drive folder, Power Automate...) drop .eml files here; ACORA imports them and moves
    each file to processed/ or failed/. Only plain .eml files up to the size limit; nothing outside the folder is touched."""
    f = drop_folder()
    (f / "processed").mkdir(parents=True, exist_ok=True)
    (f / "failed").mkdir(parents=True, exist_ok=True)
    summary = {"imported": 0, "duplicates": 0, "unassigned": 0, "failed": 0}
    for p in sorted(f.glob("*.eml")):
        if not p.is_file() or p.is_symlink() or p.stat().st_size > MAX_EMAIL_BYTES:
            continue
        try:
            res = intake_email(s, user, p.read_bytes(), source="email")
            s.commit()
            summary["duplicates" if res.duplicate else "imported"] += 1
            summary["unassigned"] += bool(res.unassigned and not res.duplicate)
            p.replace(f / "processed" / p.name)
        except Exception:  # noqa: BLE001  one bad file never stops the folder
            s.rollback()
            summary["failed"] += 1
            p.replace(f / "failed" / p.name)
    return summary
