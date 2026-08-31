"""
JWT edge cases beyond "garbage string" (already covered in
test_policy_routes.py): expired tokens and tampered-payload tokens.
These are meaningfully different failure modes -- an expired token has
a valid signature but a past exp claim; a tampered token has a payload
that doesn't match its signature. Both must be rejected, and for
different reasons than a token that's simply malformed.
"""

from datetime import datetime, timedelta, timezone

import jwt as pyjwt
import pytest

from app.core.config import get_settings
from app.models.db_models import Department, Role
from tests.conftest import make_user


def _make_token(user_id, role, department, secret, algorithm, expire_delta):
    payload = {
        "sub": str(user_id),
        "role": role.value,
        "department": department.value,
        "exp": datetime.now(timezone.utc) + expire_delta,
    }
    return pyjwt.encode(payload, secret, algorithm=algorithm)


class TestExpiredToken:
    def test_expired_token_is_rejected(self, client, db_session):
        user = make_user(db_session, "jwtexpired@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)
        settings = get_settings()

        expired_token = _make_token(
            user.id, user.role, user.department,
            settings.jwt_secret_key, settings.jwt_algorithm,
            expire_delta=timedelta(minutes=-5),  # expired 5 minutes ago
        )

        resp = client.get("/policy/me", headers={"Authorization": f"Bearer {expired_token}"})
        assert resp.status_code == 401

    def test_token_expiring_in_the_future_is_accepted(self, client, db_session):
        """Sanity check that the test helper itself is correct -- a validly-signed, non-expired token should work."""
        user = make_user(db_session, "jwtvalid@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)
        settings = get_settings()

        valid_token = _make_token(
            user.id, user.role, user.department,
            settings.jwt_secret_key, settings.jwt_algorithm,
            expire_delta=timedelta(minutes=60),
        )

        resp = client.get("/policy/me", headers={"Authorization": f"Bearer {valid_token}"})
        assert resp.status_code == 200


class TestTamperedToken:
    def test_token_signed_with_wrong_secret_is_rejected(self, client, db_session):
        """Simulates an attacker who knows the JWT structure but not the real signing secret."""
        user = make_user(db_session, "jwtforged@vaultmind.test", Role.INTERN, Department.ENGINEERING)
        settings = get_settings()

        forged_token = _make_token(
            user.id, user.role, user.department,
            secret="not-the-real-secret-attacker-guessed-this",
            algorithm=settings.jwt_algorithm,
            expire_delta=timedelta(minutes=60),
        )

        resp = client.get("/policy/me", headers={"Authorization": f"Bearer {forged_token}"})
        assert resp.status_code == 401

    def test_token_with_role_escalated_via_forged_payload_is_rejected(self, client, db_session):
        """
        THE critical privilege-escalation case: an attacker crafts a
        token claiming role=admin for an intern's user ID, but cannot
        produce a valid signature without the real secret. Must fail
        closed -- if this ever passed, it would be a full auth bypass.
        """
        intern = make_user(db_session, "jwtescalate@vaultmind.test", Role.INTERN, Department.ENGINEERING)
        settings = get_settings()

        forged_admin_token = _make_token(
            intern.id, Role.ADMIN, Department.ADMIN,  # claims admin, but...
            secret="attacker-guessed-wrong-secret",     # ...signed with the wrong key
            algorithm=settings.jwt_algorithm,
            expire_delta=timedelta(minutes=60),
        )

        resp = client.get("/audit/log", headers={"Authorization": f"Bearer {forged_admin_token}"})
        assert resp.status_code == 401  # rejected at signature validation, never reaches the role check

    def test_token_with_algorithm_none_is_rejected(self, client, db_session):
        """
        Classic JWT vulnerability: some libraries historically accepted
        alg=none tokens (unsigned). Confirms this backend's JWT decode
        does not fall into that trap.
        """
        user = make_user(db_session, "jwtnonealg@vaultmind.test", Role.ADMIN, Department.ADMIN)

        unsigned_payload = {
            "sub": str(user.id), "role": "admin", "department": "admin",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=60),
        }
        unsigned_token = pyjwt.encode(unsigned_payload, key="", algorithm="none")

        resp = client.get("/audit/log", headers={"Authorization": f"Bearer {unsigned_token}"})
        assert resp.status_code == 401

    def test_malformed_subject_claim_is_rejected_not_500(self, client, db_session):
        """A token with a non-UUID 'sub' claim must fail cleanly (401), not crash the server (500)."""
        settings = get_settings()
        bad_payload = {
            "sub": "not-a-valid-uuid",
            "role": "admin", "department": "admin",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=60),
        }
        bad_token = pyjwt.encode(bad_payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)

        resp = client.get("/policy/me", headers={"Authorization": f"Bearer {bad_token}"})
        assert resp.status_code == 401