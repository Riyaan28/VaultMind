"""
Document ingestion endpoints. Upload is admin-only (see RECOMMENDED
CHANGE in the Phase 4.2 checkpoint) -- who can ADD content to the
system is a separate authorization question from who can READ it,
which is what PolicyEngine governs starting Phase 5.

SECURITY NOTE: this router does not expose chunk *text* anywhere.
GET /documents returns metadata only. Reading actual chunk content
without going through PolicyEngine.evaluate_document_access() would
violate the core invariant in spec section 12 -- don't add that here.
"""

import hashlib
import uuid

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from qdrant_client import QdrantClient
from app.api.dependencies import require_role
from app.core.config import get_settings
from app.retrieval.embeddings import Embedder, get_embedder
from app.retrieval.indexing import IndexingError, index_document
from app.retrieval.qdrant_store import QdrantStoreError, get_qdrant_client
from app.core.database import get_db
from app.ingestion.chunking import chunk_text
from app.ingestion.extract import EmptyExtractionError, UnsupportedFileTypeError, extract_text
from app.models.db_models import Chunk, Department, Document, Role, Sensitivity, User
from app.models.schemas import DocumentSummary, DocumentUploadResponse
from app.audit.audit_service import log_event
from app.models.db_models import AuditEventType

router = APIRouter(prefix="/documents", tags=["documents"])

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB -- generous for text/PDF policy docs, prevents accidental huge uploads


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile,
    title: str = Form(...),
    department: Department = Form(...),
    sensitivity: Sensitivity = Form(...),
    allowed_user_ids: str = Form(""),
    user: User = Depends(require_role(Role.ADMIN)),
    db: Session = Depends(get_db),
    qdrant: QdrantClient = Depends(get_qdrant_client),
    embedder: Embedder = Depends(get_embedder),
):
    content = await file.read()

    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)}MB limit",
        )

    try:
        text = extract_text(file.filename, content)
    except UnsupportedFileTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except EmptyExtractionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    parsed_allowed_users: list[uuid.UUID] = []
    if allowed_user_ids.strip():
        try:
            parsed_allowed_users = [uuid.UUID(u.strip()) for u in allowed_user_ids.split(",") if u.strip()]
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="allowed_user_ids must be a comma-separated list of valid UUIDs",
            ) from exc

    content_hash = hashlib.sha256(content).hexdigest()

    settings = get_settings()
    spans = chunk_text(text, settings.chunk_size_chars, settings.chunk_overlap_chars)
    if not spans:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Document produced no chunks after chunking (content too short or whitespace-only)",
        )

    document = Document(
        id=uuid.uuid4(),
        title=title,
        source_filename=file.filename,
        department=department,
        sensitivity=sensitivity,
        allowed_user_ids=parsed_allowed_users,
        content_hash=content_hash,
        uploaded_by=user.id,
    )
    db.add(document)
    db.flush()  # assigns document.id-backed FK target without a full commit yet

    for span in spans:
        db.add(
            Chunk(
                id=uuid.uuid4(),
                document_id=document.id,
                chunk_index=span.index,
                text=span.text,
                char_start=span.char_start,
                char_end=span.char_end,
            )
        )

    db.commit()
    db.refresh(document)

    settings = get_settings()
    try:
        indexed_count = index_document(document, db, qdrant, embedder, settings.qdrant_collection)
    except (IndexingError, QdrantStoreError) as exc:
        # The Document/Chunk rows already committed successfully -- the
        # document exists and is safely stored, it's just not yet
        # searchable. Surface this clearly rather than pretending the
        # upload fully succeeded, so it can be re-indexed rather than
        # silently sitting invisible to retrieval.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE if isinstance(exc, QdrantStoreError) else status.HTTP_207_MULTI_STATUS,
            detail=f"Document saved (id={document.id}) but indexing failed: {exc}. "
                   f"Retry indexing via POST /documents/{document.id}/reindex.",
        ) from exc

    log_event(
        db=db,
        event_type=AuditEventType.DOCUMENT_UPLOADED,
        user=user,
        details={
            "document_id": str(document.id),
            "title": document.title,
            "department": document.department.value,
            "sensitivity": document.sensitivity.value,
            "chunk_count": indexed_count,
        },
    )

    return DocumentUploadResponse(
        id=document.id,
        title=document.title,
        department=document.department,
        sensitivity=document.sensitivity,
        chunk_count=indexed_count,
        content_hash=document.content_hash,
    )


@router.get("", response_model=list[DocumentSummary])
def list_documents(
    user: User = Depends(require_role(Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """
    Admin-only metadata listing -- title/department/sensitivity/chunk
    count, NEVER chunk text. This exists for ingestion visibility, not
    as a retrieval endpoint.
    """
    documents = db.query(Document).order_by(Document.created_at.desc()).all()
    return [
        DocumentSummary(
            id=d.id,
            title=d.title,
            department=d.department,
            sensitivity=d.sensitivity,
            chunk_count=len(d.chunks),
            created_at=d.created_at,
        )
        for d in documents
    ]


@router.post("/{document_id}/reindex", status_code=status.HTTP_200_OK)
def reindex_document(
    document_id: uuid.UUID,
    user: User = Depends(require_role(Role.ADMIN)),
    db: Session = Depends(get_db),
    qdrant: QdrantClient = Depends(get_qdrant_client),
    embedder: Embedder = Depends(get_embedder),
):
    """Re-embeds and re-upserts a document's chunks -- recovery path if indexing failed at upload time, or if the embedding model is changed."""
    document = db.query(Document).filter(Document.id == document_id).first()
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    settings = get_settings()
    try:
        indexed_count = index_document(document, db, qdrant, embedder, settings.qdrant_collection)
    except (IndexingError, QdrantStoreError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE if isinstance(exc, QdrantStoreError) else status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    return {"document_id": str(document.id), "chunks_indexed": indexed_count}