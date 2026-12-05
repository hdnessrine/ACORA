"""Drafts the reply to the client from VERIFIED FACTS ONLY (missing documents, document problems).

The AI writes the wording; ACORA decides the content. Guards: no numbers beyond the supplied
facts, no promise that anything is approved/paid/filed; otherwise a deterministic template is used.
Internal findings (duplicates, prompt-injection) are never put in client replies.
"""
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Callable

from pydantic import BaseModel, Field, ValidationError

from backend.ai_engine import ask_claude

CLIENT_FACING = {  # verification check code -> issue key (anything else stays internal)
    "arith_total": "totals", "vat_rate_match": "vat", "line_arith": "totals", "lines_vs_ht": "totals",
    "missing_invoice_number": "no_number", "missing_invoice_date": "no_date", "missing_supplier_name": "no_supplier",
    "missing_ttc": "no_totals", "missing_ht": "no_totals", "missing_vat": "no_vat", "read_unreliable": "unreadable",
    "read_failed": "unreadable", "date_due_before_invoice": "dates",
}


@dataclass
class ReplyFacts:
    language: str                       # fr | ar | en
    firm_name: str
    missing_documents: list[str] = field(default_factory=list)
    issues: list[tuple[str, str]] = field(default_factory=list)   # (file name, issue key)
    detail_numbers: list[str] = field(default_factory=list)       # numbers allowed in the text

    @property
    def kind(self) -> str:
        if self.missing_documents:
            return "missing_documents"
        return "correction_needed" if self.issues else "acknowledgement"

    def digest(self) -> str:
        raw = json.dumps([self.language, self.missing_documents, sorted(self.issues)], ensure_ascii=False)
        return hashlib.sha256(raw.encode()).hexdigest()


class Draft(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=20, max_length=2500)


ISSUE_TEXT = {
    "en": {"totals": "the totals do not add up", "vat": "the VAT amount does not match the VAT rate",
           "no_number": "the invoice number is missing", "no_date": "the invoice date is missing",
           "no_supplier": "the supplier name is missing", "no_totals": "the totals are missing",
           "no_vat": "the VAT information is missing", "unreadable": "the file is hard to read",
           "dates": "the dates are inconsistent"},
    "fr": {"totals": "les totaux ne concordent pas", "vat": "le montant de TVA ne correspond pas au taux",
           "no_number": "le numéro de facture est absent", "no_date": "la date de facture est absente",
           "no_supplier": "le nom du fournisseur est absent", "no_totals": "les totaux sont absents",
           "no_vat": "les informations de TVA sont absentes", "unreadable": "le fichier est difficile à lire",
           "dates": "les dates sont incohérentes"},
    "ar": {"totals": "المجاميع غير متطابقة", "vat": "مبلغ الأداء لا يتوافق مع النسبة",
           "no_number": "رقم الفاتورة غير موجود", "no_date": "تاريخ الفاتورة غير موجود",
           "no_supplier": "اسم المورد غير موجود", "no_totals": "المجاميع غير موجودة",
           "no_vat": "معلومات الأداء على القيمة المضافة غير موجودة", "unreadable": "الملف صعب القراءة",
           "dates": "التواريخ غير متناسقة"},
}


def template_draft(f: ReplyFacts) -> Draft:
    lang = f.language if f.language in ISSUE_TEXT else "fr"
    issues = [f"- {name}: {ISSUE_TEXT[lang][key]}" for name, key in f.issues]
    docs = [f"- {d}" for d in f.missing_documents]
    if lang == "en":
        subj = {"missing_documents": "Documents needed to process your request", "correction_needed":
                "Please check your document", "acknowledgement": "We have received your documents"}[f.kind]
        parts = ["Hello,", ""]
        if docs:
            parts += ["To process your request we still need:", *docs, ""]
        if issues:
            parts += ["While reviewing your documents we noticed:", *issues, "Could you please send a corrected or clearer copy?", ""]
        if not docs and not issues:
            parts += ["We have received your documents and our accountant is reviewing them.", ""]
        parts += ["Kind regards,", f.firm_name]
    elif lang == "ar":
        subj = {"missing_documents": "مستندات مطلوبة لمعالجة طلبكم", "correction_needed": "الرجاء مراجعة المستند",
                "acknowledgement": "تم استلام مستنداتكم"}[f.kind]
        parts = ["مرحبا،", ""]
        if docs:
            parts += ["لمعالجة طلبكم نحتاج إلى:", *docs, ""]
        if issues:
            parts += ["لاحظنا عند مراجعة مستنداتكم:", *issues, "نرجو إرسال نسخة مصححة أو أوضح.", ""]
        if not docs and not issues:
            parts += ["تم استلام مستنداتكم ويقوم المحاسب بمراجعتها.", ""]
        parts += ["مع أطيب التحيات،", f.firm_name]
    else:
        subj = {"missing_documents": "Documents nécessaires au traitement de votre demande",
                "correction_needed": "Merci de vérifier votre document",
                "acknowledgement": "Nous avons bien reçu vos documents"}[f.kind]
        parts = ["Bonjour,", ""]
        if docs:
            parts += ["Pour traiter votre demande, il nous manque encore :", *docs, ""]
        if issues:
            parts += ["En examinant vos documents, nous avons relevé :", *issues,
                      "Pourriez-vous nous envoyer une copie corrigée ou plus lisible ?", ""]
        if not docs and not issues:
            parts += ["Nous avons bien reçu vos documents ; notre comptable les examine.", ""]
        parts += ["Cordialement,", f.firm_name]
    return Draft(subject=subj, body="\n".join(parts))


SYSTEM_PROMPT = """You write short, polite emails from an accounting firm to its client.
Rules:
- Use ONLY the facts given in <facts>. Do not add amounts, dates, names or documents of your own.
- Write in the requested language (fr, ar or en). Be concise and professional.
- Ask for each missing document and describe each listed problem simply; ask for a corrected or clearer copy.
- Write each document name EXACTLY as given in the facts (do not translate or alter it); you may add a translation in parentheses after it. Write each file name exactly as given.
- NEVER state or imply that anything is approved, validated, paid, filed or final: the accountant has not reviewed it yet.
- Sign with the firm name. Do not invent a person's name.
Reply with ONE JSON object only: {"subject": "...", "body": "..."}"""

_NUM = re.compile(r"\d[\d.,]*")
_FORBIDDEN = re.compile(r"\b(approved|validated|paid|filed|approuv|valid[ée]e?s?|pay[ée]e?s?|d[ée]pos[ée]e?s?)\b|"
                        r"تمت الموافقة|تم الدفع|تم اعتماد", re.IGNORECASE)


def _numbers(text: str) -> set[str]:
    return {n.rstrip(".,") for n in _NUM.findall(text)}


def _guard(draft: Draft, f: ReplyFacts, facts_text: str) -> str | None:
    """Returns a rejection reason, or None if the AI draft is acceptable."""
    if _FORBIDDEN.search(draft.subject + " " + draft.body):
        return "implies approval/payment"
    allowed = _numbers(facts_text)
    extra = _numbers(draft.body + " " + draft.subject) - allowed
    if extra:
        return f"contains numbers not in the facts: {sorted(extra)[:3]}"
    for d in f.missing_documents:
        if d.lower()[:12] not in draft.body.lower():
            return "does not mention a required document"
    return None


def draft_reply(f: ReplyFacts, llm: Callable[[str, str], str] | None = None) -> tuple[Draft, str]:
    """Returns (draft, source) where source is 'ai' or 'template' (also on any AI failure/guard rejection)."""
    llm = llm or (lambda p, s: ask_claude(p, s, task="draft"))
    facts_text = json.dumps({"language": f.language, "firm_name": f.firm_name, "missing_documents": f.missing_documents,
                             "problems": [{"file": n, "problem": ISSUE_TEXT["en"][k]} for n, k in f.issues]},
                            ensure_ascii=False)
    try:
        raw = llm(f"<facts>\n{facts_text}\n</facts>\nWrite the email now.", SYSTEM_PROMPT)
        a, b = raw.find("{"), raw.rfind("}")
        draft = Draft.model_validate(json.loads(raw[a:b + 1]))
        if _guard(draft, f, facts_text) is None:
            return draft, "ai"
    except (ValueError, ValidationError, Exception):  # noqa: BLE001  any failure -> safe template
        pass
    return template_draft(f), "template"
