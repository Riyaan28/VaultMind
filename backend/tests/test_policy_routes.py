"""
Integration tests for GET /policy/me -- real HTTP requests through
TestClient, real login flow, real JWTs. Confirms the policy engine is
actually wired into the running app, not just correct in isolation.
"""

from app.models.db_models import Department, Role
from tests.conftest import make_user


class TestPolicyMeEndpoint:
    def test_requires_authentication(self, client):
        resp = client.get("/policy/me")
        assert resp.status_code == 401

    def test_rejects_garbage_token(self, client):
        resp = client.get("/policy/me", headers={"Authorization": "Bearer not-a-real-token"})
        assert resp.status_code == 401

    def test_finance_analyst_effective_policy(self, client, db_session, login):
        make_user(db_session, "alice@example.com", Role.FINANCE_ANALYST, Department.FINANCE)
        headers = login("alice@example.com")

        resp = client.get("/policy/me", headers=headers)
        assert resp.status_code == 200
        body = resp.json()

        assert body["role"] == "finance_analyst"
        assert body["department"] == "finance"

        by_dept = {entry["department"]: entry["max_sensitivity"] for entry in body["effective_policy"]}
        assert by_dept["finance"] == "confidential"
        assert by_dept["engineering"] == "public"
        assert by_dept["hr"] == "public"

    def test_intern_effective_policy_is_public_everywhere(self, client, db_session, login):
        make_user(db_session, "bob@example.com", Role.INTERN, Department.ENGINEERING)
        headers = login("bob@example.com")

        resp = client.get("/policy/me", headers=headers)
        assert resp.status_code == 200
        by_dept = {e["department"]: e["max_sensitivity"] for e in resp.json()["effective_policy"]}

        assert all(level == "public" for level in by_dept.values())

    def test_admin_effective_policy(self, client, db_session, login):
        make_user(db_session, "carol@example.com", Role.ADMIN, Department.ADMIN)
        headers = login("carol@example.com")

        resp = client.get("/policy/me", headers=headers)
        assert resp.status_code == 200
        by_dept = {e["department"]: e["max_sensitivity"] for e in resp.json()["effective_policy"]}

        assert all(level == "restricted" for level in by_dept.values())

    def test_response_never_leaks_password_fields(self, client, db_session, login):
        """Defensive check: PolicyMeResponse must never accidentally expose credentials, even indirectly."""
        make_user(db_session, "dave@example.com", Role.ENGINEER, Department.ENGINEERING)
        headers = login("dave@example.com")

        resp = client.get("/policy/me", headers=headers)
        body_text = resp.text.lower()
        assert "password" not in body_text
        assert "hashed" not in body_text