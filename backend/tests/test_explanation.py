"""
Explanation service tests: unit tests for explain() itself (all four
AnswerStatus branches), and integration tests for
GET /chat/{request_id}/explain -- correctness, cross-user 404, admin
override, and request_id correlation across provenance/audit/explanation
for a single chat interaction.
"""

import json

import pytest

from app.explanation.explanation_service import explain
from app.llm.llm_router import get_llm
from app.models.db_models import AuditEventType, AuditLogEntry, Department, ProvenanceRecord, Role, Sensitivity
from app.rag.context_builder import SourceRef
from app.rag.generation_service import AnswerStatus
from app.retrieval.retrieval_service import DeniedCandidate
from tests.conftest import TEST_QDRANT_COLLECTION, make_document_with_chunks, make_user

SALARY_TEXT = (
    "Executive Compensation Policy. Executive compensation ranges from "
    "$400,000 to $1,200,000 base salary depending on level and tenure."
)
REMOTE_WORK_TEXT = "Remote Work Policy. Employees may work remotely up to 3 days per week."


@pytest.fixture(autouse=True)
def _cleanup_llm_override():
    yield
    from app.main import app
    app.dependency_overrides.pop(get_llm, None)


def _source(label="S1", chunk_id="c1", document_id="d1", title="Remote Work Policy", score=0.9):
    return SourceRef(label=label, chunk_id=chunk_id, document_id=document_id, document_title=title, score=score)


def _denied(chunk_id="c2", document_id="d2", score=0.95, reason="Role 'intern' is limited to 'public' in department 'hr'; document is 'restricted'"):
    return DeniedCandidate(chunk_id=chunk_id, document_id=document_id, score=score, reason=reason)


class TestExplainUnit:
    """Pure unit tests -- no DB, no HTTP. Hand-built SourceRef/DeniedCandidate objects."""

    def test_answered_with_no_denials(self):
        exp = explain(AnswerStatus.ANSWERED, [_source()], [])
        assert "Answered using 1 authorized document" in exp.overall_summary
        assert "excluded" not in exp.overall_summary
        assert len(exp.used_sources) == 1
        assert len(exp.denied_sources) == 0
        assert "Remote Work Policy" in exp.used_sources[0].summary

    def test_answered_with_additional_denials(self):
        """Answered from authorized sources, but other relevant docs existed and were denied -- both should be reflected."""
        exp = explain(AnswerStatus.ANSWERED, [_source()], [_denied()])
        assert "Answered using 1 authorized document" in exp.overall_summary
        assert "1 additional relevant document" in exp.overall_summary
        assert len(exp.denied_sources) == 1

    def test_refused_no_context_with_denials(self):
        """The flagship case: nothing authorized, but something relevant existed and was denied -- explanation must say so."""
        exp = explain(AnswerStatus.REFUSED_NO_CONTEXT, [], [_denied()])
        assert "Refused: no authorized documents were found" in exp.overall_summary
        assert "1 document(s) relevant to your query exist but you are not authorized" in exp.overall_summary
        assert len(exp.denied_sources) == 1
        assert "intern" in exp.denied_sources[0].detail

    def test_refused_no_context_with_no_matches_at_all(self):
        """Nothing relevant existed at all -- different, more honest message than 'you're not authorized'."""
        exp = explain(AnswerStatus.REFUSED_NO_CONTEXT, [], [])
        assert "no documents relevant to your query were found in the system at all" in exp.overall_summary
        assert exp.denied_sources == []

    def test_refused_by_model(self):
        exp = explain(AnswerStatus.REFUSED_BY_MODEL, [_source()], [])
        assert "AI model determined" in exp.overall_summary
        assert "refused rather than guess" in exp.overall_summary

    def test_llm_unavailable(self):
        exp = explain(AnswerStatus.LLM_UNAVAILABLE, [_source()], [])
        assert "backend was unreachable" in exp.overall_summary
        assert "1 authorized document(s) were found" in exp.overall_summary

    def test_denied_source_detail_quotes_real_policy_reason_verbatim(self):
        """
        Critical: the explanation must use the REAL PolicyDecision.reason
        text, not a generic/invented message -- this is the whole point
        of the deterministic, non-LLM design (Sub-phase 11.1's
        RECOMMENDED CHANGE).
        """
        specific_reason = "Role 'finance_analyst' is limited to 'public' in department 'engineering'; document is 'confidential'"
        exp = explain(AnswerStatus.REFUSED_NO_CONTEXT, [], [_denied(reason=specific_reason)])
        assert specific_reason in exp.denied_sources[0].detail


class TestExplainEndpointIntegration:
    def test_requires_authentication(self, client):
        import uuid
        resp = client.get(f"/chat/{uuid.uuid4()}/explain")
        assert resp.status_code == 401

    def test_unknown_request_id_returns_404(self, client, db_session, login):
        import uuid
        make_user(db_session, "expl1@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)
        headers = login("expl1@vaultmind.test")

        resp = client.get(f"/chat/{uuid.uuid4()}/explain", headers=headers)
        assert resp.status_code == 404

    def test_requester_can_view_own_explanation(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        make_user(db_session, "expl2@vaultmind.test", Role.HR_MANAGER, Department.HR)
        headers = login("expl2@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        from app.main import app
        app.dependency_overrides[get_llm] = lambda: fake_llm

        chat_resp = client.post("/chat", headers=headers, json={"query": "can employees work remotely?"})
        request_id = chat_resp.json()["provenance"]["request_id"]

        resp = client.get(f"/chat/{request_id}/explain", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        assert "Answered using" in body["overall_summary"]
        assert len(body["used_sources"]) >= 1

    def test_different_user_cannot_view_explanation(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        """The critical negative case: user B cannot see user A's explanation, even for an ANSWERED (not just refused) request."""
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        make_user(db_session, "expl.intern@vaultmind.test", Role.INTERN, Department.ENGINEERING)
        make_user(db_session, "expl.other@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)

        intern_headers = login("expl.intern@vaultmind.test")
        other_headers = login("expl.other@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        from app.main import app
        app.dependency_overrides[get_llm] = lambda: fake_llm

        chat_resp = client.post(
            "/chat", headers=intern_headers, json={"query": "what is the executive salary range?"}
        )
        request_id = chat_resp.json()["provenance"]["request_id"]

        resp = client.get(f"/chat/{request_id}/explain", headers=other_headers)
        assert resp.status_code == 404  # not 403 -- see anti-enumeration note in 11.2

    def test_admin_can_view_any_users_explanation(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        make_user(db_session, "expl.intern2@vaultmind.test", Role.INTERN, Department.ENGINEERING)
        make_user(db_session, "expl.admin@vaultmind.test", Role.ADMIN, Department.ADMIN)

        intern_headers = login("expl.intern2@vaultmind.test")
        admin_headers = login("expl.admin@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        from app.main import app
        app.dependency_overrides[get_llm] = lambda: fake_llm

        chat_resp = client.post(
            "/chat", headers=intern_headers, json={"query": "what is the executive salary range?"}
        )
        request_id = chat_resp.json()["provenance"]["request_id"]

        resp = client.get(f"/chat/{request_id}/explain", headers=admin_headers)
        assert resp.status_code == 200
        assert "not authorized" in resp.json()["overall_summary"]

    def test_denial_explanation_reveals_reason_but_never_document_content(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        """The explanation should reveal WHY (policy reason), never the restricted content itself."""
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        make_user(db_session, "expl.intern3@vaultmind.test", Role.INTERN, Department.ENGINEERING)
        headers = login("expl.intern3@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        from app.main import app
        app.dependency_overrides[get_llm] = lambda: fake_llm

        chat_resp = client.post(
            "/chat", headers=headers, json={"query": "what is the executive salary range?"}
        )
        request_id = chat_resp.json()["provenance"]["request_id"]

        resp = client.get(f"/chat/{request_id}/explain", headers=headers)
        body_text = resp.text

        assert "not authorized" in body_text.lower() or "restricted" in body_text.lower()
        # THE actual salary figures must never appear, even in an explanation
        assert "400,000" not in body_text
        assert "1,200,000" not in body_text


class TestRequestIdCorrelation:
    def test_same_request_id_links_provenance_audit_and_explanation(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        """
        Confirms the Sub-phase 11.2 refactor actually achieved its goal:
        ONE request_id, generated once in generate_answer(), correctly
        correlates the ProvenanceRecord, the AuditLogEntry rows, and the
        explanation for a single chat interaction.
        """
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        make_user(db_session, "correlate1@vaultmind.test", Role.INTERN, Department.ENGINEERING)
        headers = login("correlate1@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        from app.main import app
        app.dependency_overrides[get_llm] = lambda: fake_llm

        chat_resp = client.post(
            "/chat", headers=headers, json={"query": "what is the executive salary range?"}
        )
        body = chat_resp.json()
        request_id = body["provenance"]["request_id"]

        # 1. ProvenanceRecord exists with this exact request_id
        import uuid as uuid_module
        prov = db_session.query(ProvenanceRecord).filter(
            ProvenanceRecord.request_id == uuid_module.UUID(request_id)
        ).first()
        assert prov is not None
        assert prov.record_hash == body["provenance"]["record_hash"]

        # 2. At least one AuditLogEntry (the RETRIEVAL_DENIED one) shares the same request_id
        audit_entries = db_session.query(AuditLogEntry).filter(
            AuditLogEntry.request_id == uuid_module.UUID(request_id)
        ).all()
        assert len(audit_entries) >= 1
        assert any(e.event_type == AuditEventType.RETRIEVAL_DENIED for e in audit_entries)

        # 3. The explanation persisted on the ProvenanceRecord matches what the endpoint serves
        explain_resp = client.get(f"/chat/{request_id}/explain", headers=headers)
        persisted_explanation = json.loads(prov.explanation_json)
        assert explain_resp.json()["overall_summary"] == persisted_explanation["overall_summary"]