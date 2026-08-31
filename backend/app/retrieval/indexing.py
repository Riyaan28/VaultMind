"""
Indexing pipeline: Postgres Chunk rows -> embedded vectors in Qdrant.

This is the ONLY place that writes to Qdrant. Retrieval (5.4) only
reads from it. Keeping writes centralized here means the payload shape
(department/sensitivity/allowed_user_ids) can never drift between
what's indexed and what retrieval expects to filter on.
"""

import uuid

from qdrant_client.http import models as qmodels
from sqlalchemy.orm import Session

from app.models.db_models import Chunk, Document
from app.retrieval.embeddings import Embedder
from app.retrieval.qdrant_store import QdrantClient, ensure_collection


class IndexingError(RuntimeError):
    pass


def index_document(
    document: Document,
    db: Session,
    qdrant: QdrantClient,
    embedder: Embedder,
    collection_name: str,
) -> int:
    """
    Embeds and upserts every chunk belonging to `document`. Returns the
    number of chunks indexed. Also writes qdrant_point_id back onto
    each Chunk row so Postgres and Qdrant stay linked in both
    directions (needed for provenance in Phase 9, and for re-indexing
    logic later).

    Raises IndexingError on failure rather than leaving a Document row
    that claims success but has no searchable vectors -- callers
    (document_routes.py) should surface this clearly, not swallow it.
    """
    chunks = (
        db.query(Chunk)
        .filter(Chunk.document_id == document.id)
        .order_by(Chunk.chunk_index)
        .all()
    )
    if not chunks:
        raise IndexingError(f"Document {document.id} has no chunks to index")

    ensure_collection(qdrant, collection_name, embedder.dimension)

    texts = [c.text for c in chunks]
    try:
        vectors = embedder.embed_texts(texts)
    except Exception as exc:  # noqa: BLE001 -- embedding failures must not corrupt DB state
        raise IndexingError(f"Embedding failed for document {document.id}: {exc}") from exc

    points = []
    point_ids_by_chunk_id: dict[uuid.UUID, uuid.UUID] = {}

    for chunk, vector in zip(chunks, vectors):
        point_id = uuid.uuid4()
        point_ids_by_chunk_id[chunk.id] = point_id
        points.append(
            qmodels.PointStruct(
                id=str(point_id),
                vector=vector,
                payload={
                    "document_id": str(document.id),
                    "chunk_id": str(chunk.id),
                    "chunk_index": chunk.chunk_index,
                    "department": document.department.value,
                    "sensitivity": document.sensitivity.value,
                    "allowed_user_ids": [str(u) for u in (document.allowed_user_ids or [])],
                },
            )
        )

    try:
        qdrant.upsert(collection_name=collection_name, points=points)
    except Exception as exc:  # noqa: BLE001
        raise IndexingError(f"Qdrant upsert failed for document {document.id}: {exc}") from exc

    # Link Postgres chunks back to their Qdrant points now that the
    # upsert succeeded -- do this after upsert, not before, so we never
    # record a point_id for a vector that didn't actually make it in.
    for chunk in chunks:
        chunk.qdrant_point_id = point_ids_by_chunk_id[chunk.id]
    db.commit()

    return len(points)