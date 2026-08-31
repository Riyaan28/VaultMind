"""
Permission-aware retrieval -- THE enforcement point for the project's
core security invariant (spec section 12/13):

    UNAUTHORIZED DOCUMENT CONTENT MUST NEVER REACH THE LLM.

retrieve() is the ONLY function in this codebase that is allowed to
turn a user's query into chunk text. Nothing else -- no route, no
future RAG/LLM code in Phase 6+ -- should call vector_search() or query
Chunk.text directly. If Phase 6's context builder needs chunks, it
calls retrieve() and nothing else.

Flow implemented here, matching spec section 12 exactly:

    query
      -> vector_search()            (5.3, unfiltered candidates)
      -> for each candidate:
           load Document from Postgres
           PolicyEngine.evaluate_document_access(user, document.to_policy_metadata())
           -> allowed: keep, fetch Chunk.text, include in results
           -> denied:  drop silently from results, record for audit
      -> return only authorized chunks
"""

import uuid
from dataclasses import dataclass

from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.models.db_models import Chunk, Document, User
from app.policy.engine import PolicyEngine
from app.retrieval.embeddings import Embedder
from app.retrieval.hybrid_search import FusedCandidate, hybrid_search


@dataclass(frozen=True)
class AuthorizedChunk:
    """A chunk that has passed PolicyEngine -- safe to show to the user or place in LLM context."""
    chunk_id: str
    document_id: str
    document_title: str
    text: str
    score: float


@dataclass(frozen=True)
class DeniedCandidate:
    """
    A chunk that WAS semantically relevant but was blocked. Never
    exposed to the user or the LLM -- kept only for audit logging
    (Phase 10) so denials are traceable, not just silently invisible.
    """
    chunk_id: str
    document_id: str
    score: float
    reason: str


@dataclass(frozen=True)
class RetrievalResult:
    authorized: list[AuthorizedChunk]
    denied: list[DeniedCandidate]


def _parse_uuid(value: str | None) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def retrieve(
    query: str,
    user: User,
    db: Session,
    qdrant: QdrantClient,
    embedder: Embedder,
    policy_engine: PolicyEngine,
    collection_name: str,
    top_k_candidates: int = 20,
    max_results: int = 5,
) -> RetrievalResult:
    """
    THE permission-aware retrieval entry point.

    top_k_candidates: how many raw semantic matches to pull from Qdrant
    before filtering (deliberately generous -- some will be denied).
    max_results: how many AUTHORIZED chunks to return after filtering,
    ranked by score, highest first.
    """
    candidates: list[FusedCandidate] = hybrid_search(
        query=query,
        db=db,
        qdrant=qdrant,
        embedder=embedder,
        collection_name=collection_name,
        top_k=top_k_candidates,
    )

    authorized: list[AuthorizedChunk] = []
    denied: list[DeniedCandidate] = []

    # Cache Document lookups within this call -- multiple chunks
    # commonly belong to the same document, no need to hit Postgres
    # once per chunk for the same document_id.
    document_cache: dict[uuid.UUID, Document | None] = {}

    for candidate in candidates:
        if len(authorized) >= max_results:
            break

        document_id = _parse_uuid(candidate.document_id)
        chunk_id = _parse_uuid(candidate.chunk_id)
        if document_id is None or chunk_id is None:
            denied.append(
                DeniedCandidate(
                    chunk_id=candidate.chunk_id,
                    document_id=candidate.document_id,
                    score=candidate.score,
                    reason="Invalid identifier in retrieval index payload (fail-closed)",
                )
            )
            continue

        if document_id not in document_cache:
            document_cache[document_id] = (
                db.query(Document).filter(Document.id == document_id).first()
            )
        document = document_cache[document_id]

        if document is None:
            # Qdrant has a point referencing a document_id no longer in
            # Postgres (e.g. deleted without a corresponding Qdrant
            # cleanup). Fail closed: treat as denied, never as allowed.
            denied.append(
                DeniedCandidate(
                    chunk_id=candidate.chunk_id,
                    document_id=candidate.document_id,
                    score=candidate.score,
                    reason="Source document no longer exists (fail-closed)",
                )
            )
            continue

        decision = policy_engine.evaluate_document_access(user, document.to_policy_metadata())

        if not decision.allowed:
            denied.append(
                DeniedCandidate(
                    chunk_id=candidate.chunk_id,
                    document_id=candidate.document_id,
                    score=candidate.score,
                    reason=decision.reason,
                )
            )
            continue

        chunk = db.query(Chunk).filter(Chunk.id == chunk_id).first()
        if chunk is None:
            # Same fail-closed principle: a payload referencing a chunk
            # that no longer exists in Postgres is never surfaced.
            denied.append(
                DeniedCandidate(
                    chunk_id=candidate.chunk_id,
                    document_id=candidate.document_id,
                    score=candidate.score,
                    reason="Chunk record no longer exists (fail-closed)",
                )
            )
            continue

        authorized.append(
            AuthorizedChunk(
                chunk_id=str(chunk.id),
                document_id=str(document.id),
                document_title=document.title,
                text=chunk.text,
                score=candidate.score,
            )
        )

    return RetrievalResult(authorized=authorized, denied=denied)