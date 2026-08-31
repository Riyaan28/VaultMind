"""
Hybrid retrieval: merges vector_search() and bm25_search() candidates
via Reciprocal Rank Fusion (RRF).

*** SAME SECURITY WARNING AS vector_search.py / bm25_search.py ***
This is STILL unfiltered by permissions. It only combines two
unauthorized candidate lists into one unauthorized candidate list.
retrieval_service.py applies PolicyEngine filtering to whatever this
returns -- exactly as it did with vector_search() alone in 5.4. No
change to that filtering logic was needed to add this.

WHY RRF (not weighted score averaging):
Cosine similarity (vector) and BM25 scores live on completely
different, incomparable scales -- averaging them directly would be
mixing units. RRF sidesteps this by only using each method's RANK
(1st, 2nd, 3rd...) rather than its raw score, which is why it's a
standard, simple choice for combining heterogeneous retrieval signals.

score(chunk) = sum over each retrieval method where chunk appears:
                   1 / (k + rank_in_that_method)

k is a small constant (RRF_K, default 60, a widely-used default from
the original RRF paper) that dampens the influence of very top ranks
so the fusion isn't overly dominated by whichever method happens to
rank something #1.
"""

from dataclasses import dataclass

from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.retrieval.bm25_search import bm25_search
from app.retrieval.embeddings import Embedder
from app.retrieval.vector_search import vector_search


@dataclass(frozen=True)
class FusedCandidate:
    """A candidate chunk after RRF fusion -- still UNFILTERED by permissions. Carries the same metadata shape as RawSearchResult/RawKeywordResult so retrieval_service.py doesn't need to special-case it."""
    chunk_id: str
    document_id: str
    department: str
    sensitivity: str
    allowed_user_ids: list[str]
    score: float  # fused RRF score, NOT a cosine similarity or BM25 score -- don't compare it across calls or display it to users as if it were


def hybrid_search(
    query: str,
    db: Session,
    qdrant: QdrantClient,
    embedder: Embedder,
    collection_name: str,
    top_k: int = 20,
    rrf_k: int = 60,
) -> list[FusedCandidate]:
    """
    Runs vector_search() and bm25_search() independently, then fuses
    their rankings via RRF. UNFILTERED BY PERMISSIONS -- see module
    docstring.
    """
    vector_results = vector_search(query, qdrant, embedder, collection_name, top_k=top_k)
    keyword_results = bm25_search(query, db, top_k=top_k)

    # chunk_id -> accumulated RRF score
    fused_scores: dict[str, float] = {}
    # chunk_id -> metadata (identical across both lists for the same chunk_id, take whichever we see first)
    metadata: dict[str, dict] = {}

    for rank, result in enumerate(vector_results, start=1):
        fused_scores[result.chunk_id] = fused_scores.get(result.chunk_id, 0.0) + 1.0 / (rrf_k + rank)
        metadata.setdefault(
            result.chunk_id,
            {
                "document_id": result.document_id,
                "department": result.department,
                "sensitivity": result.sensitivity,
                "allowed_user_ids": result.allowed_user_ids,
            },
        )

    for rank, result in enumerate(keyword_results, start=1):
        fused_scores[result.chunk_id] = fused_scores.get(result.chunk_id, 0.0) + 1.0 / (rrf_k + rank)
        metadata.setdefault(
            result.chunk_id,
            {
                "document_id": result.document_id,
                "department": result.department,
                "sensitivity": result.sensitivity,
                "allowed_user_ids": result.allowed_user_ids,
            },
        )

    fused = [
        FusedCandidate(
            chunk_id=chunk_id,
            document_id=meta["document_id"],
            department=meta["department"],
            sensitivity=meta["sensitivity"],
            allowed_user_ids=meta["allowed_user_ids"],
            score=fused_scores[chunk_id],
        )
        for chunk_id, meta in metadata.items()
    ]
    fused.sort(key=lambda c: c.score, reverse=True)

    # Drop very weak tail candidates that were never the top result in
    # any signal list. This keeps obvious retrieval noise from being
    # surfaced after permission filtering backfills with low-quality hits.
    min_rrf_score = 1.0 / (rrf_k + 1)
    return [candidate for candidate in fused if candidate.score >= min_rrf_score][:top_k]