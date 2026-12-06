"""Draft journal entries + Excel/CSV journal export."""
import csv
import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from backend import approval_manager as am
from backend import exports
from backend import processing_service as ps
from backend.accounting_entries import expense_account, propose_entry, account_plan
from backend.financial_extractor import FieldResult, InvoiceData
from backend.security import PermissionDenied
from tests.test_pipeline import GOOD_EXTRACT, GOOD_PDF, fake_llm, make
from tests.test_requests import s, users  # noqa: F401


def inv(direction="purchase", category="", doc_type="invoice", **vals):
    base = dict(supplier_name="Tunisie Fournitures SA", customer_name="Societe Sahara", invoice_number="F-1", invoice_date="2026-11-18",
                ht="375.000", vat_amount="71.250", ttc="446.250")
    base.update(vals)
    d = InvoiceData(direction=direction, category=category, document_type=doc_type)
    for k, v in base.items():
        d.fields[k] = FieldResult(value=v, raw=v, page=1, quote=v, grounded=True)
    return d


def test_purchase_entry_is_balanced_with_expense_vat_and_supplier_lines():
    e = propose_entry(inv(category="Vehicle maintenance"))
    assert e.journal == "ACH" and e.balanced and e.date == "2026-11-18" and e.piece == "F-1"
    lines = {l.account: l for l in e.lines}
    assert lines["615"].debit == Decimal("375.000") and lines["4456"].debit == Decimal("71.250") and lines["401"].credit == Decimal("446.250")
    assert e.total_debit == e.total_credit == Decimal("446.250")


def test_sales_invoice_and_credit_note():
    sale = propose_entry(inv(direction="sale"))
    lines = {l.account: l for l in sale.lines}
    assert sale.journal == "VTE" and lines["411"].debit == Decimal("446.250") and lines["706"].credit == Decimal("375.000") and lines["4457"].credit == Decimal("71.250")
    cn = propose_entry(inv(doc_type="credit_note", ht="-375.000", vat_amount="-71.250", ttc="-446.250"))
    assert cn.balanced and {l.account: l for l in cn.lines}["401"].debit == Decimal("446.250")          # swapped sides


def test_unbalanced_documents_are_flagged_not_hidden():
    e = propose_entry(inv(ttc="520.000"))
    assert not e.balanced and any("Do not post" in n for n in e.notes)
    nv = propose_entry(inv(vat_amount=None))
    assert not nv.balanced and any("VAT amount is missing" in n for n in nv.notes)


def test_nothing_is_invented_when_data_is_missing_or_not_an_invoice():
    assert propose_entry(inv(ht=None)) is None and propose_entry(inv(ttc=None)) is None and propose_entry(inv(doc_type="other")) is None


def test_expense_account_is_a_suggestion_with_a_flagged_default():
    assert expense_account("Software licence", account_plan()) == ("606", False)
    assert expense_account("Car repair", account_plan()) == ("615", True)
    e = propose_entry(inv(category="mystery stuff xyz"))
    assert any("default" in n and "Confirm" in n for n in e.notes)


def test_account_plan_is_configurable(monkeypatch):
    monkeypatch.setenv("ACORA_ACCOUNT_PLAN", '{"supplier": "4011", "vat_deductible": "4366"}')
    e = propose_entry(inv(category="repair"))
    assert {l.account for l in e.lines} == {"615", "4366", "4011"}


def approved(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    ps.run_pipeline(s, acc, r.id, llm=fake_llm({**GOOD_EXTRACT, "direction": "purchase", "category": "office supplies"} if False else GOOD_EXTRACT)); s.commit()
    am.decide(s, acc, r.id, "approve", "", reviewed=True); s.commit()
    return acc, r


def test_journal_csv_and_excel_exports_only_approved_data(s):
    acc, r = approved(s)
    rows = list(csv.DictReader(io.StringIO(exports.export_journal_csv(s, acc))))
    assert len(rows) == 3 and rows[0]["journal"] == "ACH" and rows[0]["request_ref"] == r.request_ref
    assert sum(Decimal(x["debit"] or 0) for x in rows) == sum(Decimal(x["credit"] or 0) for x in rows) == Decimal("446.250")
    wb = load_workbook(io.BytesIO(exports.export_xlsx(s, acc)))
    assert wb.sheetnames == ["Invoices", "Journal entries"]
    j = wb["Journal entries"]
    assert j.max_row == 4 and isinstance(j.cell(2, 7).value, float) or isinstance(j.cell(3, 7).value, float)   # numeric cells
    inv_sheet = wb["Invoices"]
    assert inv_sheet.cell(1, 1).value == "request_ref" and inv_sheet.max_row == 2


def test_exports_exclude_unapproved_and_are_audited_and_permissioned(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(GOOD_EXTRACT)); s.commit()
    assert len(list(csv.DictReader(io.StringIO(exports.export_journal_csv(s, acc))))) == 0              # pending: not exported
    assert len(list(csv.DictReader(io.StringIO(exports.export_journal_csv(s, acc, approved_only=False))))) == 3
    assert {"export_journal_csv"} <= {e.action for e in ps.list_audit(s, acc)}
    _, cli, other = users(s)
    with pytest.raises(PermissionDenied):                      # a client-role user can never export
        exports.export_xlsx(s, cli)
    with pytest.raises(PermissionDenied):
        exports.export_journal_csv(s, cli)
    assert list(csv.DictReader(io.StringIO(exports.export_journal_csv(s, other, approved_only=False)))) == []   # another firm sees none of ours


def test_excel_neutralises_formula_injection(s):
    acc, r = make(s, [("good.pdf", GOOD_PDF)])
    evil = {**GOOD_EXTRACT, "supplier_name": {"value": "=HYPERLINK(\"http://evil\")", "page": 1, "quote": "Tunisie Fournitures SA"}}
    ps.run_pipeline(s, acc, r.id, llm=fake_llm(evil)); s.commit()
    wb = load_workbook(io.BytesIO(exports.export_xlsx(s, acc, approved_only=False)))
    for sheet in wb:
        for row in sheet.iter_rows(values_only=True):
            for v in row:
                assert not (isinstance(v, str) and v.startswith("=")), v
