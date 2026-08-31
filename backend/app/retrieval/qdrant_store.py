"""
Qdrant client + collection lifecycle.

Collection payload schema (per point):
  - document_id: str (UUID) -- links back to Postgres `documents.id`
  - chunk_id: str (UUID)    -- links back to Postgres `chunks.id`
  - department: str          -- mirrors Document.department, indexed for
                                 metadata filtering
  - sensitivity: str          -- mirrors Document.sensitivity
  - allowed_user_ids: list[str] -- mirrors Document.allowed_user_ids

IMPORTANT: Qdrant payload filtering is used in Phase 5.4 as DEFENSE IN
DEPTH (cheap pre-filtering before results are returned), but it must
NEVER be the only authorization check. PolicyEngine.evaluate_document_access()
is always the authoritative decision -- see 5.4 for how both are used
together. Do not remove the PolicyEngine check just because Qdrant
filtering exists.
"""

from functools import lru_cache

from qdrant_client import QdrantClient
from qdrant_client.http import models as qmodels

from app.core.config import get_settings


class QdrantStoreError(RuntimeError):
    pass


def _raise_if_unavailable(client: QdrantClient, action: str) -> None:
    try:
        client.get_collections()
    except Exception as exc:  # noqa: BLE001
        raise QdrantStoreError(f"Qdrant is unavailable while {action}: {exc}") from exc


@lru_cache
def get_qdrant_client() -> QdrantClient:
    settings = get_settings()
    client = QdrantClient(url=settings.qdrant_url)
    try:
        client.get_collections()
    except Exception as exc:  # noqa: BLE001
        raise QdrantStoreError(f"Qdrant is unavailable at {settings.qdrant_url}: {exc}") from exc
    return client


def ensure_collection(client: QdrantClient, collection_name: str, vector_size: int) -> None:
    """
    Idempotent: creates the collection if it doesn't exist, does nothing
    if it already does. Safe to call on every app startup.
    """
    existing = [c.name for c in client.get_collections().collections]
    if collection_name in existing:
        return

    client.create_collection(
        collection_name=collection_name,
        vectors_config=qmodels.VectorParams(
            size=vector_size,
            distance=qmodels.Distance.COSINE,
        ),
    )

    # Payload indexes speed up metadata filtering in 5.4 -- without
    # these, department/sensitivity filters still work but scan
    # unindexed payload, which doesn't scale.
    client.create_payload_index(
        collection_name=collection_name,
        field_name="department",
        field_schema=qmodels.PayloadSchemaType.KEYWORD,
    )
    client.create_payload_index(
        collection_name=collection_name,
        field_name="sensitivity",
        field_schema=qmodels.PayloadSchemaType.KEYWORD,
    )
    client.create_payload_index(
        collection_name=collection_name,
        field_name="document_id",
        field_schema=qmodels.PayloadSchemaType.KEYWORD,
    )


def get_collection_info(client: QdrantClient, collection_name: str) -> dict:
    """Small helper for health checks / verification -- point count and vector size."""
    try:
        info = client.get_collection(collection_name)
    except Exception as exc:  # noqa: BLE001 -- surfaced as a clear degraded status, not a crash
        raise QdrantStoreError(f"Could not read collection '{collection_name}': {exc}") from exc

    return {
        "status": info.status,
        "points_count": info.points_count,
        "vector_size": info.config.params.vectors.size,
    }