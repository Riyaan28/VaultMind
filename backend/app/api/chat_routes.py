"""
Chat endpoint -- the user-facing entry point to grounded generation.

Deliberately thin: all real logic lives in generation_service.py. This
router's only job is HTTP adaptation (auth, request/response shapes,
status code mapping) -- do not add retrieval, context-building, or LLM
logic here. If chat behavior needs to change, change generate_answer(),
not this file.
"""

from fastapi import APIRouter, Depends, status, HTTPException
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.llm.interface import LLMInterface
from app.llm.llm_router import get_llm
from app.models.db_models import User
from app.policy.engine import PolicyEngine, get_policy_engine
from app.rag.generation_service import AnswerStatus, generate_answer
from app.retrieval.embeddings import Embedder, get_embedder
from app.retrieval.qdrant_store import get_qdrant_client
from app.models.schemas import ChatRequest, ChatResponse, SourceOut
from app.provenance.provenance_service import record_provenance
from app.models.schemas import ProvenanceOut
import dataclasses
import json
import uuid

from app.explanation.explanation_service import explain
from app.models.db_models import ProvenanceRecord, Role
from app.models.schemas import ExplanationOut

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse, status_code=status.HTTP_200_OK)
def chat(
    request: ChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    qdrant: QdrantClient = Depends(get_qdrant_client),
    embedder: Embedder = Depends(get_embedder),
    llm: LLMInterface = Depends(get_llm),
    policy_engine: PolicyEngine = Depends(get_policy_engine),
):
    """
    Open to ANY authenticated user, same posture as /retrieval/search
    (Phase 5.4) -- authorization happens per-document inside
    generate_answer(), not by gating this endpoint to specific roles.

    Always returns 200. AnswerStatus in the response body tells the
    caller what actually happened (answered / refused / LLM down) --
    this is a deliberate choice: a refusal or an unavailable LLM are
    not HTTP-level errors, they're valid, well-formed outcomes of a
    working system. A true error (bad auth, malformed request) still
    correctly produces 401/422 via FastAPI's normal dependency/
    validation machinery before this function body even runs.
    """
    try:
        result = generate_answer(
            query=request.query,
            user=user,
            db=db,
            qdrant=qdrant,
            embedder=embedder,
            llm=llm,
            policy_engine=policy_engine,
        )
    except Exception as exc:  # noqa: BLE001 - surface a clear 503 instead of a raw backend stack trace
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"The retrieval or generation backend is unavailable: {exc}",
        ) from exc

    explanation = explain(result.status, result.sources, result.denied_sources or [])
    explanation_json = json.dumps(dataclasses.asdict(explanation))

    record = record_provenance(
        db=db,
        user=user,
        request_id=result.request_id,
        query_text=request.query,
        answer_text=result.answer,
        answer_status=result.status.value,
        model_used=result.model,
        sources=result.sources,
        explanation_json=explanation_json,
    )

    return ChatResponse(
        status=result.status,
        answer=result.answer,
        sources=[
            SourceOut(
                label=s.label,
                document_id=s.document_id,
                document_title=s.document_title,
                score=s.score,
            )
            for s in result.sources
        ],
        model=result.model,
        provenance=ProvenanceOut(
            request_id=record.request_id,
            record_hash=record.record_hash,
            previous_record_hash=record.previous_record_hash,
            query_hash=record.query_hash,
            answer_hash=record.answer_hash,
            source_count=len(result.sources),
        ),
    )

@router.get("/{request_id}/explain", response_model=ExplanationOut)
def get_explanation(
    request_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Serves the explanation computed and persisted at chat-time (see
    chat() above) -- this endpoint does NO computation of its own, it
    only reads back what was already decided by PolicyEngine/retrieve()
    for that specific request.

    Access: the user who made the original request, or an admin. A
    mismatch returns 404 (not 403) so this endpoint cannot be used to
    probe for the existence of other users' request_ids by observing
    a 403-vs-404 distinction.
    """
    record = db.query(ProvenanceRecord).filter(ProvenanceRecord.request_id == request_id).first()

    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No chat record found for this request_id")

    if record.user_id != user.id and user.role != Role.ADMIN:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No chat record found for this request_id")

    explanation_data = json.loads(record.explanation_json)
    return ExplanationOut(**explanation_data)