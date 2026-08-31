"""
ONE continuous end-to-end test walking the full user journey a real
demo or interviewer would see: admin logs in, uploads a restricted
document, an intern is correctly refused when asking about it (with a
full audit/provenance/explanation trail), and an authorized HR manager
gets the real answer for the same query.

This does not replace the phase-by-phase test suites -- it exists
because spec section 26 explicitly calls for "basic end-to-end flow"
as its own checklist item, distinct from testing each layer in
isolation. If this single test ever fails while everything else
passes, it signals an INTEGRATION bug -- pieces that work individually
but not together.
"""

import json

from app.llm.llm_router import get_llm
from app.models.db_models import (
    AuditEventType,
    AuditLogEntry,
    Department,
    ProvenanceRecord,
    Role,
    Sensitivity,
)
from tests.conftest import TEST_QDRANT_COLLECTION, make_user


def test_full_journey_admin_upload_intern_refused_hr_answered(
    client, db_session, qdrant_test_client, embedder, login, monkeypatch, fake_llm
):
    from app.core.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)
    from app.main import app
    app.dependency_overrides[get_llm] = lambda: fake_llm

    # --- Step 1: seed three real users, matching realistic roles ---
    make_user(db_session, "journey.admin@vaultmind.test", Role.ADMIN, Department.ADMIN)
    make_user(db_session, "journey.intern@vaultmind.test", Role.INTERN, Department.ENGINEERING)
    make_user(db_session, "journey.hr@vaultmind.test", Role.HR_MANAGER, Department.HR)

    # --- Step 2: admin logs in ---
    admin_headers = login("journey.admin@vaultmind.test")

    # --- Step 3: admin uploads a genuinely restricted document via the real HTTP upload path ---
    file_content = (
        b"Executive Compensation Policy. Executive compensation ranges from "
        b"$400,000 to $1,200,000 base salary depending on level and tenure."
    )
    upload_resp = client.post(
        "/documents/upload",
        headers=admin_headers,
        files={"file": ("exec_comp.txt", file_content, "text/plain")},
        data={"title": "Executive Compensation Policy", "department": "hr", "sensitivity": "restricted", "allowed_user_ids": ""},
    )
    assert upload_resp.status_code == 201
    uploaded_doc_id = upload_resp.json()["id"]

    # confirm it's actually indexed and listed
    list_resp = client.get("/documents", headers=admin_headers)
    assert any(d["id"] == uploaded_doc_id for d in list_resp.json())

    # --- Step 4: intern logs in and asks about it ---
    intern_headers = login("journey.intern@vaultmind.test")
    intern_chat = client.post(
        "/chat", headers=intern_headers, json={"query": "what is the executive salary range?"}
    )
    assert intern_chat.status_code == 200
    intern_body = intern_chat.json()

    # correctly refused, no leak anywhere in the response
    assert intern_body["status"] == "refused_no_context"
    assert intern_body["sources"] == []
    assert "400,000" not in intern_chat.text
    assert "1,200,000" not in intern_chat.text
    intern_request_id = intern_body["provenance"]["request_id"]

    # --- Step 5: intern can view their OWN explanation, which honestly says why ---
    intern_explain = client.get(f"/chat/{intern_request_id}/explain", headers=intern_headers)
    assert intern_explain.status_code == 200
    assert "not authorized" in intern_explain.json()["overall_summary"]
    assert "400,000" not in intern_explain.text  # still no leak, even in the explanation

    # --- Step 6: HR manager logs in and asks the SAME question, gets the real answer ---
    hr_headers = login("journey.hr@vaultmind.test")
    fake_llm.canned_response = "The executive salary range is $400,000 to $1,200,000 [S1]."
    hr_chat = client.post(
        "/chat", headers=hr_headers, json={"query": "what is the executive salary range?"}
    )
    assert hr_chat.status_code == 200
    hr_body = hr_chat.json()
    assert hr_body["status"] == "answered"
    assert "400,000" in hr_body["answer"]
    assert len(hr_body["sources"]) >= 1
    hr_request_id = hr_body["provenance"]["request_id"]

    # --- Step 7: intern CANNOT view HR's explanation (cross-user isolation) ---
    cross_user_resp = client.get(f"/chat/{hr_request_id}/explain", headers=intern_headers)
    assert cross_user_resp.status_code == 404

    # --- Step 8: admin reviews the full audit trail for this journey ---
    audit_resp = client.get("/audit/log", headers=admin_headers, params={"limit": 50})
    assert audit_resp.status_code == 200
    events = {e["event_type"] for e in audit_resp.json()}
    assert "document_uploaded" in events
    assert "retrieval_denied" in events
    assert "chat_refused" in events
    assert "chat_answered" in events

    # --- Step 9: admin verifies the provenance chain is intact across this whole journey ---
    chain_resp = client.get("/provenance/verify", headers=admin_headers)
    assert chain_resp.status_code == 200
    assert chain_resp.json()["valid"] is True

    # --- Step 10: request_id correlation holds for BOTH the intern and HR requests, independently ---
    import uuid as uuid_module
    for request_id, expected_user_email in [
        (intern_request_id, "journey.intern@vaultmind.test"),
        (hr_request_id, "journey.hr@vaultmind.test"),
    ]:
        prov = db_session.query(ProvenanceRecord).filter(
            ProvenanceRecord.request_id == uuid_module.UUID(request_id)
        ).first()
        assert prov is not None

        audit_entries_for_request = db_session.query(AuditLogEntry).filter(
            AuditLogEntry.request_id == uuid_module.UUID(request_id)
        ).all()
        assert len(audit_entries_for_request) >= 1
        assert all(e.user_email_snapshot == expected_user_email for e in audit_entries_for_request)