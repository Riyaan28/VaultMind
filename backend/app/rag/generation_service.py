"""
Grounded generation service -- the function that actually answers a
question, end to end, implementing spec section 17's contract:

    Answer using only authorized retrieved context.
    If that context is insufficient, refuse. Never guess, hallucinate,
    invent citations, use unauthorized documents, or reveal restricted
    information.

Pipeline:
    query + user
      -> retrieve()                      (5.4  -- permission-aware)
      -> build_context()                 (6.1  -- dedup, budget, labels)
      -> [HARD REFUSAL if no authorized chunks -- LLM never called]
      -> build_messages()                (6.1  -- provider-agnostic prompt)
      -> get_llm().generate()            (7.1)
      -> GenerationResult

This is the ONLY function that should be called from an API route to
answer a user's question (app/api/chat_routes.py, Sub-phase 8.2). It
is the single place all of Phase 3/5/6/7's pieces come together --
don't reimplement or duplicate this wiring elsewhere.
"""

from dataclasses import dataclass
from enum import Enum
import uuid

from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.llm.interface import LLMInterface, LLMUnavailableError
from app.policy.engine import PolicyEngine
from app.rag.context_builder import BuiltContext, SourceRef, build_context
from app.rag.injection_defense import InjectionFlag
from app.rag.prompt_templates import build_messages
from app.retrieval.embeddings import Embedder
from app.retrieval.retrieval_service import retrieve
from app.models.db_models import User
from app.audit.audit_service import log_event, log_injection_flags, log_retrieval_denials
from app.models.db_models import AuditEventType

HARD_REFUSAL_MESSAGE = (
    "I don't have sufficient authorized information to answer that question. "
    "No documents relevant to your query were found that you're authorized to access."
)


class AnswerStatus(str, Enum):
    ANSWERED = "answered"                    # LLM produced a grounded answer from real context
    REFUSED_NO_CONTEXT = "refused_no_context"  # hard refusal -- zero authorized chunks, LLM never called
    REFUSED_BY_MODEL = "refused_by_model"      # context existed, model determined it was insufficient
    LLM_UNAVAILABLE = "llm_unavailable"        # generation attempted but the backend failed


@dataclass(frozen=True)
class GenerationResult:
    status: AnswerStatus
    answer: str
    sources: list[SourceRef]
    injection_flags: list[InjectionFlag]
    model: str | None = None
    denied_sources: list = None  # list[DeniedCandidate], added for Phase 11 explanation support
    request_id: uuid.UUID | None = None


# Exact string the system prompt (Phase 6.1) instructs the model to use
# verbatim when it determines context is insufficient. Used here to
# detect AnswerStatus.REFUSED_BY_MODEL vs ANSWERED -- brittle by nature
# of string-matching a local model's output, but this is an honest
# signal, not a security boundary (see docstring below on why that's fine).
_MODEL_REFUSAL_MARKER = "I don't have sufficient authorized information"


def generate_answer(
    query: str,
    user: User,
    db: Session,
    qdrant: QdrantClient,
    embedder: Embedder,
    llm: LLMInterface,
    policy_engine: PolicyEngine,
) -> GenerationResult:
    """
    THE end-to-end grounded-generation entry point. See module docstring
    for the pipeline. Never raises LLMUnavailableError -- callers get a
    GenerationResult with AnswerStatus.LLM_UNAVAILABLE instead, so the
    API layer (8.2) always has something well-formed to return.
    """
    request_id = uuid.uuid4()
    settings = get_settings()

    retrieval_result = retrieve(
        query=query,
        user=user,
        db=db,
        qdrant=qdrant,
        embedder=embedder,
        policy_engine=policy_engine,
        collection_name=settings.qdrant_collection,
    )
    if retrieval_result.denied:
        log_retrieval_denials(db, user, query, retrieval_result.denied, request_id=request_id)

    built: BuiltContext = build_context(retrieval_result.authorized, settings.max_context_tokens)

    if built.injection_flags:
        log_injection_flags(db, user, built.injection_flags, request_id=request_id)

    # --- HARD REFUSAL: no authorized chunks at all -----------------------
    # The LLM is never called. This is strictly safer than sending an
    # empty-context prompt and hoping the model refuses correctly --
    # see RECOMMENDED CHANGE in the 8.1 checkpoint for the reasoning.
    if built.included_chunk_count == 0:
        log_event(db, AuditEventType.CHAT_REFUSED, user=user, details={"query": query, "reason": "no_authorized_context"}, request_id=request_id)
        return GenerationResult(
            status=AnswerStatus.REFUSED_NO_CONTEXT,
            answer=HARD_REFUSAL_MESSAGE,
            sources=[],
            injection_flags=built.injection_flags,
            model=None,
            denied_sources=retrieval_result.denied,
            request_id=request_id,
        )

    messages = build_messages(query, built.context_block)

    try:
        llm_response = llm.generate(messages, temperature=settings.llm_temperature)
    except LLMUnavailableError:
        log_event(db, AuditEventType.CHAT_REFUSED, user=user, details={"query": query, "reason": "llm_unavailable"},request_id=request_id)
        return GenerationResult(
            status=AnswerStatus.LLM_UNAVAILABLE,
            answer=(
                "The AI model is currently unavailable, so I can't generate an answer "
                "right now. Your query was processed and authorized context was found, "
                "but the language model backend could not be reached. Please try again shortly."
            ),
            sources=built.sources,
            injection_flags=built.injection_flags,
            model=None,
            denied_sources=retrieval_result.denied,
            request_id=request_id,
        )

    # --- SOFT REFUSAL: model itself determined context was insufficient --
    # This is a courtesy classification, not a security control -- see
    # module note: a local model can phrase this differently despite
    # the system prompt's instruction, in which case this simply falls
    # through to ANSWERED with whatever the model actually said. That
    # is an accuracy/UX concern, not an authorization concern: either
    # way, only authorized context was ever in `messages`.
    if llm_response.content.strip().startswith(_MODEL_REFUSAL_MARKER):
        log_event(db, AuditEventType.CHAT_REFUSED, user=user, details={"query": query, "reason": "model_determined_insufficient"},request_id=request_id)
        return GenerationResult(
            status=AnswerStatus.REFUSED_BY_MODEL,
            answer=llm_response.content,
            sources=[],  # no sources cited on refusal, even if some were in context
            injection_flags=built.injection_flags,
            model=llm_response.model,
            denied_sources=retrieval_result.denied,
            request_id=request_id,
        )

    log_event(db, AuditEventType.CHAT_ANSWERED, user=user, details={"query": query, "source_count": len(built.sources)},request_id=request_id)
    return GenerationResult(
        status=AnswerStatus.ANSWERED,
        answer=llm_response.content,
        sources=built.sources,
        injection_flags=built.injection_flags,
        model=llm_response.model,
        denied_sources=retrieval_result.denied,
        request_id=request_id,
    )