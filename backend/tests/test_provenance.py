"""
Provenance tests: hash-chain correctness, tamper detection (the
centerpiece -- covers both the original bug class you found and fixed
in Sub-phase 9.1, and the chain-hash-level tamper case), and full
/chat + /provenance/verify integration.
"""

import pytest
import uuid

from app.llm.llm_router import get_llm
from app.models.db_models import Department, ProvenanceRecord, Role, Sensitivity
from app.provenance.hashing import sha256_hex
from app.provenance.provenance_service import record_provenance, verify_chain, verify_record
from app.rag.generation_service import AnswerStatus
from tests.conftest import TEST_QDRANT_COLLECTION, make_document_with_chunks, make_user


@pytest.fixture(autouse=True)
def _cleanup_llm_override():
    yield
    from app.main import app
    app.dependency_overrides.pop(get_llm, None)


class TestRecordProvenance:
    def test_first_record_has_no_previous_hash(self, db_session):
        user = make_user(db_session, "prov1@vaultmind.test", Role.HR_MANAGER, Department.HR)
        record = record_provenance(
            db_session, user, "test query", "test answer", "answered", "test-model", []
        )
        assert record.previous_record_hash is None
        assert record.record_hash

    def test_second_record_chains_to_first(self, db_session):
        user = make_user(db_session, "prov2@vaultmind.test", Role.HR_MANAGER, Department.HR)
        r1 = record_provenance(db_session, user, "q1", "a1", "answered", "m", [])
        r2 = record_provenance(db_session, user, "q2", "a2", "answered", "m", [])
        assert r2.previous_record_hash == r1.record_hash

    def test_query_and_answer_hashes_match_their_text(self, db_session):
        user = make_user(db_session, "prov3@vaultmind.test", Role.HR_MANAGER, Department.HR)
        record = record_provenance(db_session, user, "hello world", "goodbye world", "answered", "m", [])
        assert record.query_hash == sha256_hex("hello world")
        assert record.answer_hash == sha256_hex("goodbye world")

    def test_refusal_is_recorded_like_any_other_answer(self, db_session):
        user = make_user(db_session, "prov4@vaultmind.test", Role.INTERN, Department.ENGINEERING)
        record = record_provenance(
            db_session, user, "restricted query", "I don't have sufficient authorized information.",
            "refused_no_context", None, [],
        )
        assert record.answer_status == "refused_no_context"
        assert record.model_used is None
        assert record.record_hash


class TestVerifyRecord:
    def test_untampered_record_verifies_true(self, db_session):
        user = make_user(db_session, "prov5@vaultmind.test", Role.HR_MANAGER, Department.HR)
        record = record_provenance(db_session, user, "q", "a", "answered", "m", [])
        assert verify_record(db_session, record) is True

    def test_tampering_with_answer_text_directly_is_detected(self, db_session):
        """
        The exact scenario that exposed the original bug: editing
        answer_text without touching answer_hash. Must be caught.
        """
        user = make_user(db_session, "prov6@vaultmind.test", Role.HR_MANAGER, Department.HR)
        record = record_provenance(db_session, user, "q", "original answer", "answered", "m", [])

        record.answer_text = "TAMPERED ANSWER"
        db_session.commit()
        db_session.refresh(record)

        assert verify_record(db_session, record) is False

    def test_tampering_with_query_text_directly_is_detected(self, db_session):
        user = make_user(db_session, "prov7@vaultmind.test", Role.HR_MANAGER, Department.HR)
        record = record_provenance(db_session, user, "original query", "a", "answered", "m", [])

        record.query_text = "TAMPERED QUERY"
        db_session.commit()
        db_session.refresh(record)

        assert verify_record(db_session, record) is False

    def test_tampering_with_answer_text_AND_its_stored_hash_together_still_detected(self, db_session):
        """
        A more sophisticated tamper: edit answer_text AND answer_hash
        so they're self-consistent, but record_hash (computed at write
        time from the ORIGINAL answer_hash) no longer matches. This is
        the case your two-step verify_record() implementation catches
        at the chain-hash level even though the field-level check passes.
        """
        user = make_user(db_session, "prov8@vaultmind.test", Role.HR_MANAGER, Department.HR)
        record = record_provenance(db_session, user, "q", "original answer", "answered", "m", [])

        fake_text = "TAMPERED but internally consistent"
        record.answer_text = fake_text
        record.answer_hash = sha256_hex(fake_text)  # attacker updates the hash to match
        db_session.commit()
        db_session.refresh(record)

        # Field-level check (query/answer hash vs text) now passes...
        assert sha256_hex(record.answer_text) == record.answer_hash
        # ...but the chain-level record_hash was computed from the
        # ORIGINAL answer_hash, so it no longer matches.
        assert verify_record(db_session, record) is False

    def test_tampering_with_record_hash_itself_is_detected(self, db_session):
        user = make_user(db_session, "prov9@vaultmind.test", Role.HR_MANAGER, Department.HR)
        record = record_provenance(db_session, user, "q", "a", "answered", "m", [])

        record.record_hash = "0" * 64
        db_session.commit()
        db_session.refresh(record)

        assert verify_record(db_session, record) is False


class TestVerifyChain:
    def test_empty_chain_is_valid(self, db_session):
        valid, broken_at = verify_chain(db_session)
        assert valid is True
        assert broken_at is None

    def test_untampered_multi_record_chain_is_valid(self, db_session):
        user = make_user(db_session, "prov10@vaultmind.test", Role.HR_MANAGER, Department.HR)
        record_provenance(db_session, user, "q1", "a1", "answered", "m", [])
        record_provenance(db_session, user, "q2", "a2", "answered", "m", [])
        record_provenance(db_session, user, "q3", "a3", "refused_no_context", None, [])

        valid, broken_at = verify_chain(db_session)
        assert valid is True
        assert broken_at is None

    def test_tampering_with_early_record_breaks_chain_verification(self, db_session):
        user = make_user(db_session, "prov11@vaultmind.test", Role.HR_MANAGER, Department.HR)
        r1 = record_provenance(db_session, user, "q1", "a1", "answered", "m", [])
        record_provenance(db_session, user, "q2", "a2", "answered", "m", [])
        record_provenance(db_session, user, "q3", "a3", "answered", "m", [])

        r1_db = db_session.query(ProvenanceRecord).filter(ProvenanceRecord.id == r1.id).first()
        r1_db.answer_text = "TAMPERED"
        db_session.commit()

        valid, broken_at = verify_chain(db_session)
        assert valid is False
        assert broken_at == str(r1.request_id)

    def test_broken_previous_hash_link_is_detected(self, db_session):
        """Simulates a record whose previous_record_hash was rewritten to point somewhere it shouldn't -- chain-linkage tampering, distinct from content tampering."""
        user = make_user(db_session, "prov12@vaultmind.test", Role.HR_MANAGER, Department.HR)
        record_provenance(db_session, user, "q1", "a1", "answered", "m", [])
        r2 = record_provenance(db_session, user, "q2", "a2", "answered", "m", [])

        r2_db = db_session.query(ProvenanceRecord).filter(ProvenanceRecord.id == r2.id).first()
        r2_db.previous_record_hash = "f" * 64  # forged link
        db_session.commit()

        valid, broken_at = verify_chain(db_session)
        assert valid is False


class TestChatIncludesProvenance:
    def test_answered_response_includes_provenance(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", "Employees may work remotely 3 days/week. VPN required.",
            Department.HR, Sensitivity.INTERNAL,
        )
        make_user(db_session, "chatprov1@vaultmind.test", Role.HR_MANAGER, Department.HR)
        headers = login("chatprov1@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        from app.main import app
        app.dependency_overrides[get_llm] = lambda: fake_llm

        resp = client.post("/chat", headers=headers, json={"query": "can employees work remotely?"})
        body = resp.json()

        assert "provenance" in body
        assert body["provenance"]["record_hash"]
        assert body["provenance"]["query_hash"] == sha256_hex("can employees work remotely?")

    def test_refused_response_still_includes_provenance(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        make_user(db_session, "chatprov2@vaultmind.test", Role.INTERN, Department.ENGINEERING)
        headers = login("chatprov2@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        from app.main import app
        app.dependency_overrides[get_llm] = lambda: fake_llm

        resp = client.post("/chat", headers=headers, json={"query": "irrelevant nonsense query"})
        body = resp.json()

        assert body["status"] == AnswerStatus.REFUSED_NO_CONTEXT.value
        assert "provenance" in body
        assert body["provenance"]["record_hash"]
        assert body["provenance"]["source_count"] == 0

    def test_sequential_chat_requests_chain_correctly(
        self, client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
    ):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", "Employees may work remotely 3 days/week.",
            Department.HR, Sensitivity.INTERNAL,
        )
        make_user(db_session, "chatprov3@vaultmind.test", Role.HR_MANAGER, Department.HR)
        headers = login("chatprov3@vaultmind.test")

        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
        from app.main import app
        app.dependency_overrides[get_llm] = lambda: fake_llm

        resp1 = client.post("/chat", headers=headers, json={"query": "can employees work remotely?"})
        resp2 = client.post("/chat", headers=headers, json={"query": "can employees work remotely?"})

        hash1 = resp1.json()["provenance"]["record_hash"]
        prev2 = resp2.json()["provenance"]["previous_record_hash"]
        assert prev2 == hash1


class TestProvenanceVerifyEndpoint:
    def test_requires_authentication(self, client):
        resp = client.get("/provenance/verify")
        assert resp.status_code == 401

    def test_non_admin_forbidden(self, client, db_session, login):
        make_user(db_session, "chatprov4@vaultmind.test", Role.HR_MANAGER, Department.HR)
        headers = login("chatprov4@vaultmind.test")
        resp = client.get("/provenance/verify", headers=headers)
        assert resp.status_code == 403

    def test_admin_gets_valid_chain_report(self, client, db_session, login):
        make_user(db_session, "admin.prov@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin.prov@vaultmind.test")

        record_provenance(db_session, db_session.query.__self__, "q", "a", "answered", "m", []) \
            if False else None  # placeholder no-op to keep structure explicit; real record below
        user_for_record = make_user(db_session, "another.user@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)
        record_provenance(db_session, user_for_record, "q", "a", "answered", "m", [])

        resp = client.get("/provenance/verify", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["valid"] is True
        assert body["total_records"] >= 1

    def test_admin_detects_tampering_end_to_end(self, client, db_session, login):
        make_user(db_session, "admin.prov2@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin.prov2@vaultmind.test")
        user_for_record = make_user(db_session, "tamper.target@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)

        record = record_provenance(db_session, user_for_record, "q", "original", "answered", "m", [])
        record.answer_text = "TAMPERED VIA DIRECT DB EDIT"
        db_session.commit()

        resp = client.get("/provenance/verify", headers=headers)
        body = resp.json()
        assert body["valid"] is False
        assert body["first_broken_request_id"] == str(record.request_id)