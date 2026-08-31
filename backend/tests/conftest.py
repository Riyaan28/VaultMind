"""
Shared pytest fixtures.

Tests run against an isolated in-memory SQLite database, not your real
Postgres instance -- get_db is overridden per-test so nothing here
touches dev/prod data. If you already have a conftest.py with a
different DB strategy, replace this file with yours and keep only the
`client` and user-factory fixtures below, adapted to your session.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import hash_password
from app.models.db_models import Department, Role, User
from app.main import app

TEST_DATABASE_URL = "sqlite:///:memory:"

engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="function")
def db_session():
    """Fresh schema per test function -- no state leaks between tests."""
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def client(db_session):
    """FastAPI TestClient with get_db overridden to use the test session."""

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def make_user(
    db_session,
    email: str,
    role: Role,
    department: Department,
    password: str = "TestPassword123!",
) -> User:
    """Creates and persists a test user with a real hashed password so login() works end-to-end."""
    user = User(
        email=email,
        full_name=email.split("@")[0].replace(".", " ").title(),
        hashed_password=hash_password(password),
        role=role,
        department=department,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def login(client):
    """Returns a helper that logs a user in and returns their auth header dict."""

    def _login(email: str, password: str = "TestPassword123!") -> dict:
        resp = client.post("/auth/login", json={"email": email, "password": password})
        assert resp.status_code == 200, resp.text
        token = resp.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _login

# --- Phase 5 retrieval fixtures ------------------------------------------
#
# These use a REAL Qdrant instance (must be running via `docker compose
# up -d qdrant`) and a REAL embedding model, but a DEDICATED test
# collection, isolated from whatever you've uploaded during manual dev
# testing. Torn down after each test so tests never see each other's data.

from app.retrieval.embeddings import get_embedder
from app.retrieval.qdrant_store import ensure_collection, get_qdrant_client
from app.retrieval.indexing import index_document
from app.models.db_models import Department, Sensitivity

TEST_QDRANT_COLLECTION = "securecontext_chunks_test"


@pytest.fixture(scope="session")
def embedder():
    """Loaded once for the whole test session -- model loading is the slow part, reused across all retrieval tests."""
    return get_embedder()


@pytest.fixture
def qdrant_test_client(embedder):
    """
    Fresh, empty test collection per test function. Requires a real
    Qdrant instance reachable at QDRANT_URL (docker compose up -d qdrant).
    If Qdrant is unreachable, tests using this fixture fail with a
    clear connection error rather than silently skipping.
    """
    client = get_qdrant_client()
    ensure_collection(client, TEST_QDRANT_COLLECTION, embedder.dimension)
    yield client
    client.delete_collection(TEST_QDRANT_COLLECTION)


def make_document_with_chunks(
        
    db_session,
    qdrant_test_client,
    embedder,
    title: str,
    text: str,
    department: Department,
    sensitivity: Sensitivity,
    uploaded_by=None,
    allowed_user_ids=None,
):
    """
    Test helper: creates a Document + chunks it + indexes it into the
    TEST Qdrant collection, mirroring what document_routes.py does at
    upload time -- but callable directly in tests without going
    through HTTP/file-upload machinery.
    """
    import hashlib
    import uuid as uuid_module

    from app.ingestion.chunking import chunk_text
    from app.models.db_models import Chunk, Document

    content_bytes = text.encode("utf-8")
    document = Document(
        id=uuid_module.uuid4(),
        title=title,
        source_filename=f"{title}.txt",
        department=department,
        sensitivity=sensitivity,
        allowed_user_ids=allowed_user_ids or [],
        content_hash=hashlib.sha256(content_bytes).hexdigest(),
        uploaded_by=uploaded_by,
    )
    db_session.add(document)
    db_session.flush()

    spans = chunk_text(text, chunk_size=1200, overlap=200)
    for span in spans:
        db_session.add(
            Chunk(
                id=uuid_module.uuid4(),
                document_id=document.id,
                chunk_index=span.index,
                text=span.text,
                char_start=span.char_start,
                char_end=span.char_end,
            )
        )
    db_session.commit()
    db_session.refresh(document)

    index_document(document, db_session, qdrant_test_client, embedder, TEST_QDRANT_COLLECTION)
    return document

# --- Phase 7 LLM test double ----------------------------------------------

from app.llm.interface import LLMInterface, LLMResponse, LLMUnavailableError as _LLMUnavailableError


class FakeLLM(LLMInterface):
    """
    Deterministic LLMInterface test double -- no network calls, no
    Ollama required. Used by tests that need an LLM present but aren't
    testing the LLM integration itself (e.g. future Phase 8 grounded-
    generation tests will use this to control exactly what "the model"
    returns, without depending on real model output being predictable).
    """

    def __init__(self, canned_response: str = "This is a fake LLM response."):
        self.canned_response = canned_response
        self.simulate_unavailable = False
        self.last_messages: list[dict] | None = None

    def generate(self, messages: list[dict], temperature: float = 0.1) -> LLMResponse:
        self.last_messages = messages
        if self.simulate_unavailable:
            raise _LLMUnavailableError("FakeLLM configured to simulate unavailability")
        return LLMResponse(content=self.canned_response, model="fake-model-v1", prompt_tokens=10, completion_tokens=5)

    def health_check(self) -> bool:
        return not self.simulate_unavailable


@pytest.fixture
def fake_llm():
    return FakeLLM()