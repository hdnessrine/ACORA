"""Real email intake: RFC 822 parsing, client matching, de-duplication, attachment safety, IMAP, reassign."""
from email.message import EmailMessage

import pytest
from sqlalchemy import select

from backend import mail_intake as mi
from backend import request_service as svc
from backend.security import PermissionDenied
from database.models import Client, Request
from tests.test_pipeline import BAD_PDF, GOOD_PDF
from tests.test_requests import s, users  # noqa: F401


def eml(sender="Contact <contact@sahara-import.example>", subject="Facture", body="Bonjour", files=(), msgid="<m1@x>",
        extra=None, html=None):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, "cabinet@atlas.example", subject
    if msgid:
        m["Message-ID"] = msgid
    for k, v in (extra or {}).items():
        m[k] = v
    m.set_content(body)
    if html:
        m.add_alternative(html, subtype="html")
    for name, data, sub in files:
        m.add_attachment(data, maintype="application" if sub == "pdf" else "image", subtype=sub, filename=name)
    return m.as_bytes()


def setup_client(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    c.contact_email = "contact@sahara-import.example"
    s.commit()
    return acc, c


def test_email_becomes_request_matched_to_client_with_attachment(s):
    acc, c = setup_client(s)
    res = mi.intake_email(s, acc, eml(files=[("facture.pdf", GOOD_PDF, "pdf")])); s.commit()
    r = res.request
    assert r.client_id == c.id and r.channel == "email" and r.sender == "contact@sahara-import.example"
    assert r.subject == "Facture" and len(r.documents) == 1 and r.message_id == "<m1@x>" and not res.unassigned
    assert "email_imported" in [e.action for e in svc.recent_audit(s, acc, r.id)]


def test_same_email_is_never_imported_twice(s):
    acc, _ = setup_client(s)
    raw = eml(files=[("f.pdf", GOOD_PDF, "pdf")])
    first = mi.intake_email(s, acc, raw); s.commit()
    again = mi.intake_email(s, acc, raw); s.commit()
    assert again.duplicate and again.request.id == first.request.id
    assert len(svc.list_requests(s, acc)) == 1


def test_unknown_sender_goes_to_unassigned_then_can_be_reassigned_and_audited(s):
    acc, c = setup_client(s)
    res = mi.intake_email(s, acc, eml(sender="stranger@other.example", msgid="<m2@x>")); s.commit()
    assert res.unassigned and res.request.client.reference == mi.UNASSIGNED_REF
    assert all(cl.reference != mi.UNASSIGNED_REF for cl in svc.list_clients(s, acc))     # hidden from client pickers
    r = mi.reassign_client(s, acc, res.request.id, c.id); s.commit()
    assert r.client_id == c.id and "client_reassigned" in [e.action for e in svc.recent_audit(s, acc, r.id)]


def test_reassign_is_firm_scoped_and_blocked_when_closed(s):
    acc, c = setup_client(s)
    _, _, other = users(s)
    r = mi.intake_email(s, acc, eml(msgid="<m3@x>")).request; s.commit()
    foreign = s.scalars(select(Client).where(Client.firm_id == other.firm_id)).first()
    with pytest.raises(PermissionDenied):
        mi.reassign_client(s, acc, r.id, foreign.id)
    with pytest.raises(PermissionDenied):
        mi.reassign_client(s, other, r.id, foreign.id)
    r.status = "approved"
    with pytest.raises(ValueError, match="closed"):
        mi.reassign_client(s, acc, r.id, c.id)


def test_html_only_body_is_converted_to_text_without_scripts(s):
    acc, _ = setup_client(s)
    m = EmailMessage()
    m["From"], m["Subject"], m["Message-ID"] = "contact@sahara-import.example", "Html", "<h@x>"
    m.set_content("<html><body><p>Bonjour <b>cabinet</b></p><script>alert(1)</script><p>Voir facture</p></body></html>", subtype="html")
    p = mi.parse_email(m.as_bytes())
    assert "Bonjour cabinet" in p.body and "Voir facture" in p.body and "alert" not in p.body and "<" not in p.body


def test_unsafe_and_unsupported_attachments_are_skipped_and_reported(s):
    acc, _ = setup_client(s)
    evil_pdf = GOOD_PDF + b"\n1 0 obj << /JavaScript (app.alert(1)) >> endobj"
    raw = eml(files=[("good.pdf", GOOD_PDF, "pdf"), ("evil.pdf", evil_pdf, "pdf"), ("macro.exe", b"MZ" + b"0" * 50, "octet-stream"),
                     ("fake.png", b"not a png", "png")], msgid="<m4@x>")
    res = mi.intake_email(s, acc, raw); s.commit()
    assert [d.original_name for d in res.request.documents] == ["good.pdf"]
    assert {n for n, _ in res.skipped} == {"evil.pdf", "macro.exe", "fake.png"}


def test_inline_signature_image_ignored_attachment_limit_enforced():
    from tests.test_requests import PDF
    m = EmailMessage()
    m["From"], m["Subject"], m["Message-ID"] = "a@b.example", "s", "<sig@x>"
    m.set_content("hi")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 500
    m.add_attachment(png, maintype="image", subtype="png", filename="logo.png", cid="<logo1>")
    for i in range(12):
        m.add_attachment(PDF, maintype="application", subtype="pdf", filename=f"f{i}.pdf")
    p = mi.parse_email(m.as_bytes())
    assert "logo.png" not in [n for n, _ in p.attachments] and len(p.attachments) == mi.MAX_ATTACHMENTS
    assert len(p.skipped) == 2


def test_failed_sender_authentication_is_flagged_in_the_request(s):
    acc, _ = setup_client(s)
    raw = eml(msgid="<m5@x>", extra={"Authentication-Results": "mx.example; spf=fail smtp.mailfrom=contact@sahara-import.example; dkim=none"})
    r = mi.intake_email(s, acc, raw).request
    assert "authentication" in r.description and "verify who really sent" in r.description


@pytest.mark.parametrize("raw", [b"", b"garbage with no headers", b"From: no-address\r\n\r\nbody", b"x" * (mi.MAX_EMAIL_BYTES + 1)])
def test_unreadable_or_oversized_email_is_rejected(raw):
    with pytest.raises(mi.EmailRejected):
        mi.parse_email(raw)


def test_only_accountants_can_import(s):
    _, cli, other = users(s)
    for u in (cli,):
        with pytest.raises(PermissionDenied):
            mi.intake_email(s, u, eml())


def test_arabic_subject_and_body_survive_roundtrip(s):
    acc, _ = setup_client(s)
    r = mi.intake_email(s, acc, eml(subject="فاتورة مورد", body="مرحبا، الرجاء التحقق", msgid="<ar@x>")).request
    assert r.subject == "فاتورة مورد" and "الرجاء" in r.description


class FakeIMAP:
    """Stands in for imaplib.IMAP4_SSL: one mailbox shared across connections."""
    box = {b"1": b"", b"2": b"", b"3": b""}
    seen: list = []
    logged = []

    def __init__(self, host, port): self.host = host
    def login(self, u, p): FakeIMAP.logged.append((u, p))
    def select(self, folder): return "OK", [b"3"]
    def search(self, charset, crit): return "OK", [b" ".join(k for k in FakeIMAP.box if k not in FakeIMAP.seen)]
    def fetch(self, i, spec): return "OK", [(b"1 (BODY[] {n}", FakeIMAP.box[i]), b")"]
    def store(self, i, op, flag): FakeIMAP.seen.append(i)
    def logout(self): pass


def test_imap_fetch_imports_marks_seen_only_stored_messages_and_reports(s):
    acc, _ = setup_client(s)
    FakeIMAP.box = {b"1": eml(msgid="<i1@x>", files=[("f.pdf", GOOD_PDF, "pdf")]), b"2": b"not an email at all", b"3": eml(msgid="<i3@x>", sender="new@stranger.example")}
    FakeIMAP.seen, FakeIMAP.logged = [], []
    conn = mi.IMAPConnector("imap.test", "cabinet", "secret", factory=FakeIMAP)
    summary = mi.fetch_and_import(s, acc, conn)
    assert summary == {"imported": 2, "duplicates": 0, "unassigned": 1, "rejected": 1, "skipped_attachments": 0}
    assert sorted(FakeIMAP.seen) == [b"1", b"3"]                       # the unreadable mail is NOT marked as seen
    again = mi.fetch_and_import(s, acc, conn)                           # idempotent: nothing new unseen except the bad one
    assert again["imported"] == 0 and len(svc.list_requests(s, acc)) == 2


def test_imap_from_env(monkeypatch):
    monkeypatch.delenv("ACORA_IMAP_HOST", raising=False)
    assert mi.imap_from_env() is None
    monkeypatch.setenv("ACORA_IMAP_HOST", "imap.example.test"); monkeypatch.setenv("ACORA_IMAP_USER", "u")
    c = mi.imap_from_env()
    assert c.host == "imap.example.test" and c.port == 993 and c.ssl
