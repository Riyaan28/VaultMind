"""
Retrieval endpoint -- lets any authenticated user search across
documents, results filtered to exactly what they're authorized to see.
This is NOT the chat/RAG endpoint (that's Phase 6+); it exists so
permission-aware retrieval is independently verifiable through the API
before an LLM is involved at all.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.db_models import User
from app.policy.engine import PolicyEngine, get_policy_engine
from app.retrieval.embeddings import Embedder, get_embedder
from app.retrieval.qdrant_store import QdrantStoreError, get_qdrant_client
from app.retrieval.retrieval_service import retrieve
from app.models.schemas import RetrievedChunkOut

router = APIRouter(prefix="/retrieval", tags=["retrieval"])


@router.get("/search", response_model=list[RetrievedChunkOut])
def search(
    q: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    qdrant: QdrantClient = Depends(get_qdrant_client),
    embedder: Embedder = Depends(get_embedder),
    policy_engine: PolicyEngine = Depends(get_policy_engine),
):
    """
    Open to ANY authenticated user (not admin-only) -- unlike upload,
    reading is governed entirely by PolicyEngine per-document, not by
    role-gating the whole endpoint. Two different interns hitting this
    with the same query can legitimately get different results.

    Deliberately does NOT return `denied` candidates or the reasons
    for denial -- that information belongs in the audit log (Phase
    10), not in a user-facing response. Confirming "a restricted
    document about X exists but you can't see it" is itself a minor
    information leak; this endpoint simply omits it.
    """
    settings = get_settings()
    try:
        result = retrieve(
            query=q,
            user=user,
            db=db,
            qdrant=qdrant,
            embedder=embedder,
            policy_engine=policy_engine,
            collection_name=settings.qdrant_collection,
        )
    except (QdrantStoreError, Exception) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Retrieval backend is unavailable: {exc}",
        ) from exc

    return [
        RetrievedChunkOut(
            chunk_id=c.chunk_id,
            document_id=c.document_id,
            document_title=c.document_title,
            text=c.text,
            score=c.score,
        )
        for c in result.authorized
    ]