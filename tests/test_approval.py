"""Hour 8: human approval workflow, comments, reopen, reply release, schema version."""
import json

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from backend import approval_manager as am
from backend import processing_service as ps
from backend import reply_service as rs
from backend import request_service as svc
from backend.approval_manager import ApprovalError
from backend.email_connector import SimulatedConnector
from backend.security import PermissionDenied
from database import database as dbm
from database.models import (ApprovalRecord, AuditEvent, Client, OutboxMessage, ReplyDraft, Request, SchemaInfo, User)
from tests.test_pipeline import BAD_EXTRACT, BAD_PDF, GOOD_EXTRACT, GOOD_PDF, fake_llm, reset_limiter  # noqa: F401
from tests.test_requests import s, users  # noqa: F401

LONG = "Checked against the original invoice."


def make_req(s, pdf, extract, sender="client@sahara.example", subject="Facture"):
    acc, cli, other = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, subject, "Veuillez vérifier.", sender=sender,
                           files=[("f.pdf", pdf)] if pdf else [])
    s.commit()
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(extract)); s.commit()
    return acc, cli, other, r


def actions(s, acc, rid):
    return [e.action for e in svc.recent_audit(s, acc, rid)]


# ---- request decisions --------------------------------------------------------------------
def test_pipeline_never_approves_by_itself(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    assert s.get(Request, r.id).status == "pending_review"
    assert s.scalars(select(ApprovalRecord)).first() is None


def test_approve_verified_request_records_decision_and_audit(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    st = am.decision_state(s, acc, r.id)
    assert st.can_decide and not st.needs_override and st.verification_status == "verified"
    rec = am.decide(s, acc, r.id, "approve", "", reviewed=True); s.commit()
    assert s.get(Request, r.id).status == "approved"
    assert rec.decision == "approve" and rec.decided_by_id == acc.id and rec.verification_status == "verified" and not rec.override
    assert "decision_approve" in actions(s, acc, r.id)


def test_reviewed_confirmation_is_mandatory(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    with pytest.raises(ApprovalError, match="reviewed"):
        am.decide(s, acc, r.id, "approve", "", reviewed=False)
    assert s.get(Request, r.id).status == "pending_review"


def test_unknown_decision_rejected(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    with pytest.raises(ApprovalError):
        am.decide(s, acc, r.id, "auto_approve", "x" * 20, reviewed=True)


def test_error_verification_needs_override_and_reason(s):
    acc, _, _, r = make_req(s, BAD_PDF, BAD_EXTRACT)
    st = am.decision_state(s, acc, r.id)
    assert st.needs_override and st.errors == 1 and st.verification_status == "error"
    with pytest.raises(ApprovalError, match="override"):
        am.decide(s, acc, r.id, "approve", LONG, reviewed=True)
    with pytest.raises(ApprovalError, match="Explain"):
        am.decide(s, acc, r.id, "approve", "ok", reviewed=True, override=True)
    assert s.get(Request, r.id).status == "pending_review"
    rec = am.decide(s, acc, r.id, "approve", "Client confirmed the TTC by phone.", reviewed=True, override=True); s.commit()
    assert rec.override and rec.verification_status == "error" and s.get(Request, r.id).status == "approved"
    assert "approval_override" in actions(s, acc, r.id)


def test_reject_and_request_correction_need_reason(s):
    acc, _, _, r = make_req(s, BAD_PDF, BAD_EXTRACT)
    for d in ("reject", "request_correction"):
        with pytest.raises(ApprovalError, match="reason"):
            am.decide(s, acc, r.id, d, "no", reviewed=True)
    am.decide(s, acc, r.id, "reject", "Totals are wrong and the client did not respond.", reviewed=True); s.commit()
    assert s.get(Request, r.id).status == "rejected"


def test_request_correction_then_documents_reopen_the_file(s):
    acc, _, _, r = make_req(s, BAD_PDF, BAD_EXTRACT)
    am.decide(s, acc, r.id, "request_correction", "Please send a corrected invoice.", reviewed=True); s.commit()
    assert s.get(Request, r.id).status == "requires_correction"
    svc.add_documents(s, acc, r.id, [("fixed.pdf", GOOD_PDF)]); s.commit()
    assert s.get(Request, r.id).status == "received"


def test_cannot_decide_twice(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    am.decide(s, acc, r.id, "approve", "", reviewed=True); s.commit()
    with pytest.raises(ApprovalError, match="already approved"):
        am.decide(s, acc, r.id, "reject", LONG, reviewed=True)
    assert len(am.history(s, acc, r.id)) == 1


def test_race_between_two_accountants_only_one_wins(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    s2 = dbm.SessionLocal()
    try:
        req2 = s2.get(Request, r.id)                      # second accountant loaded it while pending
        am.decide(s, acc, r.id, "approve", "", reviewed=True); s.commit()
        with pytest.raises(ApprovalError, match="just decided"):
            am._transition(s2, req2, ("pending_review",), "rejected")   # their conditional UPDATE matches 0 rows
        s2.rollback()
    finally:
        s2.close()
    assert s.get(Request, r.id).status == "approved"


def test_no_verification_blocks_decision(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, "x", "y", files=[("f.pdf", GOOD_PDF)]); s.commit()
    st = am.decision_state(s, acc, r.id)
    assert not st.can_decide and "Run ACORA processing" in st.blockers[0]
    with pytest.raises(ApprovalError):
        am.decide(s, acc, r.id, "approve", "", reviewed=True)


def test_documents_added_after_verification_make_it_stale(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    svc.add_documents(s, acc, r.id, [("extra.pdf", BAD_PDF)]); s.commit()
    st = am.decision_state(s, acc, r.id)
    assert not st.can_decide and "run processing again" in st.blockers[0]
    with pytest.raises(ApprovalError):
        am.decide(s, acc, r.id, "approve", "", reviewed=True)


def test_requires_correction_request_is_not_decidable(s):
    acc, _, _, r = make_req(s, None, GOOD_EXTRACT)          # no documents
    assert s.get(Request, r.id).status == "requires_correction"
    assert not am.decision_state(s, acc, r.id).can_decide


# ---- permissions ------------------------------------------------------------------------
def test_only_accountants_of_the_firm_can_use_workflow(s):
    acc, cli, other, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    for u in (cli, other):
        for call in (lambda: am.decide(s, u, r.id, "approve", "", reviewed=True), lambda: am.decision_state(s, u, r.id),
                     lambda: am.add_comment(s, u, r.id, "hi"), lambda: am.list_comments(s, u, r.id),
                     lambda: am.history(s, u, r.id), lambda: am.reopen(s, u, r.id, LONG)):
            with pytest.raises(PermissionDenied):
                call()
    assert s.get(Request, r.id).status == "pending_review"


# ---- comments ---------------------------------------------------------------------------
def test_comments_added_listed_and_audited_without_text(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    am.add_comment(s, acc, r.id, "  Client called, secret-detail-123  "); s.commit()
    c = am.list_comments(s, acc, r.id)
    assert len(c) == 1 and c[0].text == "Client called, secret-detail-123" and c[0].author_id == acc.id
    ev = [e for e in svc.recent_audit(s, acc, r.id) if e.action == "comment_added"]
    assert ev and "secret" not in ev[0].detail
    for bad in ("", "   ", "x" * 2001):
        with pytest.raises(ApprovalError):
            am.add_comment(s, acc, r.id, bad)


# ---- reopen -----------------------------------------------------------------------------
def test_reopen_flow_is_audited_and_requires_reason(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    with pytest.raises(ApprovalError, match="approved or rejected"):
        am.reopen(s, acc, r.id, LONG)
    am.decide(s, acc, r.id, "approve", "", reviewed=True); s.commit()
    with pytest.raises(ApprovalError, match="reason"):
        am.reopen(s, acc, r.id, "no")
    am.reopen(s, acc, r.id, "New information from the client."); s.commit()
    assert s.get(Request, r.id).status == "pending_review" and "decision_reopened" in actions(s, acc, r.id)
    am.decide(s, acc, r.id, "reject", "On reflection the supplier is wrong.", reviewed=True); s.commit()
    assert [h.decision for h in am.history(s, acc, r.id)] == ["reject", "reopen", "approve"]   # nothing overwritten


def test_closed_request_rejects_new_documents(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    am.decide(s, acc, r.id, "approve", "", reviewed=True); s.commit()
    with pytest.raises(ValueError, match="closed"):
        svc.add_documents(s, acc, r.id, [("x.pdf", GOOD_PDF)])


# ---- reply release ------------------------------------------------------------------------
def current(s, acc, rid):
    d = rs.latest_draft(s, rid)
    return d, am.draft_fingerprint(d.subject, d.body)


def test_reply_release_is_simulated_audited_and_once_only(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    d, fp = current(s, acc, r.id)
    with pytest.raises(ApprovalError, match="read"):
        am.approve_and_send_reply(s, acc, r.id, d.id, fp, reviewed=False)
    assert s.scalars(select(OutboxMessage)).first() is None            # nothing leaves without approval
    msg = am.approve_and_send_reply(s, acc, r.id, d.id, fp, reviewed=True); s.commit()
    assert msg.status == "sent_simulated" and msg.external_id.startswith("sim-") and msg.to_address == "client@sahara.example"
    assert s.get(ReplyDraft, d.id).status == "sent"
    ev = [e for e in svc.recent_audit(s, acc, r.id) if e.action == "reply_released"][0]
    assert "@sahara.example" in ev.detail and "client@" not in ev.detail     # domain only in the log
    assert am.list_outbox(s, acc, r.id)[0].id == msg.id
    with pytest.raises(ApprovalError, match="already sent"):
        am.approve_and_send_reply(s, acc, r.id, d.id, fp, reviewed=True)
    assert len(s.scalars(select(OutboxMessage)).all()) == 1


def test_reply_changed_after_display_is_refused(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    d, fp = current(s, acc, r.id)
    rs.edit_draft(s, acc, r.id, "Sujet changé", "Texte entièrement différent du comptable."); s.commit()
    with pytest.raises(ApprovalError, match="already sent or replaced"):
        am.approve_and_send_reply(s, acc, r.id, d.id, fp, reviewed=True)
    d2, _ = current(s, acc, r.id)
    with pytest.raises(ApprovalError, match="changed"):
        am.approve_and_send_reply(s, acc, r.id, d2.id, "0" * 64, reviewed=True)


def test_reply_needs_valid_recipient(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT, sender="not an email")
    d, fp = current(s, acc, r.id)
    with pytest.raises(ApprovalError, match="email"):
        am.approve_and_send_reply(s, acc, r.id, d.id, fp, reviewed=True)


def test_connector_failure_does_not_mark_sent(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    d, fp = current(s, acc, r.id)

    class Down:
        def send(self, *a): raise ConnectionError("smtp down")

    with pytest.raises(ConnectionError):
        am.approve_and_send_reply(s, acc, r.id, d.id, fp, reviewed=True, connector=Down())
    s.rollback()
    assert s.get(ReplyDraft, d.id).status == "draft" and s.scalars(select(OutboxMessage)).first() is None


def test_reply_release_permissions_and_wrong_request(s):
    acc, cli, other, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    d, fp = current(s, acc, r.id)
    for u in (cli, other):
        with pytest.raises(PermissionDenied):
            am.approve_and_send_reply(s, u, r.id, d.id, fp, reviewed=True)
    r2 = make_req(s, GOOD_PDF, GOOD_EXTRACT, subject="Autre")[3]
    with pytest.raises(ApprovalError, match="not found"):
        am.approve_and_send_reply(s, acc, r2.id, d.id, fp, reviewed=True)


# ---- export + schema ----------------------------------------------------------------------
def test_csv_approved_only(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    rows = lambda txt: len(txt.strip().splitlines()) - 1   # noqa: E731
    assert rows(ps.export_csv(s, acc, approved_only=True)) == 0
    am.decide(s, acc, r.id, "approve", "", reviewed=True); s.commit()
    out = ps.export_csv(s, acc, approved_only=True)
    assert rows(out) == 1 and "approved" in out


def test_init_db_is_idempotent_and_records_schema_version(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, func
    from sqlalchemy.orm import sessionmaker
    eng = dbm.make_engine(f"sqlite:///{tmp_path / 'fresh.db'}")
    monkeypatch.setattr(dbm, "engine", eng)
    monkeypatch.setattr(dbm, "SessionLocal", sessionmaker(bind=eng, expire_on_commit=False))
    dbm.init_db()
    dbm.init_db()                                             # second start must change nothing
    with dbm.session_scope() as sess:
        assert sess.get(SchemaInfo, "schema_version").value == str(dbm.SCHEMA_VERSION) == "10"
        assert sess.scalar(select(func.count(User.id))) == 2   # seeded exactly once
    with dbm.session_scope() as sess:                         # simulate an older database being upgraded
        sess.get(SchemaInfo, "schema_version").value = "5"
    dbm.init_db()
    with dbm.session_scope() as sess:
        assert sess.get(SchemaInfo, "schema_version").value == "10"


def test_database_rejects_invalid_decision_values(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    s.add(ApprovalRecord(request_id=r.id, kind="request_decision", decision="auto_approve",
                         decided_by_id=acc.id, decided_by_name="x"))
    with pytest.raises(IntegrityError):
        s.commit()
    s.rollback()


def test_reprocessing_does_not_redraft_an_already_sent_reply(s):
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    d, fp = current(s, acc, r.id)
    am.approve_and_send_reply(s, acc, r.id, d.id, fp, reviewed=True); s.commit()
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    assert rs.latest_draft(s, r.id) is None                                   # nothing new to send
    assert len(s.scalars(select(ReplyDraft).where(ReplyDraft.request_id == r.id)).all()) == 1
    rs.generate_draft(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT), force=True)    # explicit regenerate still works
    assert rs.latest_draft(s, r.id) is not None


# ---- real SMTP connector, tested against a local in-process mail server --------------------
@pytest.fixture()
def mail_server():
    from aiosmtpd.controller import Controller

    class Catch:
        def __init__(self): self.messages = []
        async def handle_DATA(self, server, session, envelope):
            self.messages.append(envelope); return "250 OK"

    import socket
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]          # a free port, released just before the server takes it
    h = Catch()
    c = Controller(h, hostname="127.0.0.1", port=port, ready_timeout=30)
    c.start()
    yield h, port
    c.stop()


def test_smtp_connector_really_delivers_utf8_message(mail_server):
    from backend.email_connector import SMTPConnector
    h, port = mail_server
    res = SMTPConnector("127.0.0.1", port, "cabinet@atlas.example", starttls=False).send(
        "client@sahara.example", "مستندات مطلوبة", "Bonjour, il manque la facture. شكرا")
    assert res.status == "sent" and res.external_id.startswith("<")
    assert len(h.messages) == 1 and h.messages[0].rcpt_tos == ["client@sahara.example"]
    raw = h.messages[0].content.decode("utf-8", "replace")
    assert "il manque la facture" in raw or "Content-Transfer-Encoding" in raw


def test_smtp_failure_and_header_injection_are_refused():
    from backend.email_connector import SMTPConnector
    with pytest.raises(OSError):                                 # nothing listening: must raise, not pretend
        SMTPConnector("127.0.0.1", 1, "a@b.example", starttls=False, timeout=2).send("c@d.example", "s", "b")
    with pytest.raises(ValueError):
        SMTPConnector("127.0.0.1", 1, "a@b.example", starttls=False).send("c@d.example\nBcc: evil@x.example", "s", "b")
    with pytest.raises(ValueError):
        SMTPConnector("127.0.0.1", 1, "a@b.example", starttls=False).send("c@d.example", "hi\r\nBcc: evil@x.example", "b")


def test_released_reply_really_sent_through_smtp_is_marked_sent_not_simulated(s, mail_server):
    from backend.email_connector import SMTPConnector
    h, port = mail_server
    acc, _, _, r = make_req(s, GOOD_PDF, GOOD_EXTRACT)
    d, fp = current(s, acc, r.id)
    msg = am.approve_and_send_reply(s, acc, r.id, d.id, fp, reviewed=True,
                                    connector=SMTPConnector("127.0.0.1", port, "cabinet@atlas.example", starttls=False))
    assert msg.status == "sent" and len(h.messages) == 1


def test_get_connector_defaults_to_simulated_and_uses_env(monkeypatch):
    from backend.email_connector import SMTPConnector, SimulatedConnector, get_connector
    monkeypatch.delenv("ACORA_SMTP_HOST", raising=False)
    assert isinstance(get_connector(), SimulatedConnector)
    monkeypatch.setenv("ACORA_SMTP_HOST", "smtp.example.test")
    monkeypatch.delenv("ACORA_SMTP_USER", raising=False)
    assert isinstance(get_connector(), SimulatedConnector)          # remote host without credentials yet: nothing is really sent
    monkeypatch.setenv("ACORA_SMTP_USER", "me@example.test")
    assert isinstance(get_connector(), SimulatedConnector)          # a login without its password is still "not set up"
    monkeypatch.setenv("ACORA_SMTP_PASSWORD", "app-password-1234")
    c = get_connector()
    assert isinstance(c, SMTPConnector) and c.host == "smtp.example.test" and c.port == 587


# ---- TLS: verified certificates, STARTTLS and implicit SSL, no clear text to remote hosts ----
@pytest.fixture(scope="module")
def tls_material(tmp_path_factory):
    """A throw-away self-signed certificate for 'localhost' (test only)."""
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    d = tmp_path_factory.mktemp("tls")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
            .sign(key, hashes.SHA256()))
    (d / "c.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (d / "k.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                                serialization.NoEncryption()))
    return d / "c.pem", d / "k.pem"


def _tls_server(tls_material, implicit: bool):
    import socket
    import ssl
    from aiosmtpd.controller import Controller
    cert, key = tls_material
    srv = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    srv.load_cert_chain(cert, key)

    class Catch:
        def __init__(self): self.messages = []
        async def handle_DATA(self, server, session, envelope):
            self.messages.append((envelope, session.ssl is not None)); return "250 OK"

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0)); port = sock.getsockname()[1]
    h = Catch()
    c = Controller(h, hostname="127.0.0.1", port=port, ssl_context=srv if implicit else None,
                   tls_context=None if implicit else srv, require_starttls=not implicit, ready_timeout=30)
    c.start()
    return h, port, c


def _trusting(cert):
    import ssl
    ctx = ssl.create_default_context(cafile=str(cert))
    return ctx


def test_starttls_delivery_verifies_the_certificate(tls_material):
    from backend.email_connector import SMTPConnector
    h, port, c = _tls_server(tls_material, implicit=False)
    try:
        res = SMTPConnector("localhost", port, "cabinet@atlas.example", security="starttls",
                            tls_context=_trusting(tls_material[0])).send("client@sahara.example", "Sujet", "Bonjour")
        assert res.status == "sent" and h.messages and h.messages[0][1] is True        # delivered over an encrypted session
        with pytest.raises(Exception):                                                  # default trust store: self-signed cert REJECTED
            SMTPConnector("localhost", port, "cabinet@atlas.example", security="starttls").send("a@b.example", "s", "b")
    finally:
        c.stop()


def test_implicit_ssl_delivery(tls_material):
    from backend.email_connector import SMTPConnector
    h, port, c = _tls_server(tls_material, implicit=True)
    try:
        res = SMTPConnector("localhost", port, "cabinet@atlas.example", security="ssl",
                            tls_context=_trusting(tls_material[0])).send("client@sahara.example", "Sujet", "Bonjour")
        assert res.status == "sent" and len(h.messages) == 1      # the server speaks TLS only, so delivery proves encryption
    finally:
        c.stop()


def test_plain_smtp_to_a_remote_host_is_refused_at_construction():
    from backend.email_connector import SMTPConnector
    with pytest.raises(ValueError, match="only allowed to localhost"):
        SMTPConnector("smtp.provider.example", 25, "a@b.example", "user", "pw", security="none")
    with pytest.raises(ValueError):
        SMTPConnector("smtp.provider.example", 25, "a@b.example", starttls=False)
    with pytest.raises(ValueError, match="security must be"):
        SMTPConnector("localhost", 25, "a@b.example", security="tls1.0")
    assert SMTPConnector("127.0.0.1", 25, "a@b.example", security="none").security == "none"
