"""
Audit logging service. log_event() is the ONLY function that should
write to AuditLogEntry -- keeping writes centralized means the schema
of `details` per event_type stays consistent and discoverable in one
place, rather than each caller inventing its own JSON shape.

DESIGN NOTE: logging failures must never break the operation being
logged. If writing an audit entry fails (e.g. a transient DB issue),
that failure is caught and reported via return value, not raised --
a user's login or chat request should not fail because the audit
subsystem had a hiccup. This mirrors the "don't let a secondary
concern break a primary one" principle already used for indexing
failures in Phase 5.2 (207, not a rollback).
"""

import json
import uuid

from sqlalchemy.orm import Session

from app.models.db_models import AuditEventType, AuditLogEntry, User


def log_event(
    db: Session,
    event_type: AuditEventType,
    user: User | None = None,
    details: dict | None = None,
    request_id: uuid.UUID | None = None,
) -> AuditLogEntry | None:
    """
    Writes one audit log entry. Returns the persisted entry, or None if
    writing failed (caller should not treat a None return as a reason
    to fail the calling operation -- see module docstring).
    """
    entry = AuditLogEntry(
        id=uuid.uuid4(),
        event_type=event_type,
        user_id=user.id if user else None,
        user_email_snapshot=user.email if user else None,
        details=json.dumps(details or {}, default=str, sort_keys=True),
        request_id=request_id,
    )
    try:
        db.add(entry)
        db.commit()
        db.refresh(entry)
        return entry
    except Exception:  # noqa: BLE001 -- audit logging must never crash the calling operation
        db.rollback()
        return None


def log_retrieval_denials(
    db: Session,
    user: User,
    query: str,
    denied_candidates: list,  # list[DeniedCandidate] from retrieval_service.py -- typed loosely here to avoid a circular import
    request_id: uuid.UUID | None = None,
) -> None:
    """
    Convenience wrapper: logs one AuditLogEntry per denied candidate
    from a retrieve() call. Called from generation_service.py (10.2)
    right after retrieve() runs, regardless of whether the overall
    request ended in an answer or a refusal -- every individual denial
    is worth its own record for spec section 13's audit trail.
    """
    for denied in denied_candidates:
        log_event(
            db=db,
            event_type=AuditEventType.RETRIEVAL_DENIED,
            user=user,
            details={
                "query": query,
                "document_id": denied.document_id,
                "chunk_id": denied.chunk_id,
                "reason": denied.reason,
                "score": denied.score,
            },
            request_id=request_id,
        )


def log_injection_flags(
    db: Session,
    user: User,
    injection_flags: list,  # list[InjectionFlag] from injection_defense.py
    request_id: uuid.UUID | None = None,
) -> None:
    """Logs one AuditLogEntry per chunk flagged as a possible injection attempt."""
    for flag in injection_flags:
        log_event(
            db=db,
            event_type=AuditEventType.INJECTION_FLAGGED,
            user=user,
            details={
                "chunk_id": flag.chunk_id,
                "matched_patterns": flag.matched_patterns,
            },
            request_id=request_id,
        )