"""Core verification: arithmetic, missing info, inconsistencies, duplicates, uncertainty.

Pure functions over validated data (no DB, no AI) so every rule is unit-testable.
Never labels a document fraudulent: it reports checks and the accountant decides.
Overall status precedence: needs_human_review > error > warning > verified.
"""
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal

from backend.duplicate_detector import DocFacts, DuplicateMatch, find_duplicates, identity_conflicts, norm_supplier
from backend.financial_extractor import InvoiceData, parse_amount, parse_date
from config import accepted_vat_rates, settings

ERROR, WARNING, INFO, OK = "error", "warning", "info", "ok"


@dataclass
class Check:
    code: str
    severity: str  # error | warning | info | ok
    message: str
    document: str | None = None
    fields: list[str] = field(default_factory=list)


@dataclass
class DocInput:
    """One document ready for verification."""
    name: str
    facts: DocFacts
    read_status: str                    # ok | needs_review | failed
    data: InvoiceData | None            # None when extraction failed/skipped
    extraction_error: str = ""
    client_name: str | None = None      # the accounting client this request belongs to
    statement: object | None = None     # StatementData when the document is a bank statement


@dataclass
class Report:
    status: str
    checks: list[Check]
    duplicates: dict[str, list[DuplicateMatch]]  # file name -> matches

    def to_dicts(self) -> tuple[list[dict], dict[str, list[dict]]]:
        return ([asdict(c) for c in self.checks],
                {k: [asdict(m) for m in v] for k, v in self.duplicates.items()})


def _tol() -> Decimal:
    return Decimal(settings.amount_tolerance)


def _amt(d: InvoiceData, name: str) -> Decimal | None:
    return parse_amount(d.value(name)) if d.value(name) else None


def arithmetic_checks(doc: str, d: InvoiceData, tol: Decimal | None = None) -> list[Check]:
    tol = _tol() if tol is None else tol
    out: list[Check] = []
    ht, vat, ttc = _amt(d, "ht"), _amt(d, "vat_amount"), _amt(d, "ttc")
    if d.document_type == "credit_note":   # credit notes: compare magnitudes
        ht, vat, ttc = (abs(x) if x is not None else None for x in (ht, vat, ttc))
    else:
        if any(x is not None and x < 0 for x in (ht, vat, ttc)):
            out.append(Check("negative_amount", WARNING, "An amount is negative on a document that is not a credit note.", doc,
                             ["ht", "vat_amount", "ttc"]))
        if ht is not None and ttc is not None and ht > 0 and ttc < ht:
            out.append(Check("ttc_less_than_ht", ERROR, f"TTC ({ttc}) is lower than HT ({ht}).", doc, ["ht", "ttc"]))
    if ht is not None and vat is not None and ttc is not None:
        diff = ht + vat - ttc
        if abs(diff) <= tol:
            out.append(Check("arith_total", OK, f"HT + VAT = TTC ({ht} + {vat} = {ttc}).", doc, ["ht", "vat_amount", "ttc"]))
        else:
            out.append(Check("arith_total", ERROR,
                             f"HT + VAT ≠ TTC: {ht} + {vat} = {ht + vat}, but TTC is {ttc} (difference {abs(diff)}).",
                             doc, ["ht", "vat_amount", "ttc"]))
    rate = parse_amount(d.value("vat_rate")) if d.value("vat_rate") else None
    if rate is not None and ht is not None and vat is not None:
        expected = ht * rate / 100
        if abs(expected - vat) <= max(tol, Decimal("0.01")):
            out.append(Check("vat_rate_match", OK, f"VAT amount matches {rate}% of HT.", doc, ["vat_rate", "vat_amount"]))
        else:
            out.append(Check("vat_rate_match", ERROR,
                             f"VAT amount {vat} does not match {rate}% of HT {ht} (expected about {expected.quantize(Decimal('0.001'))}).",
                             doc, ["vat_rate", "vat_amount", "ht"]))
    if rate is not None:
        allowed = {Decimal(x) for x in accepted_vat_rates().split(",") if x.strip()}
        if rate not in allowed:
            out.append(Check("vat_rate_unusual", WARNING,
                             f"VAT rate {rate}% is not among the accepted rates ({accepted_vat_rates()}).", doc, ["vat_rate"]))
    # line items
    line_totals: list[Decimal] = []
    for i, li in enumerate(d.lines, start=1):
        q, u, t = parse_amount(li.quantity), parse_amount(li.unit_price), parse_amount(li.total)
        if q is not None and u is not None and t is not None and abs(q * u - t) > tol:
            out.append(Check("line_arith", ERROR, f"Line {i}: {q} × {u} = {q * u}, but the line total is {t}.", doc))
        if t is not None:
            line_totals.append(t)
    if line_totals and len(line_totals) == len(d.lines) and ht is not None:
        s = sum(line_totals)
        if abs(s - ht) <= tol:
            out.append(Check("lines_vs_ht", OK, f"Line totals add up to HT ({s}).", doc, ["ht"]))
        else:
            out.append(Check("lines_vs_ht", ERROR, f"Line totals add up to {s}, but HT is {ht}.", doc, ["ht"]))
    return out


def missing_info_checks(doc: str, d: InvoiceData) -> list[Check]:
    labels = {"invoice_number": "invoice number", "invoice_date": "invoice date", "supplier_name": "supplier name"}
    out = []
    for key, label in labels.items():
        if not d.value(key):
            out.append(Check(f"missing_{key}", WARNING, f"Missing {label}.", doc, [key]))
    for key, label in (("ht", "HT total"), ("ttc", "TTC total")):
        if not d.value(key):
            out.append(Check(f"missing_{key}", WARNING, f"Missing {label}: totals cannot be fully verified.", doc, [key]))
    if not d.value("vat_amount") and not d.value("vat_rate"):
        out.append(Check("missing_vat", WARNING, "No VAT information found (amount and rate).", doc, ["vat_amount", "vat_rate"]))
    elif not d.value("vat_amount"):
        out.append(Check("missing_vat_amount", WARNING, "VAT amount missing.", doc, ["vat_amount"]))
    if not d.value("supplier_id"):
        out.append(Check("missing_supplier_id", INFO, "No supplier tax/registration identifier found.", doc, ["supplier_id"]))
    return out


def date_checks(doc: str, d: InvoiceData, today: date | None = None) -> list[Check]:
    today = today or date.today()
    out = []
    inv, due = parse_date(d.value("invoice_date")), parse_date(d.value("due_date"))
    if inv and inv > today:
        out.append(Check("date_future", WARNING, f"Invoice date {inv} is in the future.", doc, ["invoice_date"]))
    if inv and due and due < inv:
        out.append(Check("date_due_before_invoice", ERROR, f"Due date {due} is before the invoice date {inv}.", doc,
                         ["invoice_date", "due_date"]))
    if inv and (today - inv).days > 366:
        out.append(Check("date_old", INFO, f"Invoice date {inv} is more than 12 months old.", doc, ["invoice_date"]))
    for key in ("invoice_date", "due_date"):
        f = d.fields.get(key)
        if f and f.value and not f.valid:
            out.append(Check(f"date_unparsable_{key}", WARNING, f"{key.replace('_', ' ').capitalize()} '{f.raw}' is not a recognisable date.", doc, [key]))
    return out


def reliability_checks(doc: str, read_status: str, d: InvoiceData | None, extraction_error: str) -> list[Check]:
    """Anything that makes the extracted values untrustworthy => needs human review."""
    out = []
    if read_status == "failed":
        out.append(Check("read_failed", ERROR, "The document could not be read.", doc))
    elif read_status == "needs_review":
        out.append(Check("read_unreliable", WARNING, "Text extraction was unreliable: a human must check this document.", doc))
    if d is None:
        out.append(Check("extraction_unavailable", WARNING,
                         extraction_error or "No data could be extracted from this document.", doc))
        return out
    ungrounded = [k for k, f in d.fields.items() if f.value and not f.grounded]
    if ungrounded:
        out.append(Check("ungrounded_fields", WARNING,
                         "These values could not be matched to the document text: " + ", ".join(ungrounded) + ".", doc, ungrounded))
    invalid = [k for k, f in d.fields.items() if f.value and not f.valid and k not in ("invoice_date", "due_date")]
    if invalid:
        out.append(Check("invalid_values", WARNING, "These values are not valid numbers: " + ", ".join(invalid) + ".", doc, invalid))
    if d.injection_suspected:
        out.append(Check("prompt_injection", WARNING, "The document contains text that looks like instructions to an AI; it was ignored.", doc))
    if d.method == "rule_based_fallback":
        out.append(Check("rule_based_fallback", WARNING, "The AI was unavailable: values were read by fixed rules only. Check every field.", doc))
    if d.rule_mismatches:
        out.append(Check("ai_rule_mismatch", WARNING, "The AI and the independent rule reader disagree on: " + ", ".join(d.rule_mismatches) + ". Check the document.", doc, list(d.rule_mismatches)))
    if d.corrected:
        out.append(Check("accountant_correction", INFO, "Values corrected by the accountant (and re-verified): " + ", ".join(d.corrected) + ".", doc, list(d.corrected)))
    if d.rule_filled:
        out.append(Check("rule_filled", INFO, "Filled by the rule reader (the AI had left them empty): " + ", ".join(d.rule_filled) + ".", doc, list(d.rule_filled)))
    if d.document_type in ("other", "bank_statement"):
        out.append(Check("not_an_invoice_type", WARNING, f"This looks like a {d.document_type.replace('_', ' ')}, not an invoice: invoice checks do not apply.", doc))
    if not any(f.value for f in d.fields.values()) and d.method != "rule_based_fallback":
        out.append(Check("not_an_invoice", WARNING, "No invoice data was found: this may not be an invoice.", doc))
    return out


RELIABILITY_CODES = {"read_unreliable", "read_failed", "extraction_unavailable", "ungrounded_fields",
                     "invalid_values", "prompt_injection", "not_an_invoice", "rule_based_fallback", "ai_rule_mismatch",
                     "not_an_invoice_type", "statement_ungrounded"}


def same_entity(a: str | None, b: str | None) -> bool:
    x, y = norm_supplier(a), norm_supplier(b)
    return bool(x and y and (x == y or (min(len(x), len(y)) >= 5 and (x in y or y in x))))


def party_checks(doc: str, d: InvoiceData, client_name: str | None) -> list[Check]:
    """Is this document really about OUR client? (purchase: client = buyer; sale: client = issuer)"""
    out = []
    if not client_name or d.document_type not in ("invoice", "credit_note", "receipt"):
        return out
    cust, sup = d.value("customer_name"), d.value("supplier_name")
    if d.direction == "sale" and sup and not same_entity(sup, client_name):
        out.append(Check("party_mismatch", WARNING, f"Marked as a sale, but the issuer '{sup}' is not the client '{client_name}'.", doc, ["supplier_name"]))
    elif d.direction in ("purchase", "unknown") and cust and not same_entity(cust, client_name):
        out.append(Check("party_mismatch", WARNING, f"The invoice is addressed to '{cust}', not to the client '{client_name}': check it belongs to this file.", doc, ["customer_name"]))
    return out


def cross_document_checks(docs: list[DocInput]) -> list[Check]:
    out = []
    items = [(x.name, x.data) for x in docs if x.data is not None]
    suppliers = {n: norm_supplier(d.value("supplier_name")) for n, d in items if d.value("supplier_name")}
    cur = {d.value("currency") for _, d in items if d.value("currency")}
    if len(cur) > 1:
        out.append(Check("currency_conflict", WARNING, "Different currencies across documents: " + ", ".join(sorted(cur)) + "."))
    if len(set(suppliers.values())) > 1:
        out.append(Check("supplier_conflict", WARNING,
                         "Different supplier names across documents: " + "; ".join(
                             f"{n}: {d.value('supplier_name')}" for n, d in items if d.value("supplier_name")) + "."))
    by_number: dict[str, list[tuple[str, Decimal | None]]] = {}
    for n, d in items:
        key = (d.value("invoice_number") or "").lower().replace(" ", "")
        if key:
            by_number.setdefault(key, []).append((n, _amt(d, "ttc")))
    for key, lst in by_number.items():
        totals = {t for _, t in lst if t is not None}
        if len(lst) > 1 and len(totals) > 1:
            out.append(Check("total_conflict", ERROR,
                             f"Invoice {key} appears in several documents with different totals: "
                             + ", ".join(f"{n}={t}" for n, t in lst) + "."))
    return out


def verify_documents(docs: list[DocInput], others: list[DocFacts], today: date | None = None, invoice_pool: list | None = None) -> Report:
    checks: list[Check] = []
    dups: dict[str, list[DuplicateMatch]] = {}
    for x in docs:
        if x.statement is not None:       # bank statement: its own rules, no invoice arithmetic
            from backend.bank_statement import match_transactions, statement_checks
            if x.read_status == "failed":
                checks.append(Check("read_failed", ERROR, "The document could not be read.", x.name))
            elif x.read_status == "needs_review":
                checks.append(Check("read_unreliable", WARNING, "Text extraction was unreliable: a human must check this document.", x.name))
            checks += statement_checks(x.name, x.statement, _tol())
            checks += match_transactions(x.name, x.statement, invoice_pool or [])
            matches = find_duplicates(x.facts, [y.facts for y in docs if y is not x] + others)
            for m in matches:
                dups.setdefault(x.name, []).append(m)
                checks.append(Check(f"duplicate_{m.level}", ERROR if m.level == "exact_file" else WARNING,
                                    f"{'Identical file' if m.level == 'exact_file' else 'Possible duplicate'} of '{m.other_file_name}' ({m.other_request_ref}).", x.name))
            continue
        checks += reliability_checks(x.name, x.read_status, x.data, x.extraction_error)
        if x.data is not None:
            checks += arithmetic_checks(x.name, x.data)
            checks += missing_info_checks(x.name, x.data)
            checks += date_checks(x.name, x.data, today)
            checks += party_checks(x.name, x.data, x.client_name)
        peers = [y.facts for y in docs if y is not x]
        for o, kind in identity_conflicts(x.facts, peers + others):
            checks.append(Check("supplier_identity_conflict", WARNING,
                                f"Supplier identity differs from '{o.file_name}' ({o.request_ref}): {kind.replace('_', ' ')}.", x.name))
        matches = find_duplicates(x.facts, peers + others)
        if matches:
            dups[x.name] = matches
            for m in matches:
                sev = ERROR if m.level == "exact_file" else WARNING
                label = {"exact_file": "Identical file", "likely": "Likely duplicate", "possible": "Possible duplicate"}[m.level]
                checks.append(Check(f"duplicate_{m.level}", sev,
                                    f"{label} of '{m.other_file_name}' ({m.other_request_ref}) — signals: {', '.join(m.signals)}.",
                                    x.name))
    checks += cross_document_checks(docs)
    if not docs:
        checks.append(Check("no_documents", WARNING, "No documents to verify."))
    return Report(overall_status(checks), checks, dups)


def overall_status(checks: list[Check]) -> str:
    if any(c.code in RELIABILITY_CODES and c.severity in (WARNING, ERROR) for c in checks):
        return "needs_human_review"
    if any(c.severity == ERROR for c in checks):
        return "error"
    if any(c.severity == WARNING for c in checks):
        return "warning"
    return "verified"
