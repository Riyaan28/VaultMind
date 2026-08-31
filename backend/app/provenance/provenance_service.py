"""
Provenance recording service: captures a tamper-evident record of a
chat answer, chained to the previous record. Called from the chat
route (9.2) after generate_answer() produces a result -- this module
never influences the answer itself, it only records evidence of what
happened, after the fact.
"""

import json
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.db_models import Document, ProvenanceRecord, User
from app.provenance.hashing import compute_record_hash, sha256_hex
from app.rag.context_builder import SourceRef


@dataclass(frozen=True)
class EvidenceEntry:
    chunk_id: str
    document_id: str
    document_title: str
    document_content_hash: str | None  # Document.content_hash, Phase 4.1 -- hash of the ORIGINAL uploaded file
    chunk_text_hash: str                # SHA-256 of this specific chunk's text, computed fresh here


def _build_source_evidence(db: Session, sources: list[SourceRef]) -> list[EvidenceEntry]:
    """
    For each cited source, pulls the parent Document's content_hash
    (proves which uploaded file version this came from) and computes a
    fresh hash of the chunk text actually used (proves exactly which
    excerpt, unambiguously, independent of chunk_index in case chunking
    logic ever changes).
    """
    from app.models.db_models import Chunk

    entries = []
    for source in sources:
        document_id = uuid.UUID(source.document_id)
        chunk_id = uuid.UUID(source.chunk_id)
        document = db.query(Document).filter(Document.id == document_id).first()
        chunk = db.query(Chunk).filter(Chunk.id == chunk_id).first()
        entries.append(
            EvidenceEntry(
                chunk_id=source.chunk_id,
                document_id=source.document_id,
                document_title=source.document_title,
                document_content_hash=document.content_hash if document else None,
                chunk_text_hash=sha256_hex(chunk.text) if chunk else "unavailable",
            )
        )
    return entries


def record_provenance(
    db: Session,
    user: User,
    query_text: str,
    answer_text: str,
    answer_status: str,
    model_used: str | None,
    sources: list[SourceRef],
    explanation_json: str = "{}",
    request_id: uuid.UUID | None = None,
) -> ProvenanceRecord:
    """
    Records one tamper-evident provenance entry, chained to whatever
    the most recent existing record's hash is. The request_id is supplied
    by the caller when available so it can correlate this record with
    audit log entries and its explanation. A generated ID preserves
    compatibility for older direct callers.
    """
    request_id = request_id or uuid.uuid4()
    query_hash = sha256_hex(query_text)
    answer_hash = sha256_hex(answer_text)

    evidence = _build_source_evidence(db, sources)
    source_evidence_json = json.dumps([e.__dict__ for e in evidence], sort_keys=True)

    # Find the most recent record to chain against. Ordering by
    # created_at is sufficient at this project's write volume; a
    # high-concurrency system would need a stronger sequencing
    # mechanism (e.g. a monotonic sequence column) to avoid a race
    # between two near-simultaneous requests picking the same
    # "previous" record -- noted here rather than silently assumed away.
    previous = (
        db.query(ProvenanceRecord)
        .order_by(ProvenanceRecord.created_at.desc())
        .first()
    )
    previous_hash = previous.record_hash if previous else None

    record_hash = compute_record_hash(
        request_id=str(request_id),
        query_hash=query_hash,
        answer_hash=answer_hash,
        source_evidence_json=source_evidence_json,
        previous_record_hash=previous_hash,
    )

    record = ProvenanceRecord(
        id=uuid.uuid4(),
        request_id=request_id,
        user_id=user.id,
        query_text=query_text,
        query_hash=query_hash,
        answer_text=answer_text,
        answer_hash=answer_hash,
        answer_status=answer_status,
        model_used=model_used,
        source_evidence=source_evidence_json,
        previous_record_hash=previous_hash,
        record_hash=record_hash,
        explanation_json=explanation_json,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def verify_record(db: Session, record: ProvenanceRecord) -> bool:
    """
    Recomputes record_hash from the record's own stored fields and
    confirms it matches what's persisted. It also recomputes the hashes
    of the raw query and answer text, so changing either text cannot be
    hidden by leaving its stored hash unchanged. Does NOT verify the
    whole chain back to genesis (see verify_chain below for that).
    """
    if sha256_hex(record.query_text) != record.query_hash:
        return False
    if sha256_hex(record.answer_text) != record.answer_hash:
        return False

    recomputed = compute_record_hash(
        request_id=str(record.request_id),
        query_hash=record.query_hash,
        answer_hash=record.answer_hash,
        source_evidence_json=record.source_evidence,
        previous_record_hash=record.previous_record_hash,
    )
    return recomputed == record.record_hash


def verify_chain(db: Session) -> tuple[bool, str | None]:
    """
    Verifies the ENTIRE hash chain from genesis to the most recent
    record: every record's own hash is correct, AND every record's
    previous_record_hash correctly matches the actual preceding
    record's record_hash. Returns (is_valid, first_broken_request_id).

    This is what makes the "chain" meaningful: a single altered record
    anywhere in history breaks verification for everything after it.
    """
    records = db.query(ProvenanceRecord).order_by(ProvenanceRecord.created_at.asc()).all()

    expected_previous_hash = None
    for record in records:
        if not verify_record(db, record):
            return False, str(record.request_id)
        if record.previous_record_hash != expected_previous_hash:
            return False, str(record.request_id)
        expected_previous_hash = record.record_hash

    return True, None