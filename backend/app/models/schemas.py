import uuid

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, field_validator, Field

from app.models.db_models import Role, Department, Sensitivity
import datetime
from app.models.db_models import AuditEventType


def _validate_email(value: str) -> str:
    try:
        validate_email(value, check_deliverability=False, test_environment=True)
        return value
    except EmailNotValidError as exc:
        raise ValueError(str(exc)) from exc


class LoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_email_field(cls, value: str) -> str:
        return _validate_email(value)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: Role
    department: Department
    is_active: bool

    @field_validator("email")
    @classmethod
    def validate_email_field(cls, value: str) -> str:
        return _validate_email(value)

    model_config = {"from_attributes": True}


class DepartmentPolicy(BaseModel):
    department: Department
    max_sensitivity: Sensitivity


class PolicyMeResponse(BaseModel):
    """
    Effective policy for the currently authenticated user -- what
    they're allowed to see, in plain terms. Lets you verify Phase 3
    end-to-end by logging in as different seeded users and comparing
    responses, before any real document exists to test against.
    """
    role: Role
    department: Department
    effective_policy: list[DepartmentPolicy]

class DocumentUploadResponse(BaseModel):
    id: uuid.UUID
    title: str
    department: Department
    sensitivity: Sensitivity
    chunk_count: int
    content_hash: str


class DocumentSummary(BaseModel):
    id: uuid.UUID
    title: str
    department: Department
    sensitivity: Sensitivity
    chunk_count: int
    created_at: datetime.datetime

    class Config:
        from_attributes = True

class RetrievedChunkOut(BaseModel):
    """
    A chunk as returned to a user/LLM context -- ONLY ever populated
    from chunks that passed PolicyEngine.evaluate_document_access().
    Never constructed directly from RawSearchResult.
    """
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    text: str
    score: float


from app.rag.generation_service import AnswerStatus


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)


class SourceOut(BaseModel):
    label: str
    document_id: uuid.UUID
    document_title: str
    score: float


class ProvenanceOut(BaseModel):
    request_id: uuid.UUID
    record_hash: str
    previous_record_hash: str | None
    query_hash: str
    answer_hash: str
    source_count: int


class ChatResponse(BaseModel):
    status: AnswerStatus
    answer: str
    sources: list[SourceOut]
    model: str | None = None
    provenance: ProvenanceOut

class ChainVerificationOut(BaseModel):
    valid: bool
    total_records: int
    first_broken_request_id: str | None

class AuditLogEntryOut(BaseModel):
    id: uuid.UUID
    event_type: AuditEventType
    user_email_snapshot: str | None
    details: str  # JSON string as stored -- left as raw JSON text rather than parsed, so the API is a transparent passthrough of exactly what's persisted
    request_id: uuid.UUID | None
    created_at: datetime.datetime

    class Config:
        from_attributes = True

class ExplanationEntryOut(BaseModel):
    summary: str
    detail: str


class ExplanationOut(BaseModel):
    overall_summary: str
    used_sources: list[ExplanationEntryOut]
    denied_sources: list[ExplanationEntryOut]

