import enum
import uuid
from datetime import datetime

from sqlalchemy import Column, String, DateTime, Enum, Boolean, ForeignKey, Integer, Text, JSON
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.orm import relationship
from sqlalchemy.types import TypeDecorator

from app.core.database import Base
#from app.policy.engine import DocumentMetadata
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.policy.engine import DocumentMetadata


class UUIDList(TypeDecorator):
    """Cross-dialect UUID array type.

    PostgreSQL stores UUID lists as native ARRAY values, while SQLite (used in
    tests) stores JSON lists. This keeps the application model consistent across
    both backends without requiring separate test-only schemas.
    """

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return ARRAY(UUID(as_uuid=True))
        return JSON()

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return [str(item) for item in value]

    def process_result_value(self, value, dialect):
        if value is None:
            return []
        if isinstance(value, list):
            return [uuid.UUID(item) if isinstance(item, str) else item for item in value]
        return value


class Role(str, enum.Enum):
    ADMIN = "admin"
    HR_MANAGER = "hr_manager"
    FINANCE_ANALYST = "finance_analyst"
    ENGINEER = "engineer"
    INTERN = "intern"


class Department(str, enum.Enum):
    HR = "hr"
    FINANCE = "finance"
    ENGINEERING = "engineering"
    LEGAL = "legal"
    ADMIN = "admin"

class Sensitivity(str, enum.Enum):
    """
    Document/chunk sensitivity levels, ordered low -> high. This ordering
    is enforced separately in app/policy/engine.py (as an explicit
    ordinal map) — don't rely on enum declaration order for comparisons.
    """
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"


class User(Base):
    __tablename__ = "users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    hashed_password = Column(String, nullable=False)

    # Role + department are what the Phase 3 policy engine checks against
    # document metadata. Don't add per-document permission flags here —
    # that logic belongs in policies.yaml, not the user table.
    role = Column(Enum(Role), nullable=False)
    department = Column(Enum(Department), nullable=False)

    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

class Document(Base):
    """
    A single ingested source document (e.g. one policy PDF, one .docx
    handbook). department + sensitivity are the fields PolicyEngine
    actually evaluates against -- see to_policy_metadata() below.
    """
    __tablename__ = "documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = Column(String, nullable=False)
    source_filename = Column(String, nullable=False)

    department = Column(Enum(Department), nullable=False)
    sensitivity = Column(Enum(Sensitivity), nullable=False)

    # Explicit per-document access grants (spec section 21/27 -- e.g.
    # sharing one restricted doc with one contractor). Additive only;
    # see PolicyEngine.evaluate_document_access() for how this is used.
    allowed_user_ids = Column(UUIDList, nullable=False, default=list)

    # SHA-256 of the raw ingested file content -- tamper-evident
    # provenance groundwork for Phase 9. Computed at ingestion time
    # (Phase 4.2), not here.
    content_hash = Column(String, nullable=True)

    uploaded_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    chunks = relationship("Chunk", back_populates="document", cascade="all, delete-orphan")

    def to_policy_metadata(self) -> "DocumentMetadata":
        """
        The ONLY place that should translate a Document row into the
        policy engine's input shape. Any code that needs to check
        access for this document should call this, not construct
        DocumentMetadata manually.
        """
        from app.policy.engine import DocumentMetadata  # local import avoids a circular import (policy -> models -> policy)

        return DocumentMetadata(
            document_id=str(self.id),
            department=self.department,
            sensitivity=self.sensitivity,
            allowed_users=frozenset(self.allowed_user_ids or []),
        )


class Chunk(Base):
    """
    One retrievable unit of a Document's text. char_start/char_end
    support provenance (Phase 9) by pointing back to the exact source
    span. qdrant_point_id links this row to its vector in Qdrant
    (Phase 5) -- the chunk's TEXT lives here in Postgres; its EMBEDDING
    lives in Qdrant. Neither store is the source of truth for the
    other's data.
    """
    __tablename__ = "chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False)

    chunk_index = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)
    char_start = Column(Integer, nullable=False)
    char_end = Column(Integer, nullable=False)

    qdrant_point_id = Column(UUID(as_uuid=True), nullable=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    document = relationship("Document", back_populates="chunks")

class ProvenanceRecord(Base):
    """
    Tamper-evident record of one chat answer: what was asked, which
    exact chunk/document versions were used, and a hash chaining this
    record to the previous one. This is EVIDENCE of what happened, not
    proof the answer is factually correct -- see spec section 18: a
    hash proves the recorded chain hasn't been silently altered after
    the fact, it does not verify truth.
    """
    __tablename__ = "provenance_records"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(UUID(as_uuid=True), nullable=False, unique=True, index=True)

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    query_text = Column(Text, nullable=False)
    query_hash = Column(String, nullable=False)  # SHA-256 of query_text

    answer_text = Column(Text, nullable=False)
    answer_hash = Column(String, nullable=False)  # SHA-256 of answer_text

    answer_status = Column(String, nullable=False)  # AnswerStatus value, stored as string
    model_used = Column(String, nullable=True)

    # JSON list of {chunk_id, document_id, document_content_hash, chunk_text_hash}
    # -- the exact evidence used for this answer, each independently hashed.
    source_evidence = Column(Text, nullable=False)  # JSON-serialized, see provenance_service.py

    # Deterministic, template-based explanation (app/explanation/), computed
    # once at request time and persisted here so GET /chat/{request_id}/explain
    # can serve it on demand without recomputation. See explanation_service.py --
    # this is NOT an LLM-generated explanation, it's a JSON-serialized
    # Explanation dataclass built directly from PolicyDecision/DeniedCandidate data.
    explanation_json = Column(Text, nullable=False, default="{}")

    # Hash chain: this record's hash incorporates the previous record's
    # hash, so altering any historical record breaks every hash after
    # it -- tamper-evidence across the sequence, not just per-record.
    previous_record_hash = Column(String, nullable=True)  # null only for the very first record ever
    record_hash = Column(String, nullable=False, unique=True, index=True)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

class AuditEventType(str, enum.Enum):
    LOGIN_SUCCESS = "login_success"
    LOGIN_FAILURE = "login_failure"
    DOCUMENT_UPLOADED = "document_uploaded"
    DOCUMENT_UPLOAD_DENIED = "document_upload_denied"
    RETRIEVAL_DENIED = "retrieval_denied"
    INJECTION_FLAGGED = "injection_flagged"
    CHAT_ANSWERED = "chat_answered"
    CHAT_REFUSED = "chat_refused"
    PROVENANCE_CHAIN_VERIFIED = "provenance_chain_verified"
    PROVENANCE_CHAIN_TAMPER_DETECTED = "provenance_chain_tamper_detected"


class AuditLogEntry(Base):
    """
    Append-only security event log. Nothing in this codebase should
    ever UPDATE or DELETE a row here -- see audit_service.py, which
    only ever inserts. user_id is nullable because some events (e.g.
    a failed login with an email that doesn't match any user) have no
    valid authenticated identity to attach to.
    """
    __tablename__ = "audit_log_entries"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_type = Column(Enum(AuditEventType), nullable=False, index=True)

    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True, index=True)
    # Denormalized email snapshot -- so a log entry remains meaningful
    # even if the user is later deleted/deactivated, without a join.
    user_email_snapshot = Column(String, nullable=True)

    # Event-specific structured data (JSON-serialized text), e.g. for
    # RETRIEVAL_DENIED: {"query": "...", "document_id": "...", "reason": "..."}
    details = Column(Text, nullable=False, default="{}")

    request_id = Column(UUID(as_uuid=True), nullable=True, index=True)  # links to ProvenanceRecord.request_id when applicable

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)