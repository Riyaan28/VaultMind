"""
Pure unit tests for PolicyEngine -- no DB, no HTTP. These exercise the
actual security-critical decision logic in isolation, per spec section
26's requirement to test role permissions and document access
explicitly, not just "does the chatbot answer."
"""

import pytest

from app.models.db_models import Department, Role, Sensitivity, User
from app.policy.engine import DocumentMetadata, get_policy_engine


@pytest.fixture
def engine():
    return get_policy_engine()


def _fake_user(role: Role, department: Department, is_active: bool = True, user_id="00000000-0000-0000-0000-000000000001") -> User:
    """A User-shaped object without touching the DB -- PolicyEngine only reads role/department/is_active/id."""
    u = User()
    u.id = user_id
    u.role = role
    u.department = department
    u.is_active = is_active
    return u


class TestFinanceAnalyst:
    def test_can_access_confidential_finance_doc(self, engine):
        user = _fake_user(Role.FINANCE_ANALYST, Department.FINANCE)
        doc = DocumentMetadata("d1", Department.FINANCE, Sensitivity.CONFIDENTIAL)
        decision = engine.evaluate_document_access(user, doc)
        assert decision.allowed is True

    def test_cannot_access_restricted_finance_doc(self, engine):
        user = _fake_user(Role.FINANCE_ANALYST, Department.FINANCE)
        doc = DocumentMetadata("d2", Department.FINANCE, Sensitivity.RESTRICTED)
        decision = engine.evaluate_document_access(user, doc)
        assert decision.allowed is False

    def test_cannot_access_engineering_confidential_doc(self, engine):
        """Finance analyst has no elevated access outside their own department."""
        user = _fake_user(Role.FINANCE_ANALYST, Department.FINANCE)
        doc = DocumentMetadata("d3", Department.ENGINEERING, Sensitivity.CONFIDENTIAL)
        decision = engine.evaluate_document_access(user, doc)
        assert decision.allowed is False

    def test_can_access_public_engineering_doc(self, engine):
        user = _fake_user(Role.FINANCE_ANALYST, Department.FINANCE)
        doc = DocumentMetadata("d4", Department.ENGINEERING, Sensitivity.PUBLIC)
        decision = engine.evaluate_document_access(user, doc)
        assert decision.allowed is True


class TestIntern:
    @pytest.mark.parametrize("department", list(Department))
    def test_intern_denied_confidential_everywhere(self, engine, department):
        user = _fake_user(Role.INTERN, Department.ENGINEERING)
        doc = DocumentMetadata("d5", department, Sensitivity.CONFIDENTIAL)
        decision = engine.evaluate_document_access(user, doc)
        assert decision.allowed is False

    @pytest.mark.parametrize("department", list(Department))
    def test_intern_allowed_public_everywhere(self, engine, department):
        user = _fake_user(Role.INTERN, Department.ENGINEERING)
        doc = DocumentMetadata("d6", department, Sensitivity.PUBLIC)
        decision = engine.evaluate_document_access(user, doc)
        assert decision.allowed is True


class TestInactiveUser:
    def test_inactive_user_denied_even_for_public_doc(self, engine):
        """An inactive account must be denied regardless of what the document's sensitivity is -- account status is checked before any sensitivity comparison."""
        user = _fake_user(Role.ADMIN, Department.ADMIN, is_active=False)
        doc = DocumentMetadata("d7", Department.HR, Sensitivity.PUBLIC)
        decision = engine.evaluate_document_access(user, doc)
        assert decision.allowed is False
        assert "inactive" in decision.reason.lower()


class TestExplicitGrant:
    def test_allowed_users_override_grants_access(self, engine):
        """Even a role that would normally be denied gets in via an explicit per-document grant."""
        user = _fake_user(Role.INTERN, Department.ENGINEERING, user_id="user-42")
        doc = DocumentMetadata(
            "d8", Department.LEGAL, Sensitivity.RESTRICTED, allowed_users=frozenset({"user-42"})
        )
        decision = engine.evaluate_document_access(user, doc)
        assert decision.allowed is True
        assert "explicit" in decision.reason.lower()

    def test_allowed_users_does_not_grant_other_users(self, engine):
        """The allow-list is additive per-user -- it must not accidentally widen access for anyone not explicitly listed."""
        user = _fake_user(Role.INTERN, Department.ENGINEERING, user_id="someone-else")
        doc = DocumentMetadata(
            "d9", Department.LEGAL, Sensitivity.RESTRICTED, allowed_users=frozenset({"user-42"})
        )
        decision = engine.evaluate_document_access(user, doc)
        assert decision.allowed is False


class TestCriticalSecurityInvariant:
    def test_highly_relevant_but_unauthorized_doc_is_denied(self, engine):
        """
        THE most important test in this sub-phase (spec section 13):
        a document being the most semantically relevant result must
        have zero bearing on whether it's authorized. This test
        doesn't touch retrieval yet (that's Phase 5) -- it proves the
        authorization decision itself is blind to relevance, which is
        the property Phase 5's retrieval filter will depend on.
        """
        user = _fake_user(Role.INTERN, Department.ENGINEERING)
        # Imagine this doc is the #1 semantic match for the intern's query --
        # the engine has no concept of "relevance" and must still deny it.
        highly_relevant_but_restricted = DocumentMetadata(
            "top-secret-salary-doc", Department.HR, Sensitivity.RESTRICTED
        )
        decision = engine.evaluate_document_access(user, highly_relevant_but_restricted)
        assert decision.allowed is False