import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret")

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.llm.llm_router import get_llm
from app.main import app


class _HealthyDB:
    def execute(self, query):
        _ = query
        return 1


class _FailingDB:
    def execute(self, query):
        _ = query
        raise RuntimeError("db down")


def _override_db(db_obj):
    def _dependency():
        yield db_obj

    return _dependency


def test_root_endpoint_returns_service_status():
    client = TestClient(app)
    response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "SecureContext AI"
    assert payload["status"] == "running"


def test_health_endpoint_reports_ok_when_db_is_reachable(fake_llm):
    app.dependency_overrides[get_db] = _override_db(_HealthyDB())
    app.dependency_overrides[get_llm] = _override_db(fake_llm)
    client = TestClient(app)

    try:
        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert response.json()["database"] == "ok"
    finally:
        app.dependency_overrides.clear()

def test_health_endpoint_reports_degraded_when_db_is_unreachable(fake_llm):
    app.dependency_overrides[get_db] = _override_db(_FailingDB())
    app.dependency_overrides[get_llm] = _override_db(fake_llm)
    client = TestClient(app)

    try:
        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["status"] == "degraded"
        assert response.json()["database"] == "unreachable: RuntimeError"
    finally:
        app.dependency_overrides.clear()
