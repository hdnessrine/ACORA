"""Hour 2 tests: upload validation, firm isolation, request creation, stats. Uses a temp DB."""
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend import request_service as svc
from backend.security import PermissionDenied
from config import settings
from database import database as dbm
from database.models import Base, Client, Document, User
from utils.file_validator import InvalidUpload, validate_upload
from utils.sample_docs import make_invoice_pdf

PDF = make_invoice_pdf("Fournisseur Test", "T-1", "2026-11-01", [("Article", 1, 100.0)])


@pytest.fixture()
def s(tmp_path, monkeypatch):
    eng = dbm.make_engine(f"sqlite:///{tmp_path/'t.db'}")
    monkeypatch.setattr(dbm, "engine", eng)
    monkeypatch.setattr(dbm, "SessionLocal", sessionmaker(bind=eng, expire_on_commit=False))
    monkeypatch.setattr(dbm, "DB_PATH", tmp_path / "t.db")
    object.__setattr__(settings, "upload_dir", tmp_path)  # frozen dataclass override for the test
    Base.metadata.create_all(eng)
    with dbm.session_scope() as sess:
        from tests.sample_data import seed_firms
        seed_firms(sess)
        c1 = sess.scalars(select(Client).where(Client.reference == "CLI-001")).first()
        # the product is accountant-only; a client-role user exists here only to test backend scoping
        sess.add(User(firm_id=c1.firm_id, client_id=c1.id, name="Client (test only)", role="client"))
    sess = dbm.SessionLocal()
    yield sess
    sess.close()
    eng.dispose()


def users(s):
    acc1 = s.scalars(select(User).where(User.name.like("Amira%"))).one()
    cli = s.scalars(select(User).where(User.role == "client")).one()
    acc2 = s.scalars(select(User).where(User.name.like("Sami%"))).one()
    return acc1, cli, acc2


def test_valid_pdf_accepted():
    v = validate_upload("../../evil/inv.pdf", PDF)
    assert v.original_name == "inv.pdf" and v.stored_name.endswith(".pdf") and "/" not in v.stored_name


@pytest.mark.parametrize("name,content", [("a.exe", b"MZ"), ("a.pdf", b"not a pdf"), ("a.png", b""),
                                          ("a.pdf", b"%PDF-" + b"0" * (10 * 1024 * 1024 + 1)), ("noext", b"x")])
def test_invalid_uploads_rejected(name, content):
    with pytest.raises(InvalidUpload):
        validate_upload(name, content)


def test_create_request_persists_and_audits(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, "Sujet", "Bonjour", files=[("f.pdf", PDF)])
    s.commit()
    assert r.request_ref.startswith("REQ-") and r.status == "received"
    assert s.scalars(select(Document)).one().sha256
    assert len(svc.recent_audit(s, acc, r.id)) == 2  # created + uploaded


def test_invalid_file_creates_nothing(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    with pytest.raises(InvalidUpload):
        svc.create_request(s, acc, c.id, "x", "y", files=[("bad.pdf", b"nope")])
    assert svc.list_requests(s, acc) == []


def test_unauthorized_firm_access(s):
    acc1, _, acc2 = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc1.firm_id)).first()
    r = svc.create_request(s, acc1, c.id, "Secret", "d", files=[("f.pdf", PDF)])
    s.commit()
    with pytest.raises(PermissionDenied):
        svc.get_request(s, acc2, r.id)
    with pytest.raises(PermissionDenied):
        svc.read_document_bytes(s, acc2, r.documents[0].id)
    assert svc.list_requests(s, acc2) == []
    with pytest.raises(PermissionDenied):
        svc.create_request(s, acc2, c.id, "x", "y")


def test_client_sees_only_own_client_requests(s):
    acc, cli, _ = users(s)
    other = s.scalars(select(Client).where(Client.firm_id == acc.firm_id, Client.id != cli.client_id)).one()
    r = svc.create_request(s, acc, other.id, "Other client", "d")
    s.commit()
    assert svc.list_requests(s, cli) == []
    with pytest.raises(PermissionDenied):
        svc.get_request(s, cli, r.id)


def test_stats_and_search(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    svc.create_request(s, acc, c.id, "Facture garage", "révision")
    svc.create_request(s, acc, c.id, "Autre", "x")
    s.commit()
    st = svc.dashboard_stats(s, acc)
    assert st["total"] == 2 and st["pending"] == 2 and st["approved"] == 0
    assert len(svc.list_requests(s, acc, search="garage")) == 1


def test_empty_request_rejected(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    with pytest.raises(ValueError):
        svc.create_request(s, acc, c.id, " ", " ")
