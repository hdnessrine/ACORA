"""Client files (dossiers): create clients, see each file's state, missing documents and history."""
import json
import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import analysis_service as an
from backend import request_service as svc
from backend.security import require_accountant
from database.models import AuditEvent, Client, Request, User

_REF = re.compile(r"^[A-Za-z0-9_-]{2,30}$")
_EMAIL = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")
FILE_STATE = {"received": "in_progress", "processing": "in_progress", "requires_correction": "waiting_documents",
              "pending_review": "waiting_validation", "approved": "done", "rejected": "done"}


def create_client(s: Session, user: User, name: str, reference: str, contact_email: str = "") -> Client:
    require_accountant(user)
    name, reference, contact_email = (name or "").strip(), (reference or "").strip(), (contact_email or "").strip().lower()
    if not 2 <= len(name) <= 120:
        raise ValueError("Enter the client name (2 to 120 characters).")
    if not _REF.match(reference) or reference.upper() == "UNASSIGNED":
        raise ValueError("The reference must be 2-30 letters, digits, - or _ (and not 'UNASSIGNED').")
    if contact_email and not _EMAIL.match(contact_email):
        raise ValueError("The contact e-mail address is not valid.")
    if s.scalars(select(Client).where(Client.firm_id == user.firm_id, Client.reference == reference)).first():
        raise ValueError("A client with this reference already exists.")
    if contact_email and s.scalars(select(Client).where(Client.firm_id == user.firm_id, Client.contact_email == contact_email)).first():
        raise ValueError("Another client already uses this e-mail address: incoming mail would be ambiguous.")
    c = Client(firm_id=user.firm_id, name=name, reference=reference, contact_email=contact_email)
    s.add(c)
    s.flush()
    s.add(AuditEvent(firm_id=user.firm_id, request_id=None, actor=user.name, action="client_created", detail=f"{reference} created"))
    return c


@dataclass
class ClientFile:
    client: Client
    counts: dict = field(default_factory=lambda: {"in_progress": 0, "waiting_documents": 0, "waiting_validation": 0, "done": 0})
    last_activity: object = None
    missing: list = field(default_factory=list)       # (request_ref, [documents])


def client_files(s: Session, user: User) -> list[ClientFile]:
    require_accountant(user)
    out = []
    for c in svc.list_clients(s, user):
        cf = ClientFile(c)
        for r in s.scalars(select(Request).where(Request.client_id == c.id, Request.firm_id == user.firm_id)):
            cf.counts[FILE_STATE.get(r.status, "in_progress")] += 1
            cf.last_activity = max(filter(None, [cf.last_activity, r.submitted_at]), default=None)
            if r.status == "requires_correction":
                a = an.latest_analysis(s, r.id)
                if a is not None:
                    miss = json.loads(a.missing_documents) if not r.documents else []
                    cf.missing.append((r.request_ref, miss or ["corrected / clearer document"]))
        out.append(cf)
    return sorted(out, key=lambda x: (-(x.counts["waiting_documents"] + x.counts["waiting_validation"]), x.client.name))


def client_requests(s: Session, user: User, client_id: int) -> list[Request]:
    require_accountant(user)
    c = s.get(Client, client_id)
    if c is None or c.firm_id != user.firm_id:
        raise PermissionError("You cannot access this client file.")
    return list(s.scalars(select(Request).where(Request.client_id == c.id).order_by(Request.submitted_at.desc(), Request.id.desc())))


def client_history(s: Session, user: User, client_id: int, limit: int = 80) -> list[tuple]:
    reqs = client_requests(s, user, client_id)
    ids = {r.id: r.request_ref for r in reqs}
    if not ids:
        return []
    ev = s.scalars(select(AuditEvent).where(AuditEvent.firm_id == user.firm_id, AuditEvent.request_id.in_(ids)).order_by(AuditEvent.id.desc()).limit(limit))
    return [(e.created_at, ids[e.request_id], e.action, e.actor, e.detail) for e in ev]
