"""
Raw vector similarity search against Qdrant.

*** SECURITY WARNING — READ BEFORE USING THIS MODULE ***

vector_search() returns chunks purely by semantic similarity. It has
NO knowledge of who is asking and applies NO authorization. A chunk
returned here may belong to a document the caller has no right to see.

This function must NEVER be called directly from an API route or from
anything that constructs LLM context. The only permitted caller is
app/retrieval/retrieval_service.py (Sub-phase 5.4), which wraps this
with PolicyEngine.evaluate_document_access() before anything reaches
the user or the LLM.

This module exists as a separate, narrow building block specifically
so that permission enforcement (5.4) can be unit-tested in isolation
against it -- verifying "this raw search returns the restricted chunk"
and "the wrapped version does not" as two distinct, provable facts.
"""

from dataclasses import dataclass

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels

from app.retrieval.embeddings import Embedder


@dataclass(frozen=True)
class RawSearchResult:
    """One candidate chunk from Qdrant, before any authorization check."""
    chunk_id: str
    document_id: str
    department: str
    sensitivity: str
    allowed_user_ids: list[str]
    score: float


def vector_search(
    query: str,
    qdrant: QdrantClient,
    embedder: Embedder,
    collection_name: str,
    top_k: int = 20,
) -> list[RawSearchResult]:
    """
    Returns up to top_k chunks ranked by cosine similarity to `query`.
    UNFILTERED BY PERMISSIONS -- see module docstring. top_k defaults
    to 20 (deliberately larger than what's ultimately shown to the
    user) so that after 5.4 filters out unauthorized chunks, there's
    still likely to be a useful number of authorized results left.
    """
    query_vector = embedder.embed_query(query)

    hits = qdrant.search(
        collection_name=collection_name,
        query_vector=query_vector,
        limit=top_k,
        with_payload=True,
    )

    results = []
    for hit in hits:
        payload = hit.payload or {}
        results.append(
            RawSearchResult(
                chunk_id=payload.get("chunk_id"),
                document_id=payload.get("document_id"),
                department=payload.get("department"),
                sensitivity=payload.get("sensitivity"),
                allowed_user_ids=payload.get("allowed_user_ids", []),
                score=hit.score,
            )
        )
    return results