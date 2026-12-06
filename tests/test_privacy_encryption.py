"""Chiffrement des données + anonymisation avant l'IA (security section of the specification)."""
import json
import sqlite3

import pytest
from sqlalchemy import select, text

from backend import analysis_service as an
from backend import request_service as svc
from backend.financial_extractor import extract_invoice
from backend.request_classifier import classify_request
from config import settings
from database.models import Client, Document, ExtractionRecord, Request
from tests.test_pipeline import GOOD_EXTRACT, GOOD_PDF, fake_llm, make
from tests.test_requests import s, users  # noqa: F401
from utils import crypto
from utils.anonymize import mask_text

SECRET_LINE = "Contact: client@secret-firm.example tel +216 71 123 456 IBAN FR76 3000 6000 0112 3456 7890 189"


def test_masking_removes_identifiers_but_keeps_what_extraction_needs():
    m = mask_text(SECRET_LINE + " Total TTC : 446.250 TND MF 1234567/A/M/000 Facture F-2026-0142")
    assert "secret-firm" not in m.text and "71 123 456" not in m.text and "FR76" not in m.text
    assert "446.250" in m.text and "1234567/A/M/000" in m.text and "F-2026-0142" in m.text
    assert m.counts == {"EMAIL": 1, "PHONE": 1, "IBAN": 1}


def test_same_identifier_gets_the_same_placeholder_and_numbers_are_not_phones():
    m = mask_text("a@b.example puis a@b.example. Réf 2026/57, 12 345,500, 1 234.50, 18.500 185.000")
    assert m.text.count("[EMAIL_1]") == 2 and "[EMAIL_2]" not in m.text
    assert "2026/57" in m.text and "12 345,500" in m.text and "185.000" in m.text and "PHONE" not in m.counts


def test_ai_never_receives_masked_identifiers_in_classification_or_extraction():
    seen = []
    def spy(p, sp): seen.append(p); return json.dumps({"language": "fr", "request_type": "invoice_verification", "objective": "Verify invoice",
                                                        "required_documents": ["Supplier invoice"], "confidence": 0.9})
    classify_request("Facture", SECRET_LINE, [], llm=spy)
    assert "secret-firm" not in seen[0] and "[EMAIL_1]" in seen[0]
    page = SECRET_LINE + "\nTotal TTC : 446.250 TND"
    seen.clear()
    extract_invoice([(1, page)], llm=lambda p, sp: (seen.append(p), json.dumps({"ttc": {"value": "446.250", "page": 1, "quote": "Total TTC : 446.250 TND"}}))[1])
    assert "secret-firm" not in seen[0] and "FR76" not in seen[0] and "Total TTC : 446.250 TND" in seen[0]


def test_extraction_quote_check_still_works_with_masked_text_and_records_counts():
    page = "Client IBAN FR76 3000 6000 0112 3456 7890 189\nTotal TTC : 446.250 TND"
    d = extract_invoice([(1, page)], llm=lambda p, sp: json.dumps({"ttc": {"value": "446.250", "page": 1, "quote": "Total TTC : 446.250 TND"}}))
    assert d.fields["ttc"].grounded and d.masked == {"IBAN": 1}


def test_audit_records_what_was_masked_never_the_values(s):
    acc, cli, other = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, "Facture", SECRET_LINE); s.commit()
    from backend import processing_service as ps
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    detail = " ".join(e.detail for e in svc.recent_audit(s, acc, r.id))
    assert "masked before AI: email=1, iban=1, phone=1" in detail and "secret-firm" not in detail and "FR76" not in detail


# ---------------- encryption at rest ----------------
def test_uploaded_files_are_ciphertext_on_disk_and_roundtrip(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    doc = s.scalars(select(Document)).one()
    raw = (settings.upload_dir / doc.stored_name).read_bytes()
    assert b"%PDF" not in raw and b"Tunisie" not in raw and raw.startswith(b"gAAAA")
    _, content = svc.read_document_bytes(s, acc, doc.id)
    assert content == GOOD_PDF


def test_sensitive_database_columns_are_encrypted_but_listing_columns_are_not(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, "Sujet visible", "Message confidentiel du client 123456"); s.commit()
    from backend import processing_service as ps
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    s.expunge_all()
    con = s.get_bind().raw_connection()
    try:
        row = con.execute("select description, subject from requests").fetchone()
        assert row[0].startswith("enc:v1:") and "confidentiel" not in row[0] and row[1] == "Sujet visible"
        for table, col in (("document_pages", "text"), ("extraction_records", "data_json"), ("reply_drafts", "body")):
            for (v,) in con.execute(f"select {col} from {table}").fetchall():
                assert v is None or v == "" or v.startswith("enc:v1:"), (table, col)
    finally:
        con.close()
    assert s.get(Request, r.id).description == "Message confidentiel du client 123456"          # decrypted transparently


def test_search_uses_subject_reference_and_client_not_encrypted_text(s):
    acc, _, _ = users(s)
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    svc.create_request(s, acc, c.id, "Facture garage", "texte secret"); s.commit()
    assert len(svc.list_requests(s, acc, search="garage")) == 1 and len(svc.list_requests(s, acc, search=c.name[:6])) == 1
    assert svc.list_requests(s, acc, search="secret") == []


def test_wrong_key_fails_loudly_and_legacy_plaintext_still_reads(monkeypatch):
    token = crypto.encrypt_text("donnée sensible")
    assert crypto.decrypt_text(token) == "donnée sensible" and crypto.decrypt_text("plain old text") == "plain old text"
    assert crypto.decrypt_bytes(b"%PDF-legacy") == b"%PDF-legacy"
    from cryptography.fernet import Fernet
    monkeypatch.setenv("ACORA_ENCRYPTION_KEY", Fernet.generate_key().decode()); crypto.reset_key_cache()
    try:
        with pytest.raises(ValueError, match="cannot be decrypted"):
            crypto.decrypt_text(token)
    finally:
        monkeypatch.undo(); crypto.reset_key_cache()
    assert crypto.decrypt_text(token) == "donnée sensible"


def test_no_key_material_is_ever_tracked_by_git():
    from pathlib import Path
    gi = (Path(__file__).resolve().parent.parent / ".gitignore").read_text()
    assert "storage/.acora.key" in gi and "*.key" in gi
