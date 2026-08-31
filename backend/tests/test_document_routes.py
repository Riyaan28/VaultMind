"""
Integration tests for /documents/upload and /documents -- real HTTP,
real auth, real (SQLite-backed) persistence.
"""

import hashlib

from app.models.db_models import Department, Role
from tests.conftest import make_user


SAMPLE_TEXT = (
    b"VaultMind Expense Policy\n\n"
    b"Employees may expense meals up to $75/day while traveling for business. "
    b"All receipts over $25 require itemization. Alcohol is not reimbursable."
)


def _upload(client, headers, filename="expense_policy.txt", content=SAMPLE_TEXT,
            title="Expense Policy", department="finance", sensitivity="internal",
            allowed_user_ids=""):
    return client.post(
        "/documents/upload",
        headers=headers,
        files={"file": (filename, content, "text/plain")},
        data={
            "title": title,
            "department": department,
            "sensitivity": sensitivity,
            "allowed_user_ids": allowed_user_ids,
        },
    )


class TestUploadDocument:
    def test_admin_can_upload(self, client, db_session, login):
        make_user(db_session, "admin1@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin1@vaultmind.test")

        resp = _upload(client, headers)
        assert resp.status_code == 201, resp.text
        body = resp.json()

        assert body["title"] == "Expense Policy"
        assert body["department"] == "finance"
        assert body["sensitivity"] == "internal"
        assert body["chunk_count"] >= 1
        assert body["content_hash"] == hashlib.sha256(SAMPLE_TEXT).hexdigest()

    def test_non_admin_cannot_upload(self, client, db_session, login):
        make_user(db_session, "finance1@vaultmind.test", Role.FINANCE_ANALYST, Department.FINANCE)
        headers = login("finance1@vaultmind.test")

        resp = _upload(client, headers)
        assert resp.status_code == 403

    def test_unauthenticated_cannot_upload(self, client):
        resp = client.post(
            "/documents/upload",
            files={"file": ("x.txt", b"content", "text/plain")},
            data={"title": "x", "department": "finance", "sensitivity": "internal"},
        )
        assert resp.status_code == 401

    def test_rejects_unsupported_file_type(self, client, db_session, login):
        make_user(db_session, "admin2@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin2@vaultmind.test")

        resp = _upload(client, headers, filename="policy.docx", content=b"irrelevant")
        assert resp.status_code == 400

    def test_rejects_empty_file(self, client, db_session, login):
        make_user(db_session, "admin3@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin3@vaultmind.test")

        resp = _upload(client, headers, filename="empty.txt", content=b"   ")
        assert resp.status_code == 422

    def test_rejects_invalid_department(self, client, db_session, login):
        make_user(db_session, "admin4@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin4@vaultmind.test")

        resp = _upload(client, headers, department="not_a_real_department")
        assert resp.status_code == 422  # FastAPI/Pydantic enum validation

    def test_rejects_malformed_allowed_user_ids(self, client, db_session, login):
        make_user(db_session, "admin5@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin5@vaultmind.test")

        resp = _upload(client, headers, allowed_user_ids="not-a-uuid, also-not-one")
        assert resp.status_code == 400

    def test_upload_persists_correct_chunk_count(self, client, db_session, login):
        make_user(db_session, "admin6@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin6@vaultmind.test")

        long_text = (b"Policy detail sentence. " * 300)  # forces multiple chunks under default config
        resp = _upload(client, headers, filename="long_policy.txt", content=long_text)
        assert resp.status_code == 201
        assert resp.json()["chunk_count"] > 1


class TestListDocuments:
    def test_admin_can_list(self, client, db_session, login):
        make_user(db_session, "admin7@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin7@vaultmind.test")
        _upload(client, headers, filename="doc_a.txt")

        resp = client.get("/documents", headers=headers)
        assert resp.status_code == 200
        docs = resp.json()
        assert len(docs) == 1
        assert docs[0]["title"] == "Expense Policy"
        assert docs[0]["chunk_count"] >= 1
        # metadata listing must never include chunk text
        assert "text" not in docs[0]

    def test_non_admin_cannot_list(self, client, db_session, login):
        make_user(db_session, "eng1@vaultmind.test", Role.ENGINEER, Department.ENGINEERING)
        headers = login("eng1@vaultmind.test")

        resp = client.get("/documents", headers=headers)
        assert resp.status_code == 403

    def test_list_reflects_multiple_uploads(self, client, db_session, login):
        make_user(db_session, "admin8@vaultmind.test", Role.ADMIN, Department.ADMIN)
        headers = login("admin8@vaultmind.test")
        _upload(client, headers, filename="doc1.txt", title="Doc 1")
        _upload(client, headers, filename="doc2.txt", title="Doc 2")

        resp = client.get("/documents", headers=headers)
        titles = {d["title"] for d in resp.json()}
        assert titles == {"Doc 1", "Doc 2"}