"""
Audit log query endpoint -- admin-only, read-only. Supports basic
filtering by event_type and user, since "show me all denials for this
user" or "show me every injection flag this month" are the realistic
things an admin would want to check.
"""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import require_role
from app.core.database import get_db
from app.models.db_models import AuditEventType, AuditLogEntry, Role, User
from app.models.schemas import AuditLogEntryOut

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/log", response_model=list[AuditLogEntryOut])
def get_audit_log(
    event_type: AuditEventType | None = Query(None),
    user_id: uuid.UUID | None = Query(None),
    limit: int = Query(100, le=500),
    admin: User = Depends(require_role(Role.ADMIN)),
    db: Session = Depends(get_db),
):
    query = db.query(AuditLogEntry)
    if event_type is not None:
        query = query.filter(AuditLogEntry.event_type == event_type)
    if user_id is not None:
        query = query.filter(AuditLogEntry.user_id == user_id)

    entries = query.order_by(AuditLogEntry.created_at.desc()).limit(limit).all()

    return [
        AuditLogEntryOut(
            id=e.id,
            event_type=e.event_type,
            user_email_snapshot=e.user_email_snapshot,
            details=e.details,
            request_id=e.request_id,
            created_at=e.created_at,
        )
        for e in entries
    ]