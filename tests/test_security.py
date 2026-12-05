"""Hour 7: access control, uploads, injection, audit hygiene, rate limiting, secrets."""
import re
from pathlib import Path

import pytest
from sqlalchemy import select

from backend import analysis_service as an
from backend import processing_service as ps
from backend import request_service as svc
from backend.security import PermissionDenied, RateLimited, RateLimiter, require_accountant
from database.models import AuditEvent, Client, User
from tests.test_requests import PDF, s, users  # noqa: F401
from utils.file_validator import InvalidUpload, validate_upload

ROOT = Path(__file__).resolve().parent.parent


def test_pdf_with_active_content_rejected():
    for marker in (b"/JavaScript", b"/Launch", b"/EmbeddedFile", b"/OpenAction"):
        with pytest.raises(InvalidUpload):
            validate_upload("x.pdf", PDF + b"\n1 0 obj << " + marker + b" >> endobj")


@pytest.mark.parametrize("name", ["inv.pdf.exe", "inv.php", "inv.svg", "../../x.html", "inv.PDF.js"])
def test_dangerous_names_rejected(name):
    with pytest.raises(InvalidUpload):
        validate_upload(name, PDF)


def test_extension_spoofing_rejected():
    with pytest.raises(InvalidUpload):
        validate_upload("a.png", PDF)          # PDF bytes named .png
    with pytest.raises(InvalidUpload):
        validate_upload("a.pdf", b"\x89PNG\r\n\x1a\n" + b"0" * 50)


def test_stored_name_never_contains_user_input():
    v = validate_upload("..\\..\\windows\\system32\\evil name.pdf", PDF)
    assert re.fullmatch(r"[0-9a-f]{32}\.pdf", v.stored_name) and "/" not in v.original_name and "\\" not in v.original_name.replace("\\", "") 


def test_client_role_cannot_run_sensitive_operations(s):
    acc, cli, _ = users(s)
    with pytest.raises(PermissionDenied):
        require_accountant(cli)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, "x", "y")
    s.commit()
    for fn in (ps.run_pipeline, ps.verify_request, ps.extract_request_documents):
        with pytest.raises(PermissionDenied):
            fn(s, cli, r.id)
    with pytest.raises(PermissionDenied):
        ps.list_audit(s, cli)


def test_other_firm_cannot_process_or_see_audit(s):
    acc, _, other = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, "x", "y")
    s.commit()
    for fn in (ps.run_pipeline, ps.verify_request, ps.extract_request_documents, an.analyze_request):
        with pytest.raises(PermissionDenied):
            fn(s, other, r.id)
    assert all(e.firm_id == other.firm_id for e in ps.list_audit(s, other))
    assert len(ps.list_audit(s, other)) == 0 and len(ps.list_audit(s, acc)) >= 1


def test_audit_log_has_no_document_text(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, "Sujet secret", "Texte confidentiel 123456", files=[("f.pdf", PDF)])
    s.commit()
    an.read_request_documents(s, acc, r.id)
    s.commit()
    blob = " ".join(e.detail for e in s.scalars(select(AuditEvent)))
    for secret in ("Texte confidentiel", "123456", "Tunisie", "Fournisseur Test", "TND"):
        assert secret not in blob


def test_rate_limiter_blocks_and_recovers():
    t = [0.0]
    lim = RateLimiter(2, 60, clock=lambda: t[0])
    lim.check(1); lim.check(1)
    with pytest.raises(RateLimited):
        lim.check(1)
    lim.check(2)               # other user unaffected
    t[0] = 61
    lim.check(1)               # window passed


def test_no_secrets_in_repo_and_env_ignored():
    gi = (ROOT / ".gitignore").read_text()
    assert ".env" in gi.splitlines() and "*.db" in gi
    pat = re.compile(r"sk-[A-Za-z0-9_\-]{20,}|sk-or-v1-[A-Za-z0-9]{10,}|Bearer [A-Za-z0-9\-_]{20,}")
    for p in list(ROOT.rglob("*.py")) + list(ROOT.rglob("*.md")) + [ROOT / ".env.example"]:
        if ".venv" in p.parts or "__pycache__" in p.parts:
            continue
        assert not pat.search(p.read_text(encoding="utf-8", errors="ignore")), p
    assert "OPENROUTER" not in (ROOT / ".env.example").read_text()
