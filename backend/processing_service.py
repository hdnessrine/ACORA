"""Orchestrates the agent pipeline for one request: understand -> read -> extract -> verify -> hand
to the accountant. Permission-checked, audited, and honest about failures. No approvals here."""
import json
import time
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import analysis_service as an
from backend import request_service as svc
from backend.ai_engine import ask_claude
from backend.duplicate_detector import DocFacts
from backend.bank_statement import (InvoiceRef, StatementData, extract_statement, is_statement_json, looks_like_statement)
from backend.financial_extractor import AIField, ExtractionFailure, FIELD_NAMES, InvoiceData, _normalise, extract_invoice
from backend.security import RateLimited, pipeline_limiter, require_accountant
from backend.verification_engine import DocInput, Report, verify_documents
from database.models import (AuditEvent, Document, ExtractionRecord, FieldCorrection, Request, User, VerificationResult)

LLM = Callable[[str, str], str] | None   # None = each task uses its own default model call


def latest_extraction(s: Session, document_id: int) -> ExtractionRecord | None:
    return s.scalars(select(ExtractionRecord).where(ExtractionRecord.document_id == document_id)
                     .order_by(ExtractionRecord.id.desc())).first()


def latest_verification(s: Session, request_id: int) -> VerificationResult | None:
    return s.scalars(select(VerificationResult).where(VerificationResult.request_id == request_id)
                     .order_by(VerificationResult.id.desc())).first()


def extract_request_documents(s: Session, user: User, request_id: int, llm: LLM = None,
                              force: bool = False, commit_each: bool = False) -> list[ExtractionRecord]:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    out = []
    for doc in req.documents:
        prev = latest_extraction(s, doc.id)
        if prev is not None and prev.outcome == "ok" and not force and '"rule_based_fallback"' not in prev.data_json:
            out.append(prev)      # (fallback results are retried once the AI is back)
            continue
        read = an.latest_read(s, doc.id)
        if read is None or read.status == "failed" or not any(p.text.strip() for p in read.pages):
            rec = ExtractionRecord(document_id=doc.id, outcome="skipped",
                                   error_message="Document has no readable text to extract from.")
        else:
            pages = [(p.page_number, p.text) for p in read.pages]
            twin = None if force else _identical_extraction(s, user, doc)
            if twin is not None:   # byte-identical file already extracted for this firm: no new AI call
                rec = ExtractionRecord(document_id=doc.id, outcome="ok", data_json=twin.data_json)
                svc._audit(s, user, "extraction_reused", f"{doc.original_name}: identical file already extracted", req)
            else:
                try:
                    if looks_like_statement("\n".join(t for _, t in pages)):
                        rec = ExtractionRecord(document_id=doc.id, outcome="ok",
                                               data_json=extract_statement(pages, llm=llm, client_name=req.client.name).to_json())
                    else:
                        data = extract_invoice(pages, llm=llm, client_name=req.client.name)
                        rec = ExtractionRecord(document_id=doc.id, outcome="ok", data_json=data.to_json())
                except ExtractionFailure as f:
                    if looks_like_statement("\n".join(t for _, t in pages)):   # no rule-based fallback for statements
                        rec = ExtractionRecord(document_id=doc.id, outcome=f.kind, error_message=str(f))
                        s.add(rec); svc._audit(s, user, "extraction_failed", f"{doc.original_name}: {f.kind}", req); s.flush(); out.append(rec)
                        continue
                    from backend.rule_extractor import fallback_invoice
                    fb = fallback_invoice(pages)
                    if any(x.value for x in fb.fields.values()):   # AI down: quoted rule-based values, flagged
                        rec = ExtractionRecord(document_id=doc.id, outcome="ok", data_json=fb.to_json(), error_message=str(f))
                    else:
                        rec = ExtractionRecord(document_id=doc.id, outcome=f.kind, error_message=str(f))

        s.add(rec)
        fallback = rec.outcome == "ok" and rec.error_message
        masked = ""
        if rec.outcome == "ok" and '"masked"' in rec.data_json:
            from utils.anonymize import summary as mask_summary
            masked = "; masked before AI: " + mask_summary(json.loads(rec.data_json).get("masked", {}))
        svc._audit(s, user, "extraction_fallback" if fallback else ("extraction" if rec.outcome == "ok" else "extraction_failed"),
                   f"{doc.original_name}: {rec.outcome}" + (" (rule-based, AI unavailable)" if fallback else "") + masked, req)
        s.flush()
        if commit_each:
            s.commit()    # keep the write lock short: other requests run in parallel
        out.append(rec)
    return out


def _identical_extraction(s: Session, user: User, doc: Document) -> ExtractionRecord | None:
    """An earlier successful AI extraction of a byte-identical file in the same firm, if any."""
    row = s.scalars(select(ExtractionRecord).join(Document, Document.id == ExtractionRecord.document_id)
                    .join(Request, Request.id == Document.request_id)
                    .where(Request.firm_id == user.firm_id, Document.sha256 == doc.sha256, Document.id != doc.id,
                           ExtractionRecord.outcome == "ok", ExtractionRecord.error_message == "")
                    .order_by(ExtractionRecord.id.desc())).first()
    return row


def _statement_of(s: Session, doc_id: int) -> StatementData | None:
    rec = latest_extraction(s, doc_id)
    return StatementData.from_json(rec.data_json) if rec is not None and rec.outcome == "ok" and is_statement_json(rec.data_json) else None


def _invoice_pool(s: Session, user: User, exclude_request_id: int) -> list[InvoiceRef]:
    """Invoices already known to the firm (pending or approved), to suggest which one a bank transaction pays."""
    pool = []
    rows = s.scalars(select(Document).join(Request).where(Request.firm_id == user.firm_id, Request.id != exclude_request_id,
                                                           Request.status.in_(("pending_review", "approved")))).all()
    for d in rows:
        data, _ = _data_of(s, d.id)
        if data is not None and data.value("ttc"):
            pool.append(InvoiceRef(d.request.request_ref, d.original_name, data.value("supplier_name"), data.value("invoice_number"),
                                   data.value("ttc"), data.value("invoice_date"), data.direction))
    return pool


def _facts(doc: Document, req: Request, data: InvoiceData | None) -> DocFacts:
    return DocFacts(doc_id=doc.id, request_id=req.id, request_ref=req.request_ref, file_name=doc.original_name,
                    sha256=doc.sha256, supplier=data.value("supplier_name") if data else None,
                    invoice_number=data.value("invoice_number") if data else None,
                    invoice_date=data.value("invoice_date") if data else None,
                    ttc=data.value("ttc") if data else None,
                    supplier_id=data.value("supplier_id") if data else None)


def _data_of(s: Session, doc_id: int) -> tuple[InvoiceData | None, str]:
    rec = latest_extraction(s, doc_id)
    if rec is None:
        return None, "Not extracted yet."
    if rec.outcome != "ok":
        return None, rec.error_message
    if is_statement_json(rec.data_json):
        return None, "bank statement"
    data = InvoiceData.from_json(rec.data_json)
    _apply_corrections(s, doc_id, data)
    return data, ""


def _apply_corrections(s: Session, doc_id: int, data: InvoiceData) -> None:
    """Overlay the accountant's corrections (latest per field). A corrected value is human-verified, so it counts as matching."""
    latest: dict[str, FieldCorrection] = {}
    for c in s.scalars(select(FieldCorrection).where(FieldCorrection.document_id == doc_id).order_by(FieldCorrection.id)):
        latest[c.field] = c
    for name, c in latest.items():
        fr = _normalise(name, AIField(value=c.new_value, page=None, quote=None), {})
        fr.grounded, fr.origin, fr.quote = True, "accountant", "(corrected by the accountant)"
        data.fields[name] = fr
    data.corrected = sorted(latest)


def verify_request(s: Session, user: User, request_id: int, today=None) -> VerificationResult:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    docs = []
    for d in req.documents:
        data, err = _data_of(s, d.id)
        read = an.latest_read(s, d.id)
        stmt = _statement_of(s, d.id)
        docs.append(DocInput(d.original_name, _facts(d, req, data), read.status if read else "failed", data, err,
                             client_name=req.client.name, statement=stmt))
    # candidate duplicates: every other document of the same firm that has extracted data
    others = []
    other_docs = s.scalars(select(Document).join(Request).where(Request.firm_id == user.firm_id,
                                                                Document.request_id != req.id)).all()
    for od in other_docs:
        data, _ = _data_of(s, od.id)
        others.append(_facts(od, od.request, data))
    report: Report = verify_documents(docs, others, today, invoice_pool=_invoice_pool(s, user, req.id) if any(x.statement for x in docs) else None)
    checks, dups = report.to_dicts()
    row = VerificationResult(request_id=req.id, status=report.status,
                             checks_json=json.dumps(checks, ensure_ascii=False),
                             duplicates_json=json.dumps(dups, ensure_ascii=False))
    s.add(row)
    n_err = sum(1 for c in checks if c["severity"] == "error")
    n_warn = sum(1 for c in checks if c["severity"] == "warning")
    used = ", ".join(d.original_name for d in req.documents)
    svc._audit(s, user, "verification", f"status={report.status} errors={n_err} warnings={n_warn}; documents used: {used or 'none'}", req)
    s.flush()
    return row


def run_pipeline(s: Session, user: User, request_id: int, llm: LLM = None,
                 ocr_fn=None, vision_fn=None, commit_each: bool = False) -> VerificationResult:
    """Full agent run. Ends in 'pending_review' (or 'requires_correction' if documents are missing);
    NEVER approves anything. commit_each=True commits after every step (used by parallel batches so the
    database write lock is held only for milliseconds, never across a slow AI call)."""
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    pipeline_limiter.check(user.id)
    started = time.perf_counter()
    step = (lambda: s.commit()) if commit_each else (lambda: None)
    prior = an.latest_analysis(s, req.id)
    # re-understand when never analysed, previously failed/fallback, or documents were added since
    if prior is None or prior.outcome != "ok" or prior.attachments_count != len(req.documents):
        an.analyze_request(s, user, req.id, llm=llm)
        step()
    an.read_request_documents(s, user, req.id, ocr_fn=ocr_fn, vision_fn=vision_fn)
    step()
    extract_request_documents(s, user, req.id, llm=llm, commit_each=commit_each)
    row = verify_request(s, user, req.id)
    if req.status in ("received", "processing", "requires_correction", "pending_review"):
        req.status = "requires_correction" if not req.documents else "pending_review"
    step()
    try:  # the reply draft is helpful, never essential: its failure must not break the pipeline
        from backend import reply_service
        reply_service.generate_draft(s, user, req.id, llm=llm)
    except Exception:  # noqa: BLE001
        svc._audit(s, user, "reply_draft_failed", "draft could not be created", req)
    row.processing_seconds = round(time.perf_counter() - started, 2)
    svc._audit(s, user, "pipeline_completed", f"verification={row.status} request_status={req.status} "
               f"seconds={row.processing_seconds}", req)
    s.flush()
    step()
    return row


def process_all_unprocessed(s: Session, user: User, llm: LLM = None, workers: int | None = None,
                            **kw) -> tuple[int, int, str]:
    """Runs the pipeline on every received/processing request, several in parallel (each in its own
    session/transaction). Returns (done, failed, last_error)."""
    from concurrent.futures import ThreadPoolExecutor

    from config import settings
    from database.database import session_scope
    ids = [r.id for r in svc.list_requests(s, user) if r.status in ("received", "processing")]
    s.commit()   # release anything held by the caller's session before workers start writing
    workers = max(1, min(workers or settings.workers, len(ids) or 1))
    user_id = user.id

    def work(rid: int) -> tuple[str, str]:
        try:
            with session_scope() as s2:
                u2 = s2.get(User, user_id)
                run_pipeline(s2, u2, rid, llm=llm, commit_each=True, **kw)
            return "done", ""
        except RateLimited as e:
            return "limited", str(e)
        except Exception as e:  # noqa: BLE001  one bad request must not stop the batch
            return "failed", e.__class__.__name__

    done = failed = 0
    err = ""
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for outcome, msg in pool.map(work, ids):
            if outcome == "done":
                done += 1
            else:
                failed += outcome == "failed"
                err = msg or err
    # bank statements are matched against the batch's invoices: verify them again once every invoice has been read
    with session_scope() as s2:
        u2 = s2.get(User, user_id)
        for rid in ids:
            r2 = s2.get(Request, rid)
            if r2 is not None and any(_statement_of(s2, d.id) for d in r2.documents):
                verify_request(s2, u2, rid)
    return done, failed, err


def list_audit(s: Session, user: User, limit: int = 300, action: str | None = None) -> list[AuditEvent]:
    require_accountant(user)
    q = select(AuditEvent).where(AuditEvent.firm_id == user.firm_id)
    if action:
        q = q.where(AuditEvent.action == action)
    return list(s.scalars(q.order_by(AuditEvent.id.desc()).limit(limit)))


# ---- Priorities (F10) -----------------------------------------------------------------------
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
STALE_DAYS = 3


def priority_of(s: Session, req: Request, now=None) -> tuple[str, str]:
    """Deterministic, explainable priority for the accountant's queue: (level, reason)."""
    from datetime import datetime
    now = now or datetime.utcnow()
    age = (now - req.submitted_at).days
    if req.status in ("approved", "rejected"):
        return "low", "Closed"
    v = latest_verification(s, req.id)
    if req.status == "requires_correction":
        return ("high", f"Waiting for documents for {age} days") if age >= STALE_DAYS else ("medium", "Waiting for documents")
    if v is None:
        return ("high", f"Not processed for {age} days") if age >= 2 else ("medium", "Not processed yet")
    if v.status in ("error", "needs_human_review"):
        return "high", "Verification " + ("error" if v.status == "error" else "needs human review")
    if v.status == "warning":
        return "medium", "Verification warning"
    return "low", "Verified: awaiting your approval"


def prioritized(s: Session, reqs: list[Request]) -> list[tuple[Request, str, str]]:
    rows = [(r, *priority_of(s, r)) for r in reqs]
    return sorted(rows, key=lambda t: (PRIORITY_ORDER[t[1]], t[0].submitted_at))


# ---- CSV export (F11) -----------------------------------------------------------------------
import csv  # noqa: E402
import io  # noqa: E402

CSV_COLUMNS = ["request_ref", "client_ref", "file", "invoice_number", "invoice_date", "due_date", "supplier",
               "supplier_id", "currency", "total_ht", "vat_rate_percent", "vat_amount", "total_ttc",
               "verification_status", "request_status", "unmatched_fields", "extraction_method", "customer_name", "direction", "category"]


def _safe_cell(v) -> str:
    """Neutralise spreadsheet formula injection (=, +, -, @ at the start of a cell)."""
    t = "" if v is None else str(v)
    return "\'" + t if t[:1] in ("=", "+", "-", "@", "\t", "\r") and not _is_plain_number(t) else t


def _is_plain_number(t: str) -> bool:
    try:
        float(t)
        return True
    except ValueError:
        return False


def export_csv(s: Session, user: User, request_ids: list[int] | None = None, approved_only: bool = False) -> str:
    """CSV of extracted invoice data for accounting software. Accountant-only, audited, local download."""
    require_accountant(user)
    reqs = [svc.get_request(s, user, i) for i in request_ids] if request_ids else svc.list_requests(s, user)
    if approved_only:  # only data an accountant has approved leaves the app towards accounting software
        reqs = [r for r in reqs if r.status == "approved"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_COLUMNS)
    rows = 0
    for r in reqs:
        v = latest_verification(s, r.id)
        for d in r.documents:
            rec = latest_extraction(s, d.id)
            if rec is None or rec.outcome != "ok" or is_statement_json(rec.data_json):
                continue
            data = InvoiceData.from_json(rec.data_json)
            unmatched = [k for k, f in data.fields.items() if f.value and not f.grounded]
            w.writerow([_safe_cell(x) for x in [
                r.request_ref, r.client.reference, d.original_name, data.value("invoice_number"),
                data.value("invoice_date"), data.value("due_date"), data.value("supplier_name"),
                data.value("supplier_id"), data.value("currency"), data.value("ht"), data.value("vat_rate"),
                data.value("vat_amount"), data.value("ttc"), v.status if v else "not_verified", r.status,
                " ".join(unmatched), data.method, data.value("customer_name"), data.direction, data.category]])
            rows += 1
    svc._audit(s, user, "export_csv", f"{rows} row(s) from {len(reqs)} request(s)")
    return buf.getvalue()


def impact_stats(s: Session, user: User) -> dict:
    """Agent time vs an ASSUMED manual time. Machine seconds are measured; the manual minutes per document
    are an assumption (ACORA_MANUAL_MINUTES_PER_DOC) until a pilot measures them: the UI says so."""
    from config import settings
    require_accountant(user)
    docs = machine = reqs = 0
    for r in svc.list_requests(s, user):
        v = latest_verification(s, r.id)
        if v is None or not v.processing_seconds:
            continue
        reqs += 1
        docs += len(r.documents)
        machine += v.processing_seconds
    manual = docs * settings.manual_minutes_per_doc
    return {"requests": reqs, "documents": docs, "machine_minutes": round(machine / 60, 1),
            "assumed_manual_minutes": round(manual, 1), "assumed_saved_minutes": round(max(0.0, manual - machine / 60), 1),
            "manual_minutes_per_doc": settings.manual_minutes_per_doc}


# ---- Accountant corrections (modifications are recorded, never silent) -------------------------------------------
def correct_field(s: Session, user: User, request_id: int, document_id: int, field_name: str, new_value: str, reason: str) -> FieldCorrection:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    doc = s.get(Document, document_id)
    if doc is None or doc.request_id != req.id:
        raise LookupError("Document not found in this request.")
    if req.status in ("approved", "rejected"):
        raise ValueError("This request is closed: reopen it before correcting values.")
    if field_name not in FIELD_NAMES:
        raise ValueError("This field cannot be corrected.")
    new_value, reason = (new_value or "").strip(), (reason or "").strip()
    if not new_value or len(new_value) > 200:
        raise ValueError("Enter the corrected value (200 characters at most).")
    if len(reason) < 5:
        raise ValueError("Explain the correction (at least 5 characters).")
    data, _ = _data_of(s, document_id)
    if data is None:
        raise ValueError("This document has no extracted invoice data to correct.")
    check = _normalise(field_name, AIField(value=new_value, page=None, quote=None), {})
    if not check.valid:
        raise ValueError("That value is not valid for this field (check the number or date format).")
    old = data.value(field_name) or ""
    if old == check.value:
        raise ValueError("The value is unchanged.")
    row = FieldCorrection(document_id=document_id, field=field_name, old_value=old, new_value=new_value, reason=reason,
                          by_id=user.id, by_name=user.name)
    s.add(row)
    svc._audit(s, user, "extraction_corrected", f"{doc.original_name}: {field_name} corrected by the accountant (reason {len(reason)} chars)", req)
    s.flush()
    verify_request(s, user, req.id)           # re-verify on the corrected figures
    return row


def list_corrections(s: Session, user: User, request_id: int) -> list[FieldCorrection]:
    require_accountant(user)
    req = svc.get_request(s, user, request_id)
    ids = [d.id for d in req.documents]
    if not ids:
        return []
    return list(s.scalars(select(FieldCorrection).where(FieldCorrection.document_id.in_(ids)).order_by(FieldCorrection.id.desc())))
