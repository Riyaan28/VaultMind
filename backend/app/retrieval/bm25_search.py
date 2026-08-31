"""
BM25 keyword search over chunks, computed in-process from Postgres.

*** SAME SECURITY WARNING AS vector_search.py ***
This function is UNFILTERED BY PERMISSIONS. It must never be called
directly from a route or LLM context builder -- only from
app/retrieval/retrieval_service.py (5.6 will extend that module to
combine this with vector_search()).

PERFORMANCE NOTE: this rebuilds the BM25 index from ALL chunks in
Postgres on every call -- deliberately simple, no persistent index to
keep in sync. Fine at this project's scale (dozens-hundreds of
documents). If this were ever handling thousands of documents, the
index would need to be built once and incrementally updated instead
of rebuilt per query -- called out here rather than silently
becoming a bottleneck no one explained.
"""

import re
from dataclasses import dataclass

from rank_bm25 import BM25Okapi
from sqlalchemy.orm import Session

from app.models.db_models import Chunk


@dataclass(frozen=True)
class RawKeywordResult:
    """One candidate chunk from BM25, before any authorization check. Mirrors RawSearchResult's shape so retrieval_service.py can treat both uniformly."""
    chunk_id: str
    document_id: str
    department: str
    sensitivity: str
    allowed_user_ids: list[str]
    score: float


_TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
_FALLBACK_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "to",
    "was",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
}


def _tokenize(text: str) -> list[str]:
    """Simple lowercase alphanumeric tokenizer -- sufficient for BM25's purposes, no need for a full NLP tokenizer here."""
    return _TOKEN_PATTERN.findall(text.lower())


def bm25_search(
    query: str,
    db: Session,
    top_k: int = 20,
) -> list[RawKeywordResult]:
    """
    Returns up to top_k chunks ranked by BM25 score against `query`.
    UNFILTERED BY PERMISSIONS -- see module docstring.
    """
    chunks = (
        db.query(Chunk)
        .join(Chunk.document)
        .all()
    )
    if not chunks:
        return []

    tokenized_corpus = [_tokenize(c.text) for c in chunks]
    bm25 = BM25Okapi(tokenized_corpus)

    query_tokens = _tokenize(query)
    if not query_tokens:
        return []

    query_token_set = set(query_tokens)
    informative_query_tokens = {
        token for token in query_token_set if token not in _FALLBACK_STOPWORDS
    }
    scores = bm25.get_scores(query_tokens)

    scored_chunks = []
    for chunk, chunk_tokens, score in zip(chunks, tokenized_corpus, scores):
        effective_score = float(score)
        if effective_score <= 0:
            # In very small corpora (e.g. one document), BM25 can degenerate
            # to non-positive values even for exact matches. Fall back to a
            # simple overlap-based score so exact keyword matches still return.
            overlap_basis = informative_query_tokens or query_token_set
            overlap_count = len(overlap_basis.intersection(chunk_tokens))
            if overlap_count == 0:
                continue
            effective_score = overlap_count / len(overlap_basis)
        scored_chunks.append((chunk, effective_score))

    scored_chunks.sort(key=lambda pair: pair[1], reverse=True)

    results = []
    for chunk, score in scored_chunks[:top_k]:
        document = chunk.document
        results.append(
            RawKeywordResult(
                chunk_id=str(chunk.id),
                document_id=str(document.id),
                department=document.department.value,
                sensitivity=document.sensitivity.value,
                allowed_user_ids=[str(u) for u in (document.allowed_user_ids or [])],
                score=score,
            )
        )
    return results