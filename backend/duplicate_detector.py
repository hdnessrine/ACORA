"""Duplicate detection using several signals, never a single field.

Levels: exact_file (same SHA-256) > likely (invoice no.+supplier, or >=2 weaker signals) > possible.
A duplicate is a *warning for the accountant*, never an automatic rejection.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal

from backend.financial_extractor import parse_amount

_LEGAL_SUFFIX = re.compile(r"\b(sarl|sa|suarl|sas|ste|societe|société|ltd|llc|inc|co)\b", re.I)


@dataclass
class DocFacts:
    doc_id: int
    request_id: int
    request_ref: str
    file_name: str
    sha256: str
    supplier: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None   # ISO
    ttc: str | None = None
    supplier_id: str | None = None


@dataclass
class DuplicateMatch:
    other_doc_id: int
    other_request_ref: str
    other_file_name: str
    signals: list[str] = field(default_factory=list)
    level: str = "possible"


def norm_supplier(s: str | None) -> str | None:
    if not s:
        return None
    t = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    t = _LEGAL_SUFFIX.sub(" ", t.replace(".", ""))  # "S.A." -> "sa" -> removed
    t = re.sub(r"[^a-z0-9\u0600-\u06ff]+", "", t)
    return t or None


def norm_number(n: str | None) -> str | None:
    if not n:
        return None
    t = re.sub(r"[^a-z0-9]", "", n.lower())
    return t or None


def _same_amount(a: str | None, b: str | None) -> bool:
    x, y = parse_amount(a), parse_amount(b)
    return x is not None and y is not None and abs(x - y) <= Decimal("0.001")


def compare(a: DocFacts, b: DocFacts) -> DuplicateMatch | None:
    signals: list[str] = []
    if a.sha256 and a.sha256 == b.sha256:
        signals.append("same_file_hash")
    sa, sb = norm_supplier(a.supplier), norm_supplier(b.supplier)
    na, nb = norm_number(a.invoice_number), norm_number(b.invoice_number)
    same_supplier = bool(sa and sa == sb)
    if na and na == nb and same_supplier:
        signals.append("same_invoice_number_and_supplier")
    elif na and na == nb:
        signals.append("same_invoice_number")
    if a.invoice_date and a.invoice_date == b.invoice_date and _same_amount(a.ttc, b.ttc):
        signals.append("same_date_and_total")
    if same_supplier and _same_amount(a.ttc, b.ttc):
        signals.append("same_supplier_and_total")
    if not signals:
        return None
    if "same_file_hash" in signals:
        level = "exact_file"
    elif "same_invoice_number_and_supplier" in signals or len(signals) >= 2:
        level = "likely"
    else:
        level = "possible"
    return DuplicateMatch(b.doc_id, b.request_ref, b.file_name, signals, level)


def find_duplicates(candidate: DocFacts, others: list[DocFacts]) -> list[DuplicateMatch]:
    order = {"exact_file": 0, "likely": 1, "possible": 2}
    found = [m for o in others if o.doc_id != candidate.doc_id and (m := compare(candidate, o))]
    return sorted(found, key=lambda m: order[m.level])


def norm_id(s: str | None) -> str | None:
    t = re.sub(r"[^a-z0-9]", "", (s or "").lower())
    return t or None


def identity_conflicts(doc: DocFacts, pool: list[DocFacts]) -> list[tuple[DocFacts, str]]:
    """A supplier is identified by name AND tax id. Same id with another name, or same name with another id,
    is suspicious (typo, wrong supplier, or an altered document): reported as a warning, never auto-decided."""
    out = []
    n, i = norm_supplier(doc.supplier), norm_id(doc.supplier_id)
    for o in pool:
        if o.doc_id == doc.doc_id:
            continue
        on, oi = norm_supplier(o.supplier), norm_id(o.supplier_id)
        if i and oi and i == oi and n and on and n != on:
            out.append((o, "same_tax_id_different_name"))
        elif n and on and n == on and i and oi and i != oi:
            out.append((o, "same_name_different_tax_id"))
    return out
