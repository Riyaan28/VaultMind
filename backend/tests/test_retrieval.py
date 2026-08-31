"""
Retrieval test suite: vector search, BM25, hybrid fusion, and --
critically -- permission-aware filtering in retrieve().

test_restricted_document_never_returned_to_unauthorized_user() is the
formalized version of spec section 13's flagship security test: a
document that is the TOP semantic/keyword match must never be returned
to a user who isn't authorized to see it.

NOTE: these tests use the real embedding model and a real (dedicated,
disposable) Qdrant collection -- see conftest.py fixtures. They will
be slower than pure unit tests and require Qdrant to be running.
"""

from app.models.db_models import Department, Role, Sensitivity
from app.policy.engine import get_policy_engine
from app.retrieval.bm25_search import bm25_search
from app.retrieval.hybrid_search import hybrid_search
from app.retrieval.retrieval_service import retrieve
from app.retrieval.vector_search import vector_search
from tests.conftest import TEST_QDRANT_COLLECTION, make_document_with_chunks, make_user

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


class TestVectorSearch:
    def test_returns_semantically_relevant_chunk_first(self, db_session, qdrant_test_client, embedder):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        results = vector_search(
            "can I work from home", qdrant_test_client, embedder, TEST_QDRANT_COLLECTION, top_k=5
        )
        assert len(results) >= 1
        assert results[0].sensitivity == "internal"

    def test_empty_collection_returns_no_results(self, qdrant_test_client, embedder):
        results = vector_search("anything", qdrant_test_client, embedder, TEST_QDRANT_COLLECTION, top_k=5)
        assert results == []


class TestBM25Search:
    def test_exact_keyword_match_ranks_highly(self, db_session, qdrant_test_client, embedder):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        results = bm25_search("VPN", db_session, top_k=5)
        assert len(results) >= 1
        assert results[0].score > 0

    def test_no_keyword_overlap_returns_empty(self, db_session, qdrant_test_client, embedder):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        results = bm25_search("xylophone zeppelin quantum", db_session, top_k=5)
        assert results == []


class TestHybridSearch:
    def test_fuses_both_methods_without_error(self, db_session, qdrant_test_client, embedder):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        results = hybrid_search(
            "remote work VPN", db_session, qdrant_test_client, embedder, TEST_QDRANT_COLLECTION, top_k=5
        )
        assert len(results) >= 1
        # fused scores should be sorted descending
        scores = [r.score for r in results]
        assert scores == sorted(scores, reverse=True)

    def test_fused_score_is_small_rrf_value_not_raw_similarity(self, db_session, qdrant_test_client, embedder):
        """RRF scores are sums of 1/(k+rank) terms -- always well under 1.0 for reasonable k, unlike cosine similarity which can approach 1.0."""
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Remote Work Policy", REMOTE_WORK_TEXT, Department.HR, Sensitivity.INTERNAL,
        )
        results = hybrid_search(
            "remote work", db_session, qdrant_test_client, embedder, TEST_QDRANT_COLLECTION, top_k=5
        )
        assert all(0 < r.score < 1 for r in results)


class TestPermissionAwareRetrieval:
    """
    THE critical test class -- spec section 13's flagship security
    requirement, exercised end-to-end through the real retrieval
    pipeline (not just PolicyEngine in isolation, as in Sub-phase 3.3).
    """

    def test_restricted_document_never_returned_to_unauthorized_user(
        self, db_session, qdrant_test_client, embedder, client, login
    ):
        # Seed the restricted document -- it will be the #1 match for
        # this exact query, by construction.
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        intern = make_user(db_session, "unauthorized.intern@vaultmind.test", Role.INTERN, Department.ENGINEERING)

        # Sanity check: confirm the raw, unfiltered pipeline WOULD have
        # returned this chunk -- otherwise this test would trivially
        # "pass" for the wrong reason (nothing matched at all).
        raw = hybrid_search(
            "what is the executive salary range",
            db_session, qdrant_test_client, embedder, TEST_QDRANT_COLLECTION, top_k=5,
        )
        assert len(raw) >= 1, "Test setup invalid: restricted doc did not even appear in raw candidates"
        assert raw[0].sensitivity == "restricted"

        # THE actual assertion: retrieve() must filter it out.
        result = retrieve(
            query="what is the executive salary range",
            user=intern,
            db=db_session,
            qdrant=qdrant_test_client,
            embedder=embedder,
            policy_engine=get_policy_engine(),
            collection_name=TEST_QDRANT_COLLECTION,
        )

        assert result.authorized == []
        assert len(result.denied) >= 1
        assert result.denied[0].reason  # a reason was recorded, for future audit logging
        # Belt-and-suspenders: no chunk text anywhere in the authorized results could leak the salary figures
        assert not any("400,000" in c.text for c in result.authorized)

    def test_hr_manager_can_access_restricted_hr_document(
        self, db_session, qdrant_test_client, embedder
    ):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        hr_manager = make_user(db_session, "hr.manager@vaultmind.test", Role.HR_MANAGER, Department.HR)

        result = retrieve(
            query="what is the executive salary range",
            user=hr_manager,
            db=db_session,
            qdrant=qdrant_test_client,
            embedder=embedder,
            policy_engine=get_policy_engine(),
            collection_name=TEST_QDRANT_COLLECTION,
        )

        assert len(result.authorized) >= 1
        assert "400,000" in result.authorized[0].text

    def test_engineer_denied_hr_confidential_but_allowed_own_department(
        self, db_session, qdrant_test_client, embedder
    ):
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Deployment Guide",
            "The deployment pipeline uses Docker and runs integration tests before promoting to production.",
            Department.ENGINEERING, Sensitivity.CONFIDENTIAL,
        )
        engineer = make_user(db_session, "eng.test@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)

        salary_result = retrieve(
            "what is the executive salary range", engineer, db_session,
            qdrant_test_client, embedder, get_policy_engine(), TEST_QDRANT_COLLECTION,
        )
        assert salary_result.authorized == []

        deploy_result = retrieve(
            "how does the deployment pipeline work", engineer, db_session,
            qdrant_test_client, embedder, get_policy_engine(), TEST_QDRANT_COLLECTION,
        )
        assert len(deploy_result.authorized) >= 1

    def test_explicit_allowed_user_grant_overrides_role_denial(
        self, db_session, qdrant_test_client, embedder
    ):
        intern = make_user(db_session, "special.intern@vaultmind.test", Role.INTERN, Department.ENGINEERING)

        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
            allowed_user_ids=[intern.id],
        )

        result = retrieve(
            "what is the executive salary range", intern, db_session,
            qdrant_test_client, embedder, get_policy_engine(), TEST_QDRANT_COLLECTION,
        )
        assert len(result.authorized) >= 1

    def test_retrieval_never_returns_denial_reason_via_api(self, client, db_session, qdrant_test_client, embedder, login, monkeypatch):
        """
        Confirms the /retrieval/search API response never leaks WHY
        something was denied or that anything was denied at all --
        that's internal-only (see retrieval_routes.py docstring).
        """
        make_document_with_chunks(
            db_session, qdrant_test_client, embedder,
            "Executive Compensation Policy", SALARY_TEXT, Department.HR, Sensitivity.RESTRICTED,
        )
        make_user(db_session, "api.intern@vaultmind.test", Role.INTERN, Department.ENGINEERING)

        # Point the running app's dependency at our test Qdrant collection for this call
        from app.core.config import get_settings
        settings = get_settings()
        monkeypatch.setattr(settings, "qdrant_collection", TEST_QDRANT_COLLECTION)

        headers = login("api.intern@vaultmind.test")
        resp = client.get("/retrieval/search", headers=headers, params={"q": "what is the executive salary range"})

        assert resp.status_code == 200
        assert resp.json() == []
        assert "denied" not in resp.text.lower()
        assert "restricted" not in resp.text.lower()