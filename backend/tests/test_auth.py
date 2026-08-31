import pytest

from app.models.db_models import Department, Role
from .conftest import make_user


@pytest.fixture(autouse=True)
def seed_test_user(db_session):
    make_user(
        db_session,
        email="test.intern@vaultmind.demo",
        role=Role.INTERN,
        department=Department.ENGINEERING,
        password="Password123!",
    )


def test_login_success(client):
    resp = client.post("/auth/login", json={"email": "test.intern@vaultmind.demo", "password": "Password123!"})
    assert resp.status_code == 200
    assert "access_token" in resp.json()


def test_login_wrong_password(client):
    resp = client.post("/auth/login", json={"email": "test.intern@vaultmind.demo", "password": "wrong"})
    assert resp.status_code == 401


def test_login_unknown_user(client):
    resp = client.post("/auth/login", json={"email": "nobody@vaultmind.demo", "password": "x"})
    assert resp.status_code == 401


def test_protected_route_requires_token(client):
    assert client.get("/auth/me").status_code == 401


def test_protected_route_with_valid_token(client):
    token = client.post("/auth/login", json={"email": "test.intern@vaultmind.demo", "password": "Password123!"}).json()["access_token"]
    resp = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["role"] == "intern"


def test_protected_route_with_invalid_token(client):
    resp = client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert resp.status_code == 401