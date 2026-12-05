"""Independent, deterministic invoice reader (French / English / Arabic labels, no AI).

Three jobs:
1. CROSS-CHECK the AI: if AI and rules both read a value and disagree, the document goes to a human.
2. FILL GAPS: a value the AI left empty but the rules found (with a verbatim quote) is added, marked
   origin="rule_based".
3. FALLBACK: if the AI is unavailable, these results are used (always flagged for human review).
Rules only return what they can quote from the text; they never guess. Supplier names are not extracted
by rules (too ambiguous): that stays AI-only.
"""
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal

from backend.financial_extractor import FieldResult, InvoiceData, parse_amount, parse_date

_SEP = r"[ \t:\-–]*"                        # same-line separators only: never jump to the next line
_NUM = r"(-?\d[\d .,\u00a0]*\d|-?\d)"        # a number such as 375.000 / 1 234,50
_FLAGS = re.IGNORECASE | re.UNICODE

NUMBER_LABELS = r"(?:facture|invoice|فاتورة)\s*(?:n[°o]\.?|no\.?|number|num[ée]ro|#|رقم|عدد)?"
PATTERNS = {
    "invoice_number": re.compile(NUMBER_LABELS + _SEP + r"([A-Z0-9][A-Z0-9\-/._]{2,})", _FLAGS),
    "invoice_date": re.compile(r"(?:date(?:\s+(?:de\s+)?(?:facture|invoice))?|التاريخ)" + _SEP
                               + r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})", _FLAGS),
    "due_date": re.compile(r"(?:due\s*date|date\s+d['’]?\s*[ée]ch[ée]ance|[ée]ch[ée]ance|تاريخ الاستحقاق)" + _SEP
                           + r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{4})", _FLAGS),
    "ht": re.compile(r"(?:total\s*(?:ht|h\.t\.|excl[^:\d]{0,20}|hors\s*taxes?)|montant\s*ht|sous[- ]total|subtotal|net\s*ht"
                     r"|المجموع\s*دون[^:\d]{0,25}|المجموع\s*خارج[^:\d]{0,25})" + _SEP + _NUM, _FLAGS),
    "ttc": re.compile(r"(?:total\s*(?:ttc|t\.t\.c\.|incl[^:\d]{0,20}|toutes\s*taxes[^:\d]{0,10})|montant\s*ttc|net\s*[àa]\s*payer"
                      r"|amount\s*due|total\s*due|grand\s*total|المجموع\s*مع[^:\d]{0,25}|المبلغ\s*الجملي[^:\d]{0,15})" + _SEP + _NUM, _FLAGS),
}
VAT_LINE = re.compile(r"(?:tva|vat|t\.v\.a\.|الأداء على القيمة المضافة|الأداء)\s*(?:\(?\s*(\d{1,2}(?:[.,]\d+)?)\s*%\s*\)?|%\s*(\d{1,2}(?:[.,]\d+)?))"
                      + _SEP + _NUM, _FLAGS)
CURRENCY = re.compile(r"\b(TND|EUR|USD|MAD|DZD|DT)\b|دينار|€", _FLAGS)


@dataclass
class RuleHit:
    value: str
    page: int
    quote: str


def _clean(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip(" :-–.")


def read_invoice_by_rules(pages: list[tuple[int, str]]) -> dict[str, RuleHit]:
    """Returns {field: RuleHit} for the fields found. Totals use the LAST match (final totals come last)."""
    hits: dict[str, RuleHit] = {}
    for page_no, text in pages:
        text = unicodedata.normalize("NFKC", text)
        for name, rx in PATTERNS.items():
            found = list(rx.finditer(text))
            if not found:
                continue
            m = found[-1] if name in ("ht", "ttc") else found[0]
            raw = _clean(m.group(m.lastindex))
            ok = (parse_amount(raw) is not None) if name in ("ht", "ttc") else (
                parse_date(raw.replace(".", "/")) is not None if "date" in name else bool(re.search(r"\d", raw)))
            if name == "invoice_number" and not re.search(r"\d", raw):
                continue
            if ok and (name not in hits or name in ("ht", "ttc")):
                hits[name] = RuleHit(raw, page_no, _clean(m.group(0)))
        vats = list(VAT_LINE.finditer(text))
        if vats:
            m = vats[-1]
            rate = _clean(m.group(1) or m.group(2)).replace(",", ".")
            amount = _clean(m.group(3))
            if parse_amount(amount) is not None:
                hits["vat_rate"] = RuleHit(rate, page_no, _clean(m.group(0)))
                hits["vat_amount"] = RuleHit(amount, page_no, _clean(m.group(0)))
        cur = CURRENCY.search(text)
        if cur and "currency" not in hits:
            tok = cur.group(0)
            hits["currency"] = RuleHit({"دينار": "TND", "€": "EUR", "DT": "TND"}.get(tok, tok.upper()), page_no, tok)
    return hits


def _same(field: str, a: str, b: str) -> bool:
    if field in ("ht", "ttc", "vat_amount", "vat_rate"):
        x, y = parse_amount(a), parse_amount(b)
        return x is not None and y is not None and abs(x - y) <= Decimal("0.001")
    if field in ("invoice_date", "due_date"):
        return parse_date(a.replace(".", "/")) == parse_date(b.replace(".", "/")) and parse_date(a) is not None
    return re.sub(r"[^a-z0-9]", "", a.lower()) == re.sub(r"[^a-z0-9]", "", b.lower())


COMPARABLE = ("invoice_number", "invoice_date", "ht", "vat_amount", "ttc")


def cross_check(data: InvoiceData, pages: list[tuple[int, str]]) -> None:
    """Mutates `data`: fills gaps the AI left, records disagreements in data.rule_mismatches."""
    hits = read_invoice_by_rules(pages)
    for name in COMPARABLE + ("vat_rate", "due_date", "currency"):
        hit = hits.get(name)
        if hit is None:
            continue
        cur = data.fields.get(name) or FieldResult()
        if not cur.value:                                   # AI left it empty, rules found a quoted value
            from backend.financial_extractor import _normalise, AIField
            fr = _normalise(name, AIField(value=hit.value, page=hit.page, quote=hit.quote), dict(pages))
            fr.origin = "rule_based"
            if fr.grounded and fr.valid:
                data.fields[name] = fr
                data.rule_filled.append(name)
        elif name in COMPARABLE and not _same(name, cur.value, hit.value):
            data.rule_mismatches.append(name)


def fallback_invoice(pages: list[tuple[int, str]]) -> InvoiceData:
    """Used when the AI is unavailable: only quoted, grounded values; always flagged for human review."""
    from backend.financial_extractor import AIField, _normalise
    data = InvoiceData(method="rule_based_fallback",
                       interpretation_notes="AI unavailable: values below were read by fixed rules only.")
    page_map = dict(pages)
    for name, hit in read_invoice_by_rules(pages).items():
        fr = _normalise(name, AIField(value=hit.value, page=hit.page, quote=hit.quote), page_map)
        fr.origin = "rule_based"
        data.fields[name] = fr
    return data
