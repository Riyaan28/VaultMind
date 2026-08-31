"""
Provenance verification endpoint -- admin-only, read-only. Exposes
verify_chain() live so tamper-evidence is checkable on demand, not
just via an internal script.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import require_role
from app.core.database import get_db
from app.models.db_models import ProvenanceRecord, Role, User
from app.provenance.provenance_service import verify_chain
from app.models.schemas import ChainVerificationOut

router = APIRouter(prefix="/provenance", tags=["provenance"])


@router.get("/verify", response_model=ChainVerificationOut)
def verify(
    user: User = Depends(require_role(Role.ADMIN)),
    db: Session = Depends(get_db),
):
    """
    Walks the entire provenance hash chain and confirms every record
    is internally consistent AND correctly linked to its predecessor.
    Admin-only: this is an integrity/audit operation, not something
    every user needs access to.
    """
    is_valid, broken_at = verify_chain(db)
    total = db.query(ProvenanceRecord).count()

    return ChainVerificationOut(
        valid=is_valid,
        total_records=total,
        first_broken_request_id=broken_at,
    )