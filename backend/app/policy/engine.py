"""
Policy engine: the single place that decides whether a given user is
allowed to see a given document/chunk.

This module has NO FastAPI, NO database session, and NO knowledge of
Qdrant. That's deliberate -- API routes (3.2) and permission-aware
retrieval (Phase 5) both call into this module, but the authorization
*decision* itself must never be duplicated or reimplemented in either
place. If you ever find yourself writing `if user.role == ...` logic
anywhere else in this codebase, it should be calling PolicyEngine
instead.

SECURITY INVARIANT (spec section 12):
This module is what stands between "semantically relevant chunk" and
"chunk enters the LLM context." A chunk that fails evaluate_document_access()
must never reach context construction, regardless of how relevant it is
to the query.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from app.models.db_models import Department, Role, Sensitivity, User

_POLICY_FILE = Path(__file__).parent / "policies.yaml"

# Ordinal ranking for comparing sensitivity levels. Kept explicit here
# (rather than relying on enum declaration order) so the ordering is
# obvious at a glance and can't silently change if db_models.py is
# ever reordered.
_SENSITIVITY_ORDER = {
    Sensitivity.PUBLIC: 0,
    Sensitivity.INTERNAL: 1,
    Sensitivity.CONFIDENTIAL: 2,
    Sensitivity.RESTRICTED: 3,
}


class PolicyConfigError(RuntimeError):
    """Raised when policies.yaml is missing, malformed, or references an unknown role/department/sensitivity."""


@dataclass(frozen=True)
class DocumentMetadata:
    """
    The minimal fields the policy engine needs to make a decision.
    Phase 4's Document/Chunk models will carry more fields (title,
    storage path, etc.) but must always be able to produce one of
    these for an authorization check -- this is the contract between
    ingestion/retrieval and the policy engine.

    allowed_users is an explicit ALLOW-LIST override (e.g. "share this
    one restricted doc with this one contractor"). It only ever grants
    access additively; it can never be used to deny access.
    """
    document_id: str
    department: Department
    sensitivity: Sensitivity
    allowed_users: frozenset = field(default_factory=frozenset)


@dataclass(frozen=True)
class PolicyDecision:
    """
    Result of an authorization check. `reason` is human-readable and
    safe to write to the audit log (Phase 10) -- it explains the
    decision (role, department, sensitivity threshold) but must never
    leak the *content* of a denied document.
    """
    allowed: bool
    reason: str


def _load_policy_config() -> dict:
    if not _POLICY_FILE.exists():
        raise PolicyConfigError(f"Policy file not found: {_POLICY_FILE}")

    with open(_POLICY_FILE, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    if not raw or "roles" not in raw:
        raise PolicyConfigError("policies.yaml must define a top-level 'roles' mapping")

    parsed: dict[Role, dict[str, Sensitivity]] = {}

    for role_name, dept_map in raw["roles"].items():
        try:
            role = Role(role_name)
        except ValueError as exc:
            raise PolicyConfigError(f"Unknown role in policies.yaml: '{role_name}'") from exc

        if not dept_map or "default" not in dept_map:
            raise PolicyConfigError(
                f"Role '{role_name}' in policies.yaml must define a 'default' sensitivity"
            )

        role_policy: dict[str, Sensitivity] = {}
        for dept_key, sensitivity_name in dept_map.items():
            if dept_key != "default":
                try:
                    Department(dept_key)
                except ValueError as exc:
                    raise PolicyConfigError(
                        f"Role '{role_name}' references unknown department "
                        f"'{dept_key}' in policies.yaml"
                    ) from exc
            try:
                sensitivity = Sensitivity(sensitivity_name)
            except ValueError as exc:
                raise PolicyConfigError(
                    f"Role '{role_name}', department '{dept_key}': "
                    f"unknown sensitivity '{sensitivity_name}'"
                ) from exc
            role_policy[dept_key] = sensitivity

        parsed[role] = role_policy

    # Every Role in the enum must have a policy entry. A missing role
    # would silently deny everyone in it -- a SAFE failure mode, but we
    # fail loudly at startup instead so it's caught in review rather
    # than discovered by a locked-out user in production.
    missing = [r for r in Role if r not in parsed]
    if missing:
        raise PolicyConfigError(
            f"policies.yaml is missing entries for role(s): {[r.value for r in missing]}"
        )

    return parsed


@lru_cache
def _get_policy_config() -> dict:
    """Parsed once per process, like get_settings(). policies.yaml changes require a process restart -- this is intentional for a security-relevant config file."""
    return _load_policy_config()


class PolicyEngine:
    """
    Stateless evaluator over the parsed policies.yaml config. Obtain an
    instance via get_policy_engine() rather than constructing directly,
    so the YAML is only parsed once per process.
    """

    def __init__(self, config: dict):
        self._config = config

    def max_sensitivity_for(self, role: Role, department: Department) -> Sensitivity:
        """The highest sensitivity level `role` may see within `department`."""
        role_policy = self._config[role]
        return role_policy.get(department.value, role_policy["default"])

    def evaluate_document_access(self, user: User, document: DocumentMetadata) -> PolicyDecision:
        """
        THE authorization decision. Must be called -- and must return
        allowed=True -- before any document/chunk content is placed
        into LLM context, returned in retrieval results, or shown in
        provenance to the user.
        """
        if not user.is_active:
            return PolicyDecision(False, "User account is inactive")

        if user.id in document.allowed_users:
            return PolicyDecision(True, "Explicit user-level grant")

        max_allowed = self.max_sensitivity_for(user.role, document.department)
        if _SENSITIVITY_ORDER[document.sensitivity] <= _SENSITIVITY_ORDER[max_allowed]:
            return PolicyDecision(
                True,
                f"Role '{user.role.value}' permits '{document.sensitivity.value}' "
                f"in department '{document.department.value}'",
            )

        return PolicyDecision(
            False,
            f"Role '{user.role.value}' is limited to '{max_allowed.value}' in "
            f"department '{document.department.value}'; document is "
            f"'{document.sensitivity.value}'",
        )


@lru_cache
def get_policy_engine() -> PolicyEngine:
    """FastAPI routes/dependencies should use Depends(get_policy_engine)."""
    return PolicyEngine(_get_policy_config())