"""Seed the fictional VaultMind demo users and company documents.

Run inside the backend container after the stack is up:
    python /app/seed_demo.py

The operation is idempotent by email and source filename. All content is
synthetic and safe for local demonstrations.
"""

from __future__ import annotations

import hashlib
import sys
import uuid
from pathlib import Path

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password, verify_password
from app.ingestion.chunking import chunk_text
from app.models.db_models import Chunk, Department, Document, Role, Sensitivity, User
from app.retrieval.embeddings import get_embedder
from app.retrieval.indexing import index_document
from app.retrieval.qdrant_store import ensure_collection, get_qdrant_client
from app.core.config import get_settings


DEMO_USERS = [
    ("admin@vaultmind.demo", "System Admin", "AdminDemo123!", Role.ADMIN, Department.ADMIN),
    ("hr.manager@vaultmind.demo", "Priya Nair", "HrManager123!", Role.HR_MANAGER, Department.HR),
    ("finance.analyst@vaultmind.demo", "Daniel Cho", "FinanceDemo123!", Role.FINANCE_ANALYST, Department.FINANCE),
    ("engineer@vaultmind.demo", "Sara Kim", "EngineerDemo123!", Role.ENGINEER, Department.ENGINEERING),
    ("legal.counsel@vaultmind.demo", "Jordan Lee", "LegalDemo123!", Role.ENGINEER, Department.LEGAL),
    ("intern@vaultmind.demo", "Alex Rivera", "InternDemo123!", Role.INTERN, Department.ENGINEERING),
]


def _load_documents() -> list[tuple[str, str, Department, Sensitivity]]:
    root = Path("/sample_data")
    if not root.is_dir():
        raise RuntimeError("Expected synthetic documents at /sample_data")

    metadata = {
        "hr_employee_handbook.md": ("Employee Handbook", Department.HR, Sensitivity.PUBLIC),
        "hr_leave_policy.md": ("Leave and Time-Off Policy", Department.HR, Sensitivity.INTERNAL),
        "hr_compensation_policy.md": ("Compensation Policy", Department.HR, Sensitivity.RESTRICTED),
        "hr_remote_work_policy.md": ("Remote Work Policy", Department.HR, Sensitivity.INTERNAL),
        "finance_quarterly_report.md": ("Quarterly Financial Report", Department.FINANCE, Sensitivity.CONFIDENTIAL),
        "finance_budget.md": ("Annual Operating Budget", Department.FINANCE, Sensitivity.CONFIDENTIAL),
        "finance_expense_policy.md": ("Expense Policy", Department.FINANCE, Sensitivity.INTERNAL),
        "finance_revenue_report.md": ("Revenue Report", Department.FINANCE, Sensitivity.RESTRICTED),
        "engineering_architecture.md": ("Platform Architecture", Department.ENGINEERING, Sensitivity.CONFIDENTIAL),
        "engineering_handbook.md": ("Engineering Handbook", Department.ENGINEERING, Sensitivity.INTERNAL),
        "engineering_deployment.md": ("Deployment Guide", Department.ENGINEERING, Sensitivity.INTERNAL),
        "engineering_incident_response.md": ("Incident Response Guide", Department.ENGINEERING, Sensitivity.CONFIDENTIAL),
        "legal_nda.md": ("Mutual NDA", Department.LEGAL, Sensitivity.CONFIDENTIAL),
        "legal_vendor_agreement.md": ("Vendor Agreement", Department.LEGAL, Sensitivity.CONFIDENTIAL),
        "legal_dpa.md": ("Data Processing Agreement", Department.LEGAL, Sensitivity.RESTRICTED),
        "legal_contract_templates.md": ("Contract Templates", Department.LEGAL, Sensitivity.INTERNAL),
    }
    documents = []
    for filename, (title, department, sensitivity) in metadata.items():
        path = root / filename
        if not path.is_file():
            raise RuntimeError(f"Missing synthetic document: {path}")
        documents.append((filename, path.read_text(encoding="utf-8"), department, sensitivity))
    return documents


def _seed_users(db) -> dict[str, User]:
    users = {}
    for email, full_name, password, role, department in DEMO_USERS:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            user = User(
                email=email,
                full_name=full_name,
                hashed_password=hash_password(password),
                role=role,
                department=department,
            )
            db.add(user)
            db.flush()
            print(f"created user: {email} / {password}")
        else:
            # Keep the documented demo credentials usable after a previous
            # seed run or a security-hash configuration change.
            user.full_name = full_name
            if not verify_password(password, user.hashed_password):
                user.hashed_password = hash_password(password)
            user.role = role
            user.department = department
            print(f"existing user: {email}")
        users[email] = user
    return users


def _seed_document(db, qdrant, embedder, filename, text, department, sensitivity, uploader):
    document = db.query(Document).filter(Document.source_filename == filename).first()
    if document is not None:
        print(f"existing document: {filename}")
        return False

    content_bytes = text.encode("utf-8")
    document = Document(
        id=uuid.uuid4(),
        title=filename.rsplit(".", 1)[0].replace("_", " ").title(),
        source_filename=filename,
        department=department,
        sensitivity=sensitivity,
        allowed_user_ids=[],
        content_hash=hashlib.sha256(content_bytes).hexdigest(),
        uploaded_by=uploader.id,
    )
    db.add(document)
    db.flush()

    for span in chunk_text(text, chunk_size=1200, overlap=200):
        db.add(
            Chunk(
                id=uuid.uuid4(),
                document_id=document.id,
                chunk_index=span.index,
                text=span.text,
                char_start=span.char_start,
                char_end=span.char_end,
            )
        )
    db.commit()
    index_document(document, db, qdrant, embedder, get_settings().qdrant_collection)
    print(f"created and indexed: {filename}")
    return True


def main() -> None:
    Base.metadata.create_all(bind=engine)
    settings = get_settings()
    qdrant = get_qdrant_client()
    embedder = get_embedder()
    ensure_collection(qdrant, settings.qdrant_collection, embedder.dimension)

    db = SessionLocal()
    try:
        users = _seed_users(db)
        db.commit()
        admin = users["admin@vaultmind.demo"]
        for item in _load_documents():
            _seed_document(db, qdrant, embedder, *item, uploader=admin)
    finally:
        db.close()
    print("Demo seed complete.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Demo seed failed: {exc}", file=sys.stderr)
        raise
