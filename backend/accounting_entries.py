"""Draft journal entries (saisie comptable) from verified invoice data. PROPOSALS ONLY: nothing is ever posted.

Purchase invoice:  Dr expense (HT)  +  Dr 4456 VAT deductible  /  Cr 401 supplier (TTC)
Sales invoice:     Dr 411 customer (TTC)  /  Cr 706 sales (HT)  +  Cr 4457 VAT collected
Credit note: same lines with debit and credit swapped.
The chart of accounts is a configurable default (French PCG-style numbering): override with ACORA_ACCOUNT_PLAN (JSON), and let
the accountant confirm the expense account: the AI's category only SUGGESTS it and the entry says so.
"""
import json
import os
from dataclasses import dataclass, field
from decimal import Decimal

from backend.financial_extractor import InvoiceData, parse_amount, parse_date

DEFAULT_PLAN = {"supplier": "401", "customer": "411", "vat_deductible": "4456", "vat_collected": "4457", "sales": "706",
                "expense_default": "606"}
ACCOUNT_LABELS = {"401": "Fournisseurs", "411": "Clients", "4456": "TVA déductible", "4457": "TVA collectée", "706": "Prestations de services / ventes",
                  "606": "Achats non stockés (fournitures, énergie)", "607": "Achats de marchandises", "613": "Locations", "615": "Entretien et réparations",
                  "616": "Primes d'assurance", "622": "Honoraires", "623": "Publicité", "625": "Déplacements", "626": "Frais postaux et télécommunications",
                  "627": "Services bancaires"}
CATEGORY_KEYWORDS = [  # (keywords, expense account)
    (("repair", "maintenance", "entretien", "vehicle", "véhicule", "révision", "revision", "garage"), "615"),
    (("rent", "location", "lease", "loyer"), "613"), (("insurance", "assurance"), "616"),
    (("fee", "honorar", "consult", "audit", "legal", "service"), "622"), (("advert", "marketing", "publicit"), "623"),
    (("travel", "transport", "hotel", "déplacement", "deplacement"), "625"), (("phone", "telecom", "internet", "télécom"), "626"),
    (("bank", "banque"), "627"), (("goods", "merchandise", "resale", "marchandise"), "607"),
]


def account_plan() -> dict:
    raw = os.getenv("ACORA_ACCOUNT_PLAN", "").strip()
    return {**DEFAULT_PLAN, **(json.loads(raw) if raw else {})}


@dataclass
class EntryLine:
    account: str
    label: str
    debit: Decimal = Decimal(0)
    credit: Decimal = Decimal(0)


@dataclass
class JournalEntry:
    journal: str                    # ACH (purchases) | VTE (sales)
    date: str | None
    piece: str | None
    lines: list[EntryLine] = field(default_factory=list)
    balanced: bool = True
    notes: list[str] = field(default_factory=list)

    @property
    def total_debit(self) -> Decimal:
        return sum((l.debit for l in self.lines), Decimal(0))

    @property
    def total_credit(self) -> Decimal:
        return sum((l.credit for l in self.lines), Decimal(0))


def expense_account(category: str, plan: dict) -> tuple[str, bool]:
    """(account, certain?). The AI category is a hint: unknown categories fall back to the default and are flagged."""
    c = (category or "").lower()
    for words, acc in CATEGORY_KEYWORDS:
        if any(w in c for w in words):
            return acc, True
    return plan["expense_default"], False


def propose_entry(data: InvoiceData, tol: Decimal = Decimal("0.01")) -> JournalEntry | None:
    """None when the document is not an invoice/credit note or HT/TTC are missing: nothing is invented."""
    if data.document_type not in ("invoice", "credit_note"):
        return None
    ht, vat, ttc = (parse_amount(data.value(k)) if data.value(k) else None for k in ("ht", "vat_amount", "ttc"))
    if ht is None or ttc is None:
        return None
    plan = account_plan()
    d = parse_date(data.value("invoice_date"))
    sale = data.direction == "sale"
    entry = JournalEntry("VTE" if sale else "ACH", d.isoformat() if d else None, data.value("invoice_number"))
    party = (data.value("customer_name") if sale else data.value("supplier_name")) or ("customer" if sale else "supplier")
    vat_amount = vat if vat is not None else Decimal(0)
    if vat is None and abs(ttc - ht) > tol:
        entry.notes.append("VAT amount is missing and TTC differs from HT: the entry cannot balance. Do not post before completing the VAT.")
    credit_note = data.document_type == "credit_note"

    def line(acc, label, amount, debit_side):
        a = abs(amount)
        dr, cr = (a, Decimal(0)) if debit_side else (Decimal(0), a)
        if credit_note:
            dr, cr = cr, dr
        entry.lines.append(EntryLine(acc, label, dr, cr))

    if sale:
        line(plan["customer"], f"{party}", ttc, True)
        line(plan["sales"], f"Ventes {data.value('invoice_number') or ''}".strip(), ht, False)
        if vat_amount:
            line(plan["vat_collected"], "TVA collectée", vat_amount, False)
    else:
        acc, certain = expense_account(data.category, plan)
        if not certain:
            entry.notes.append(f"Expense account {acc} is the default: the category '{data.category or 'unknown'}' did not match a known account. Confirm it.")
        else:
            entry.notes.append(f"Expense account {acc} is suggested from the category '{data.category}': confirm it.")
        line(acc, f"{ACCOUNT_LABELS.get(acc, 'Charge')} {data.value('invoice_number') or ''}".strip(), ht, True)
        if vat_amount:
            line(plan["vat_deductible"], "TVA déductible", vat_amount, True)
        line(plan["supplier"], f"{party}", ttc, False)
    entry.balanced = abs(entry.total_debit - entry.total_credit) <= tol
    if not entry.balanced:
        entry.notes.append(f"Debit {entry.total_debit} ≠ credit {entry.total_credit}: the totals on the document do not balance. Do not post.")
    return entry
