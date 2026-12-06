"""Request/document business logic. No Streamlit code here; every call is permission-checked."""
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.security import PermissionDenied, require_request_access
from config import settings
from database.models import AuditEvent, Client, Document, Request, User
from utils.crypto import decrypt_bytes, encrypt_bytes
from utils.file_validator import InvalidUpload, validate_upload

SAMPLE_MESSAGES = [
    ("Facture fournisseur à vérifier",
     "Bonjour, veuillez vérifier cette facture fournisseur et préparer son dossier comptable."),
    ("فاتورة مورد",
     "مرحبا، الرجاء التحقق من فاتورة المورد المرفقة وإعداد الملف المحاسبي."),
    ("Justificatif manquant",
     "Bonjour, voici ma facture d'électricité du mois. Dites-moi s'il manque des pièces pour la clôture."),
]


def _audit(s: Session, user: User, action: str, detail: str, request: Request | None = None) -> None:
    s.add(AuditEvent(firm_id=user.firm_id, request_id=request.id if request else None,
                     actor=user.name, action=action, detail=detail))
    if request is not None:
        from backend import webhooks
        webhooks.emit(action, request.request_ref, request.status, request.client.reference if request.client else None)


def _next_ref(s: Session) -> str:
    year = datetime.utcnow().year
    n = (s.scalar(select(func.count(Request.id))) or 0) + 1
    return f"REQ-{year}-{n:04d}"


def _scoped_query(user: User):
    q = select(Request).where(Request.firm_id == user.firm_id)
    if user.role == "client":
        q = q.where(Request.client_id == user.client_id)
    return q


def list_clients(s: Session, user: User) -> list[Client]:
    q = select(Client).where(Client.firm_id == user.firm_id, Client.reference != "UNASSIGNED")
    if user.role == "client":
        q = q.where(Client.id == user.client_id)
    return list(s.scalars(q.order_by(Client.name)))


def list_requests(s: Session, user: User, status: str | None = None, search: str = "") -> list[Request]:
    q = _scoped_query(user)
    if status:
        q = q.where(Request.status == status)
    if search.strip():
        like = f"%{search.strip()}%"
        # the client message is encrypted at rest (not searchable); subject, reference and client name are
        q = q.join(Client, Client.id == Request.client_id).where(Request.subject.ilike(like) | Request.request_ref.ilike(like) | Client.name.ilike(like))
    return list(s.scalars(q.order_by(Request.submitted_at.desc(), Request.id.desc())))


def get_request(s: Session, user: User, request_id: int) -> Request:
    req = s.get(Request, request_id)
    if req is None:
        raise LookupError("Request not found.")
    require_request_access(user, req)
    return req


def dashboard_stats(s: Session, user: User) -> dict[str, int]:
    reqs = list_requests(s, user)
    by = lambda *st: sum(1 for r in reqs if r.status in st)  # noqa: E731
    return {
        "total": len(reqs),
        "pending": by("received", "processing", "pending_review"),
        "processed": by("pending_review", "approved", "rejected"),
        "attention": by("requires_correction", "rejected"),
        "approved": by("approved"),
    }


def create_request(s: Session, user: User, client_id: int, subject: str, description: str,
                   channel: str = "inbox", sender: str = "",
                   files: list[tuple[str, bytes]] | None = None) -> Request:
    """Create a request plus its documents atomically. Raises InvalidUpload before writing anything."""
    client = s.get(Client, client_id)
    if client is None or client.firm_id != user.firm_id or (user.role == "client" and user.client_id != client.id):
        raise PermissionDenied("You cannot create requests for this client.")
    if not (subject.strip() or description.strip()):
        raise ValueError("A request needs a subject or a description.")
    validated = [validate_upload(n, c) for n, c in (files or [])]  # validate all first

    req = Request(request_ref=_next_ref(s), firm_id=user.firm_id, client_id=client.id, channel=channel,
                  sender=sender or user.name, subject=subject.strip()[:200], description=description.strip(),
                  status="received")
    s.add(req)
    s.flush()
    _audit(s, user, "request_created", f"{req.request_ref} via {channel}", req)
    written: list[Path] = []
    try:
        for v in validated:
            path = settings.upload_dir / v.stored_name
            path.write_bytes(encrypt_bytes(v.content))      # encrypted at rest
            written.append(path)
            s.add(Document(request_id=req.id, original_name=v.original_name, stored_name=v.stored_name,
                           mime_type=v.mime_type, size_bytes=v.size_bytes, sha256=v.sha256))
            _audit(s, user, "document_uploaded", f"{v.original_name} ({v.size_bytes} bytes)", req)
        s.flush()
    except Exception:
        for p in written:
            p.unlink(missing_ok=True)
        raise
    return req


def add_documents(s: Session, user: User, request_id: int, files: list[tuple[str, bytes]]) -> int:
    req = get_request(s, user, request_id)
    if req.status in ("approved", "rejected"):
        raise ValueError("This request is closed. An accountant must reopen it before documents can be added.")
    validated = [validate_upload(n, c) for n, c in files]
    if validated and req.status == "requires_correction":
        # F7 loop: the missing/corrected documents arrived, so the file is reopened for processing
        req.status = "received"
        _audit(s, user, "request_reopened", "new documents received while waiting for documents", req)
    for v in validated:
        (settings.upload_dir / v.stored_name).write_bytes(encrypt_bytes(v.content))
        s.add(Document(request_id=req.id, original_name=v.original_name, stored_name=v.stored_name,
                       mime_type=v.mime_type, size_bytes=v.size_bytes, sha256=v.sha256))
        _audit(s, user, "document_uploaded", f"{v.original_name} ({v.size_bytes} bytes)", req)
    s.flush()
    s.refresh(req)  # make req.documents include the new rows
    return len(validated)


def read_document_bytes(s: Session, user: User, document_id: int) -> tuple[Document, bytes]:
    doc = s.get(Document, document_id)
    if doc is None:
        raise LookupError("Document not found.")
    require_request_access(user, doc.request)
    return doc, decrypt_bytes((settings.upload_dir / doc.stored_name).read_bytes())


def recent_audit(s: Session, user: User, request_id: int) -> list[AuditEvent]:
    req = get_request(s, user, request_id)
    return list(s.scalars(select(AuditEvent).where(AuditEvent.request_id == req.id).order_by(AuditEvent.id.desc())))
