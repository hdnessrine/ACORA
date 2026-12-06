"""Runs the AI analysis for a request, persists it and audits it. Permission-checked."""
import json
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import request_service as svc
from backend.ai_engine import ask_claude
from backend.request_classifier import AnalysisFailure, TYPE_LABELS, classify_request, compute_missing, rule_classify
from database.models import RequestAnalysis, User


def latest_analysis(s: Session, request_id: int) -> RequestAnalysis | None:
    return s.scalars(select(RequestAnalysis).where(RequestAnalysis.request_id == request_id)
                     .order_by(RequestAnalysis.id.desc())).first()


def analyze_request(s: Session, user: User, request_id: int,
                    llm: Callable[[str, str], str] | None = None) -> RequestAnalysis:
    """Returns the stored analysis row (outcome 'ok', or a failure row flagged for human review)."""
    req = svc.get_request(s, user, request_id)  # raises PermissionDenied / LookupError
    names = [d.original_name for d in req.documents]
    try:
        a = classify_request(req.subject, req.description, names, llm=llm)
        review, reason = a.needs_human_review, a.review_reason
        if a.mentions_attachment and not names:  # deterministic check, not left to the model
            review, reason = True, ("Client says a document is attached but none was received: ask the client "
                                    "to resend it. " + reason).strip()
        row = RequestAnalysis(
            request_id=req.id, outcome="ok", language=a.language, request_type=a.request_type,
            objective=a.objective, summary=a.summary,
            required_documents=json.dumps(a.required_documents),
            missing_documents=json.dumps(compute_missing(a.required_documents, len(names))),
            attachments_count=len(names), confidence=a.confidence,
            needs_human_review=review, review_reason=reason)
        req.request_type = TYPE_LABELS[a.request_type]
        if req.status == "received":
            req.status = "processing"  # pending document analysis
        from utils.anonymize import mask_text, summary as mask_summary
        detail = (f"type={a.request_type} confidence={a.confidence:.2f} review={review}; masked before AI: "
                  f"{mask_summary(mask_text(req.subject + chr(10) + req.description).counts)}")
        action = "ai_analysis"
    except AnalysisFailure as f:
        # AI unavailable/invalid: keep the file moving with a clearly-flagged keyword guess (retried next run)
        g = rule_classify(req.subject, req.description, names)
        row = RequestAnalysis(
            request_id=req.id, outcome="fallback", language=g.language, request_type=g.request_type,
            objective=g.objective, summary=g.summary, required_documents=json.dumps(g.required_documents),
            missing_documents=json.dumps(compute_missing(g.required_documents, len(names))),
            attachments_count=len(names), confidence=g.confidence, needs_human_review=True,
            review_reason=g.review_reason, error_message=str(f))
        req.request_type = TYPE_LABELS[g.request_type] + " (unconfirmed)"
        if req.status == "received":
            req.status = "processing"
        detail, action = f"{f.kind}: {f}", "ai_analysis_failed"
    s.add(row)
    svc._audit(s, user, action, detail, req)
    s.flush()
    return row


def analyze_unprocessed(s: Session, user: User, llm=None) -> tuple[int, int]:
    """Analyse every 'received' request visible to the user. Returns (succeeded, failed)."""
    ok = bad = 0
    for r in svc.list_requests(s, user, status="received"):
        row = analyze_request(s, user, r.id, llm=llm)
        s.commit()
        ok, bad = (ok + 1, bad) if row.outcome == "ok" else (ok, bad + 1)
    return ok, bad


# ---- Document reading (Hour 4) -------------------------------------------------------------
from backend import document_reader as dr  # noqa: E402
from database.models import Document, DocumentPage, DocumentRead  # noqa: E402


def latest_read(s: Session, document_id: int) -> DocumentRead | None:
    return s.scalars(select(DocumentRead).where(DocumentRead.document_id == document_id)
                     .order_by(DocumentRead.id.desc())).first()


def read_request_documents(s: Session, user: User, request_id: int, force: bool = False,
                           ocr_fn=None, vision_fn=None) -> list[DocumentRead]:
    """Read every document of a request that has no successful read yet. Audited, permission-checked."""
    req = svc.get_request(s, user, request_id)
    results = []
    for doc in req.documents:
        prev = latest_read(s, doc.id)
        if prev is not None and prev.status == "ok" and not force:
            results.append(prev)
            continue
        _, content = svc.read_document_bytes(s, user, doc.id)
        r = dr.read_document(content, doc.mime_type, ocr_fn=ocr_fn, vision_fn=vision_fn)
        row = DocumentRead(document_id=doc.id, status=r.status, method=r.method, page_count=len(r.pages),
                           quality=r.quality, note=r.note,
                           pages=[DocumentPage(page_number=p.page_number, text=p.text, method=p.method,
                                               quality=p.quality) for p in r.pages])
        s.add(row)
        # audit records outcome only, never the document text
        svc._audit(s, user, "document_read", f"{doc.original_name}: {r.status} via {r.method or 'n/a'}", req)
        s.flush()
        results.append(row)
    return results
