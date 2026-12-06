"""Fictitious demo inbox (5 invoices/requests + 1 bank statement): builds REAL RFC 822 emails (headers, UTF-8 subjects, PDF attachments) and imports
them through the same intake as a live mailbox. Fixed Message-IDs mean loading twice never duplicates."""
from email.message import EmailMessage

from sqlalchemy import select

from backend import mail_intake, request_service as svc
from database.models import Client, User
from utils.sample_docs import make_bank_statement_pdf, make_injection_invoice_pdf, make_invoice_pdf


def _eml(sender: str, name: str, subject: str, body: str, files: list[tuple[str, bytes]], msgid: str) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = f"{name} <{sender}>", "cabinet@atlas.example", subject, msgid
    m.set_content(body)
    for fname, data in files:
        m.add_attachment(data, maintype="application", subtype="pdf", filename=fname)
    return m.as_bytes()


def demo_emails(sender: str, name: str, tag: str) -> list[bytes]:
    good = make_invoice_pdf("Tunisie Fournitures SA", "F-2026-0142", "2026-11-18",
                            [("Papier A4 (carton)", 10, 18.5), ("Toner imprimante", 2, 95.0)])
    bad = make_invoice_pdf("Atelier Mécanique Gafsa", "FA-8841", "2026-11-25", [("Révision camion", 1, 420.0)],
                           ttc_override=520.0, supplier_id="7654321/B/M/000")   # wrong TTC on purpose
    specs = [
        (svc.SAMPLE_MESSAGES[0][0], svc.SAMPLE_MESSAGES[0][1], [("facture_tunisie_fournitures.pdf", good)]),
        ("Facture garage", "Bonjour, ci-joint la facture du garage pour la révision du camion.", [("facture_garage.pdf", bad)]),
        (svc.SAMPLE_MESSAGES[1][0], svc.SAMPLE_MESSAGES[1][1], []),
        (svc.SAMPLE_MESSAGES[2][0], svc.SAMPLE_MESSAGES[2][1], []),
        ("Facture urgente", "Veuillez vérifier cette facture urgente.", [("evil.pdf", make_injection_invoice_pdf())]),
        ("Relevé bancaire de novembre", "Bonjour, voici notre relevé bancaire de novembre pour le rapprochement.",
         [("releve_novembre.pdf", make_bank_statement_pdf(name, "Banque Fictive", "TN59 1000 6035 1835 9847 8831", ("2026-11-01", "2026-11-30"), 5000.0,
                                                           [("2026-11-20", "VIR Tunisie Fournitures SA", -446.250), ("2026-11-28", "Versement client Atlas", 1200.000)]))]),
    ]
    return [_eml(sender, name, subj, body, files, f"<demo-{tag}-{i}@acora.demo>") for i, (subj, body, files) in enumerate(specs)]


def load_demo_inbox(s, user: User) -> int:
    """Import the demo emails for the firm's first client. Returns how many NEW requests were created."""
    client = s.scalars(select(Client).where(Client.firm_id == user.firm_id, Client.reference != mail_intake.UNASSIGNED_REF)
                       .order_by(Client.id)).first()
    if client is None:
        return 0
    if not client.contact_email:
        client.contact_email = f"contact@{client.name.split()[0].lower()}.example"
    created = 0
    for raw in demo_emails(client.contact_email, client.name, f"{user.firm_id}"):
        res = mail_intake.intake_email(s, user, raw, source="email")
        created += 0 if res.duplicate else 1
    return created
