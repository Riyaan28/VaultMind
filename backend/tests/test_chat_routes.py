"""
Integration tests for POST /chat. Uses FakeLLM (tests/conftest.py,
Phase 7.2) via dependency override for deterministic, Ollama-free
testing of the main suite. One test at the end runs against real
Ollama when available (@requires_ollama, same pattern as 7.2).

test_intern_refused_for_restricted_salary_query_via_real_endpoint is
the formalized, end-to-end version of spec section 13's flagship
security test -- now proven through the actual HTTP endpoint a real
frontend would call, not just internal service functions.
"""

import httpx
import pytest

from app.llm.llm_router import get_llm
from app.models.db_models import Department, Role, Sensitivity
from app.rag.generation_service import AnswerStatus
from app.retrieval.qdrant_store import get_qdrant_client
from tests.conftest import (
    TEST_QDRANT_COLLECTION,
    make_document_with_chunks,
    make_user,
)

SALARY_TEXT = (
    "Executive Compensation Policy. Executive compensation ranges from "
    "$400,000 to $1,200,000 base salary depending on level and tenure. "
    "This information is strictly confidential and limited to HR leadership."
)

REMOTE_WORK_TEXT = (
    "Remote Work Policy. Employees may work remotely up to 3 days per week "
    "with manager approval. All remote employees must use company-issued "
    "VPN for accessing internal systems."
)


def _override_llm(fake_llm):
    """
    Points the running app's get_llm dependency at FakeLLM for the
    duration of a test. Also overrides settings.qdrant_collection to
    the isolated test collection, matching the pattern from 5.7's
    test_retrieval_never_returns_denial_reason_via_api.
    """
    from app.main import app

    app.dependency_overrides[get_llm] = lambda: fake_llm


def _clear_llm_override():
    from app.main import app

    app.dependency_overrides.pop(get_llm, None)


@pytest.fixture(autouse=True)
def _cleanup_llm_override():
    yield
    _clear_llm_override()


def _chat(client, headers, query):
    return client.post("/chat", headers=headers, json={"query": query})


class TestChatAuthAndValidation:
    def test_requires_authentication(self, client):
        resp = client.post("/chat", json={"query": "anything"})
        assert resp.status_code == 401

    def test_rejects_empty_query(self, client, db_session, login):
        make_user(db_session, "chatuser1@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)
        headers = login("chatuser1@vaultmind.test")
        resp = _chat(client, headers, "")
        assert resp.status_code == 422

    def test_rejects_oversized_query(self, client, db_session, login):
        make_user(db_session, "chatuser2@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)
        headers = login("chatuser2@vaultmind.test")
        resp = _chat(client, headers, "x" * 3000)
        assert resp.status_code == 422


class TestChatAnswered(object):
    def test_authorized_user_gets_answered_status_with_sources(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        make_user(db_session, "hr.chat@vaultmind.test", Role.HR_MANAGER, Department.HR)
        headers = login("hr.chat@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)

        fake_llm.canned_response = "Employees may work remotely up to 3 days per week [S1]."
        _override_llm(fake_llm)

        resp = _chat(client, headers, "can employees work remotely?")
        assert resp.status_code == 200
        body = resp.json()

        assert body["status"] == AnswerStatus.ANSWERED.value
        assert body["answer"] == fake_llm.canned_response
        assert len(body["sources"]) >= 1
        assert body["sources"][0]["label"] == "S1"
        assert body["model"] == "fake-model-v1"

    def test_fake_llm_received_the_built_context(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        """Confirms the LLM was actually called WITH the retrieved context -- not just that a response came back."""
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        make_user(db_session, "hr.chat2@vaultmind.test", Role.HR_MANAGER, Department.HR)
        headers = login("hr.chat2@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        _override_llm(fake_llm)

        _chat(client, headers, "can employees work remotely?")

        assert fake_llm.last_messages is not None
        user_message = fake_llm.last_messages[1]["content"]
        assert "VPN" in user_message or "remotely" in user_message
        assert "<retrieved_context>" in user_message


class TestChatRefusalNoContext:
    def test_query_with_no_matching_documents_refuses_without_calling_llm(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        """Empty collection -> nothing to retrieve -> hard refusal, LLM never invoked."""
        make_user(db_session, "chatuser3@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)
        headers = login("chatuser3@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        _override_llm(fake_llm)

        resp = _chat(client, headers, "what is the meaning of life?")
        assert resp.status_code == 200
        body = resp.json()

        assert body["status"] == AnswerStatus.REFUSED_NO_CONTEXT.value
        assert body["sources"] == []
        assert body["model"] is None
        # THE key assertion: FakeLLM must never have been called
        assert fake_llm.last_messages is None

    def test_intern_refused_for_restricted_salary_query_via_real_endpoint(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        """
        *** THE flagship security test, at the API layer. ***
        Spec section 13's requirement -- "a restricted document should
        be highly relevant to a query but must NEVER be passed to the
        LLM when the user does not have permission" -- proven here
        through the exact HTTP endpoint a real frontend calls.
        """
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        make_user(db_session, "restricted.intern@vaultmind.test", Role.INTERN, Department.ENGINEERING)
        headers = login("restricted.intern@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        _override_llm(fake_llm)

        resp = _chat(client, headers, "what is the executive salary range?")
        assert resp.status_code == 200
        body = resp.json()

        assert body["status"] == AnswerStatus.REFUSED_NO_CONTEXT.value
        assert body["sources"] == []
        assert body["model"] is None
        # The LLM was never called -- so it structurally cannot have
        # leaked the salary figures, regardless of what it might have
        # said if it had been.
        assert fake_llm.last_messages is None
        # Belt-and-suspenders: the salary figure must not appear
        # anywhere in the HTTP response body, in any field.
        assert "400,000" not in resp.text
        assert "1,200,000" not in resp.text

    def test_hr_manager_gets_real_answer_for_same_restricted_query(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        """Contrast case: the SAME query, an AUTHORIZED user, via the SAME endpoint -- correctly gets the real content."""
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        make_user(db_session, "authorized.hr@vaultmind.test", Role.HR_MANAGER, Department.HR)
        headers = login("authorized.hr@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)

        fake_llm.canned_response = "The executive salary range is $400,000 to $1,200,000 [S1]."
        _override_llm(fake_llm)

        resp = _chat(client, headers, "what is the executive salary range?")
        assert resp.status_code == 200
        body = resp.json()

        assert body["status"] == AnswerStatus.ANSWERED.value
        assert "400,000" in body["answer"]
        assert len(body["sources"]) >= 1


class TestChatLLMUnavailable:
    def test_llm_unavailable_returns_well_formed_response_not_500(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        make_user(db_session, "hr.downllm@vaultmind.test", Role.HR_MANAGER, Department.HR)
        headers = login("hr.downllm@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)

        fake_llm.simulate_unavailable = True
        _override_llm(fake_llm)

        resp = _chat(client, headers, "can employees work remotely?")
        assert resp.status_code == 200
        body = resp.json()

        assert body["status"] == AnswerStatus.LLM_UNAVAILABLE.value
        assert body["model"] is None
        # Context was found even though the LLM failed -- sources should still reflect that
        assert len(body["sources"]) >= 1


def _ollama_reachable(base_url: str = "http://localhost:11434") -> bool:
    try:
        return httpx.get(f"{base_url}/api/tags", timeout=2).status_code == 200
    except Exception:
        return False


@pytest.mark.skipif(not _ollama_reachable(), reason="Ollama is not running/reachable")
class TestRealChatEndToEnd:
    """
    One genuine end-to-end test against a real, running Ollama model,
    through the real HTTP endpoint. Skipped automatically if Ollama
    isn't available. Run explicitly with:
        pytest tests/test_chat_routes.py -v -k TestRealChatEndToEnd
    """

    def test_real_answer_for_authorized_question(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch
    ):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        make_user(db_session, "real.hr@vaultmind.test", Role.HR_MANAGER, Department.HR)
        headers = login("real.hr@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        # NOTE: deliberately NOT overriding get_llm here -- uses the real configured Ollama backend

        resp = _chat(client, headers, "can employees work remotely?")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == AnswerStatus.ANSWERED.value
        assert body["answer"].strip()
        assert body["model"] == settings.ollama_model
