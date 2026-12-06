"""Data minimisation before text leaves the machine (to Claude): identifiers the AI does NOT need are replaced by stable
placeholders ([IBAN_1], [EMAIL_1], [PHONE_1], [CARD_1]). Amounts, dates, names, invoice numbers and tax ids are kept because the
extraction needs them. The stored original is never changed; only the copy sent to the AI is masked.
"""
import re
from dataclasses import dataclass, field

_PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.UNICODE)),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{3,5}){3,8}\b")),
    ("CARD", re.compile(r"(?<!\d)(?:\d{4}[ -]){3}\d{4}(?!\d)")),
    ("RIB", re.compile(r"(?<!\d)\d{2}[ ]?\d{3}[ ]?\d{13}[ ]?\d{2}(?!\d)")),      # Tunisian RIB: 20 digits
    ("PHONE", re.compile(r"(?<!\d)(?:\+|00)\d{1,3}[ .-]?\d{1,4}(?:[ .-]?\d{2,4}){2,4}(?!\d)|(?<![\d.,])\d{2}[ .]\d{3}[ .]\d{3}(?!\d|[.,]\d)")),
]


@dataclass
class Masked:
    text: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def mask_text(text: str) -> Masked:
    counts: dict[str, int] = {}
    seen: dict[tuple[str, str], str] = {}
    for kind, rx in _PATTERNS:
        def sub(m, kind=kind):
            key = (kind, m.group(0))
            if key not in seen:
                counts[kind] = counts.get(kind, 0) + 1
                seen[key] = f"[{kind}_{counts[kind]}]"
            return seen[key]
        text = rx.sub(sub, text)
    return Masked(text, counts)


def summary(counts: dict[str, int]) -> str:
    return ", ".join(f"{k.lower()}={v}" for k, v in sorted(counts.items())) or "nothing to mask"
