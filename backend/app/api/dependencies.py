"""
Shared FastAPI dependencies for authorization.

require_role() is for ROUTE-LEVEL gating only (e.g. "only admins can
hit this admin endpoint"). It is NOT how document/chunk access is
decided -- that's PolicyEngine.evaluate_document_access() from Phase 3.1,
called directly against document metadata in the retrieval layer
(Phase 5). Don't reimplement that logic here.
"""

from fastapi import Depends, HTTPException, status

from app.core.security import get_current_user
from app.models.db_models import Role, User
from app.policy.engine import PolicyEngine, get_policy_engine


def require_role(*allowed_roles: Role):
    """
    Route dependency factory. Usage:

        @router.get("/admin/audit-log")
        def get_audit_log(user: User = Depends(require_role(Role.ADMIN))):
            ...

    Returns the authenticated User if their role is in allowed_roles,
    otherwise raises 403. This runs AFTER get_current_user, so an
    invalid/expired token still correctly produces 401, not 403.
    """

    def _check(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource",
            )
        return user

    return _check


def get_engine(engine: PolicyEngine = Depends(get_policy_engine)) -> PolicyEngine:
    """Thin pass-through so routes can Depends(get_engine) like any other dependency, rather than importing get_policy_engine directly."""
    return engine