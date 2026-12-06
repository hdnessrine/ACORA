"""SQLAlchemy models. Hour 2 subset; verification/approval tables are added in Hour 8."""
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, TypeDecorator, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

STATUSES = ["received", "processing", "pending_review", "approved", "rejected", "requires_correction"]
STATUS_LABELS = {
    "received": "Received",
    "processing": "Processing",
    "pending_review": "Pending review",
    "approved": "Approved",
    "rejected": "Rejected",
    "requires_correction": "Requires correction",
}


class Base(DeclarativeBase):
    pass


class EncryptedText(TypeDecorator):
    """Text stored encrypted (Fernet) and decrypted on read; legacy plaintext rows still load. See utils/crypto.py."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        from utils.crypto import encrypt_text
        return encrypt_text(value)

    def process_result_value(self, value, dialect):
        from utils.crypto import decrypt_text
        return decrypt_text(value)


class Firm(Base):
    __tablename__ = "firms"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)


class Client(Base):
    __tablename__ = "clients"
    id: Mapped[int] = mapped_column(primary_key=True)
    firm_id: Mapped[int] = mapped_column(ForeignKey("firms.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    reference: Mapped[str] = mapped_column(String(30))
    contact_email: Mapped[str] = mapped_column(String(200), default="")   # used to match incoming emails
    __table_args__ = (UniqueConstraint("firm_id", "reference"),)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    firm_id: Mapped[int] = mapped_column(ForeignKey("firms.id"), index=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))  # "accountant" | "client"
    username: Mapped[str | None] = mapped_column(String(60), index=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), default="")   # scrypt, never the password
    email: Mapped[str] = mapped_column(String(200), default="")
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    firm: Mapped[Firm] = relationship()


class PasswordReset(Base):
    """One-time code for a forgotten password. Only a salted hash of the code is stored; it expires and is single-use."""
    __tablename__ = "password_resets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    salt: Mapped[str] = mapped_column(String(32))
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class RememberToken(Base):
    """'Keep me signed in': the browser holds a random token, only its hash lives here."""
    __tablename__ = "remember_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Request(Base):
    __tablename__ = "requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_ref: Mapped[str] = mapped_column(String(20), unique=True)  # e.g. REQ-2026-0001
    firm_id: Mapped[int] = mapped_column(ForeignKey("firms.id"), index=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    channel: Mapped[str] = mapped_column(String(20), default="inbox")  # inbox | upload
    sender: Mapped[str] = mapped_column(String(200), default="")
    message_id: Mapped[str | None] = mapped_column(String(255), index=True, nullable=True)   # email Message-ID (dedupe)
    subject: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(EncryptedText, default="")
    request_type: Mapped[str] = mapped_column(String(40), default="Unclassified")  # set by AI in Hour 3
    status: Mapped[str] = mapped_column(String(30), default="received", index=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    client: Mapped[Client] = relationship()
    firm: Mapped[Firm] = relationship()

    @property
    def firm_name(self) -> str:
        return self.firm.name

    documents: Mapped[list["Document"]] = relationship(back_populates="request", cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), index=True)
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(80), unique=True)  # safe server-side name
    mime_type: Mapped[str] = mapped_column(String(60))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)  # used by duplicate detection (Hour 6)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    request: Mapped[Request] = relationship(back_populates="documents")


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    firm_id: Mapped[int] = mapped_column(ForeignKey("firms.id"), index=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("requests.id"), nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text, default="")  # never contains secrets / document text
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class RequestAnalysis(Base):
    """One AI run on a request. Rows are never overwritten: history = traceability."""
    __tablename__ = "request_analyses"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), index=True)
    outcome: Mapped[str] = mapped_column(String(20))  # ok | invalid_response | error
    language: Mapped[str] = mapped_column(String(10), default="")
    request_type: Mapped[str] = mapped_column(String(40), default="")
    objective: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    required_documents: Mapped[str] = mapped_column(Text, default="[]")  # JSON list
    missing_documents: Mapped[str] = mapped_column(Text, default="[]")  # JSON list
    attachments_count: Mapped[int] = mapped_column(Integer, default=0)
    confidence: Mapped[float] = mapped_column(default=0.0)
    needs_human_review: Mapped[bool] = mapped_column(default=True)
    review_reason: Mapped[str] = mapped_column(Text, default="")
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class DocumentRead(Base):
    """Result of reading one document (latest row wins; older rows kept as history)."""
    __tablename__ = "document_reads"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))  # ok | needs_review | failed
    method: Mapped[str] = mapped_column(String(30), default="")  # pdf_text | tesseract | claude_vision | mixed
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    quality: Mapped[float] = mapped_column(default=0.0)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    pages: Mapped[list["DocumentPage"]] = relationship(cascade="all, delete-orphan", order_by="DocumentPage.page_number")


class DocumentPage(Base):
    __tablename__ = "document_pages"
    id: Mapped[int] = mapped_column(primary_key=True)
    read_id: Mapped[int] = mapped_column(ForeignKey("document_reads.id"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)  # 1-based: the source page reference
    text: Mapped[str] = mapped_column(EncryptedText, default="")
    method: Mapped[str] = mapped_column(String(30))
    quality: Mapped[float] = mapped_column(default=0.0)


class ExtractionRecord(Base):
    """Structured financial data extracted from one document (history kept, latest wins)."""
    __tablename__ = "extraction_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    outcome: Mapped[str] = mapped_column(String(20))  # ok | invalid_response | error | skipped
    data_json: Mapped[str] = mapped_column(EncryptedText, default="{}")
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class VerificationResult(Base):
    """Verification outcome for a whole request (all its documents)."""
    __tablename__ = "verification_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), index=True)
    status: Mapped[str] = mapped_column(String(30))  # verified | warning | error | needs_human_review
    checks_json: Mapped[str] = mapped_column(Text, default="[]")
    duplicates_json: Mapped[str] = mapped_column(Text, default="[]")
    processing_seconds: Mapped[float] = mapped_column(default=0.0)   # agent time for the last pipeline run
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ReplyDraft(Base):
    """Draft reply to the client. Drafts are NEVER sent here: sending needs accountant approval (Hour 8)."""
    __tablename__ = "reply_drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # missing_documents | correction_needed | acknowledgement
    language: Mapped[str] = mapped_column(String(10), default="fr")
    subject: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(EncryptedText, default="")
    source: Mapped[str] = mapped_column(String(20), default="template")  # ai | template | edited
    facts_hash: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | superseded
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class ApprovalRecord(Base):
    """Immutable record of a human decision. Rows are only ever added, never updated or deleted."""
    __tablename__ = "approval_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # request_decision | reply_send | reopen
    decision: Mapped[str] = mapped_column(String(30))  # approve | reject | request_correction | send | reopen
    comment: Mapped[str] = mapped_column(Text, default="")
    decided_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decided_by_name: Mapped[str] = mapped_column(String(120))
    verification_id: Mapped[int | None] = mapped_column(ForeignKey("verification_results.id"), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(30), default="")
    override: Mapped[bool] = mapped_column(default=False)  # approved despite a non-clean verification
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("reply_drafts.id"), nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    __table_args__ = (
        CheckConstraint("kind IN ('request_decision','reply_send','reopen')", name="ck_approval_kind"),
        CheckConstraint("decision IN ('approve','reject','request_correction','send','reopen')", name="ck_approval_decision"),
    )


class RequestComment(Base):
    __tablename__ = "request_comments"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    author_name: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(EncryptedText)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OutboxMessage(Base):
    """A message released by an accountant. status 'sent_simulated' = recorded only, no real email."""
    __tablename__ = "outbox_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id"), index=True)
    draft_id: Mapped[int] = mapped_column(ForeignKey("reply_drafts.id"), unique=True)  # one send per draft
    to_address: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(EncryptedText)
    status: Mapped[str] = mapped_column(String(20))  # sent_simulated | sent
    external_id: Mapped[str] = mapped_column(String(80), default="")
    approved_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SchemaInfo(Base):
    """Schema versioning: which migration level this database is at."""
    __tablename__ = "schema_info"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(40))


class FieldCorrection(Base):
    """A value corrected by an accountant: the record of 'modifications made' (who, when, why, before, after)."""
    __tablename__ = "field_corrections"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    field: Mapped[str] = mapped_column(String(40))
    old_value: Mapped[str] = mapped_column(EncryptedText, default="")
    new_value: Mapped[str] = mapped_column(EncryptedText, default="")
    reason: Mapped[str] = mapped_column(EncryptedText, default="")
    by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    by_name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
