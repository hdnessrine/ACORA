"""Bank statements: detection, grounded extraction, balance check, payment matching, full pipeline."""
import json
from decimal import Decimal

import pytest
from sqlalchemy import select

from backend import processing_service as ps
from backend import request_service as svc
from backend.bank_statement import (InvoiceRef, StatementData, extract_statement, is_statement_json, looks_like_statement,
                                    match_transactions, statement_checks)
from backend.financial_extractor import ExtractionFailure
from database.models import Client, Request
from tests.test_pipeline import CLASSIFY, GOOD_EXTRACT, GOOD_PDF, fake_llm, make
from tests.test_requests import s, users  # noqa: F401
from utils.sample_docs import make_bank_statement_pdf

TXNS = [("2026-11-20", "VIR Tunisie Fournitures", -446.250), ("2026-11-25", "Versement client Sahara", 1200.000)]
PDF = make_bank_statement_pdf("Societe Sahara Import SARL", "Banque Fictive", "TN59 1000 6035 1835 9847 8831", ("2026-11-01", "2026-11-30"), 5000.0, TXNS)
PAGE = ("RELEVE DE COMPTE - Banque Fictive\nTitulaire : Societe Sahara Import SARL\nIBAN : TN59 1000 6035 1835 9847 8831\nSolde initial : 5000.000 TND\n"
        "2026-11-20  VIR Tunisie Fournitures  -446.250\n2026-11-25  Versement client Sahara  1200.000\nSolde final : 5753.750 TND")


def f(v, q=None): return {"value": v, "page": 1, "quote": q or v}


STATEMENT = {"bank_name": f("Banque Fictive", "RELEVE DE COMPTE - Banque Fictive"), "account_holder": f("Societe Sahara Import SARL", "Titulaire : Societe Sahara Import SARL"),
             "opening_balance": f("5000.000", "Solde initial : 5000.000 TND"), "closing_balance": f("5753.750", "Solde final : 5753.750 TND"),
             "period_start": f("2026-11-01", None), "currency": f("TND", "Solde final : 5753.750 TND"),
             "transactions": [{"date": "2026-11-20", "label": "VIR Tunisie Fournitures", "amount": -446.25, "page": 1, "quote": "2026-11-20  VIR Tunisie Fournitures  -446.250"},
                              {"date": "2026-11-25", "label": "Versement client Sahara", "amount": "1200.000", "page": 1, "quote": "2026-11-25  Versement client Sahara  1200.000"}]}


def run(obj=None, raw=None, pages=None):
    return extract_statement(pages or [(1, PAGE)], llm=lambda p, sp: raw if raw is not None else json.dumps(obj))


def test_detection_distinguishes_statements_from_invoices():
    assert looks_like_statement(PAGE) and not looks_like_statement("FACTURE N° 1\nTotal HT : 10.000\nTVA 19%\nTotal TTC : 11.900")
    assert looks_like_statement("كشف حساب\nرصيد افتتاحي\nمدين دائن")


def test_extraction_grounds_transactions_and_accepts_json_numbers():
    st = run(STATEMENT)
    assert st.value("opening_balance") == "5000.000" and len(st.txns) == 2
    assert st.txns[0].amount == "-446.25" and st.txns[0].grounded and st.txns[1].grounded
    assert StatementData.from_json(st.to_json()).txns[1].amount == "1200.000" and is_statement_json(st.to_json())


def test_transaction_with_invented_amount_is_ungrounded():
    bad = {**STATEMENT, "transactions": [{"date": "2026-11-20", "label": "x", "amount": "-999.000", "page": 1, "quote": "2026-11-20  VIR Tunisie Fournitures  -446.250"}]}
    assert not run(bad).txns[0].grounded


def test_account_identifiers_are_masked_before_the_ai_sees_them():
    seen = []
    extract_statement([(1, PAGE)], llm=lambda p, sp: (seen.append(p), json.dumps(STATEMENT))[1])
    assert "TN59" not in seen[0] and "[IBAN_1]" in seen[0] and "5000.000" in seen[0]


def test_invalid_output_and_ai_errors_are_reported():
    with pytest.raises(ExtractionFailure) as e:
        run(raw="nonsense")
    assert e.value.kind == "invalid_response"
    def boom(p, sp): raise ConnectionError()
    with pytest.raises(ExtractionFailure) as e2:
        extract_statement([(1, PAGE)], llm=boom)
    assert e2.value.kind == "error"


def codes(checks, sev=None): return {c.code for c in checks if sev is None or c.severity == sev}


def test_balance_consistency_error_and_ok():
    ok = statement_checks("s.pdf", run(STATEMENT), Decimal("0.01"))
    assert "statement_balance" in codes(ok, "ok")
    wrong = {**STATEMENT, "closing_balance": f("5800.000", "Solde final : 5753.750 TND")}
    err = statement_checks("s.pdf", run(wrong), Decimal("0.01"))
    assert "statement_balance" in codes(err, "error")
    empty = {**STATEMENT, "transactions": [], "opening_balance": {"value": None}}
    assert {"statement_empty", "statement_missing_balance"} <= codes(statement_checks("s.pdf", run(empty), Decimal("0.01")), "warning")


def test_payment_matching_uses_amount_direction_and_date():
    st = run(STATEMENT)
    pool = [InvoiceRef("REQ-1", "inv.pdf", "Tunisie Fournitures SA", "F-2026-0142", "446.250", "2026-11-18", "purchase"),
            InvoiceRef("REQ-2", "sale.pdf", "Sahara", "V-1", "446.250", "2026-11-18", "sale"),      # a sale cannot be paid by money OUT
            InvoiceRef("REQ-3", "old.pdf", "Old", "O-1", "446.250", "2025-01-01", "purchase")]     # far too old
    msgs = [c.message for c in match_transactions("s.pdf", st, pool)]
    assert any("F-2026-0142" in m for m in msgs) and not any("V-1" in m or "O-1" in m for m in msgs)
    assert any("1 of 2 transaction(s) matched" in m for m in msgs)


def test_statement_goes_through_the_pipeline_and_suggests_the_payment(s):
    acc, inv = make(s, [("invoice.pdf", GOOD_PDF)], subject="invoice")
    ps.run_pipeline(s, acc, inv.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    c = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
    r = svc.create_request(s, acc, c.id, "Releve novembre", "Voici le releve", files=[("releve.pdf", PDF)]); s.commit()
    import fitz
    text = fitz.open(stream=PDF, filetype="pdf")[0].get_text()
    stmt = {**STATEMENT, "transactions": [{"date": "2026-11-20", "label": "VIR Tunisie Fournitures", "amount": "-446.250", "page": 1,
                                           "quote": [l for l in text.splitlines() if "VIR Tunisie" in l][0]},
                                          {"date": "2026-11-25", "label": "Versement client Sahara", "amount": "1200.000", "page": 1,
                                           "quote": [l for l in text.splitlines() if "Versement" in l][0]}],
            "opening_balance": f("5000.000", [l for l in text.splitlines() if "Solde initial" in l][0]),
            "closing_balance": f("5753.750", [l for l in text.splitlines() if "Solde final" in l][0])}
    base = fake_llm(GOOD_EXTRACT)
    llm = lambda p, sp: json.dumps(stmt) if "bank-statement extractor" in sp else base(p, sp)
    row = ps.run_pipeline(s, acc, r.id, llm=llm); s.commit()
    checks = json.loads(row.checks_json)
    msgs = " | ".join(c["message"] for c in checks)
    assert any(c["code"] == "statement_balance" and c["severity"] == "ok" for c in checks)
    assert "probably settles invoice F-2026-0142" in msgs and row.status in ("verified", "warning")
    from backend.processing_service import export_csv
    assert "releve.pdf" not in export_csv(s, acc)                    # statements are not invoices: not in the invoice export
