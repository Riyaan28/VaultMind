"""
Read-only endpoints for inspecting the authorization system itself.
These do NOT gate access to any document -- they exist so a developer
(or an interviewer) can verify the policy engine is actually wired up,
per different users, before Phase 4/5 introduce real documents.
"""

from fastapi import APIRouter, Depends

from app.api.dependencies import get_engine
from app.core.security import get_current_user
from app.models.db_models import Department, User
from app.policy.engine import PolicyEngine
from app.models.schemas import DepartmentPolicy, PolicyMeResponse

router = APIRouter(prefix="/policy", tags=["policy"])


@router.get("/me", response_model=PolicyMeResponse)
def get_my_policy(
    user: User = Depends(get_current_user),
    engine: PolicyEngine = Depends(get_engine),
):
    """
    Returns the current user's role/department and the maximum
    sensitivity they're permitted to see in every department -- the
    same computation Phase 5's retrieval filter will use, just
    surfaced here for visibility/testing.
    """
    effective = [
        DepartmentPolicy(
            department=dept,
            max_sensitivity=engine.max_sensitivity_for(user.role, dept),
        )
        for dept in Department
    ]
    return PolicyMeResponse(
        role=user.role,
        department=user.department,
        effective_policy=effective,
    )