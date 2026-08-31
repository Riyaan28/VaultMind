"""
FastAPI application entrypoint.

Phase 1 scope: app boot, CORS, config loading, and a /health endpoint
that proves the database connection actually works (not just that the
process started). Routers for auth/query/admin are added in later
phases and included here as they're built.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.api import auth_routes, policy_routes, document_routes, retrieval_routes, chat_routes, provenance_routes, audit_routes
from app.retrieval.embeddings import get_embedder
from app.retrieval.qdrant_store import ensure_collection, get_qdrant_client
from app.llm.interface import LLMInterface
from app.llm.llm_router import get_llm

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Creates the Qdrant collection on app startup if it doesn't exist
    yet -- so the collection is guaranteed to exist before any upload
    request tries to index into it, without requiring a manual setup
    step. Idempotent (see ensure_collection), safe to run every startup.
    """
    try:
        client = get_qdrant_client()
        embedder = get_embedder()
        ensure_collection(client, settings.qdrant_collection, embedder.dimension)
    except Exception as exc:  # noqa: BLE001
        # Don't crash app startup if Qdrant is temporarily unreachable --
        # /health will report it, and indexing will fail loudly and
        # specifically (IndexingError) on first upload attempt instead.
        print(f"WARNING: could not initialize Qdrant collection at startup: {exc}")
    yield


app = FastAPI(
    title="SecureContext AI (VaultMind)",
    description="Privacy-preserving enterprise knowledge copilot with "
                 "access-controlled retrieval and verifiable provenance.",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(auth_routes.router)
app.include_router(policy_routes.router)
app.include_router(document_routes.router)
app.include_router(retrieval_routes.router)
app.include_router(chat_routes.router)
app.include_router(provenance_routes.router)
app.include_router(audit_routes.router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {"service": "SecureContext AI", "status": "running", "env": settings.app_env}


@app.get("/health")
def health(db: Session = Depends(get_db), llm: LLMInterface = Depends(get_llm)):
    """
    A real health check: actually queries Postgres and actually pings
    the configured LLM backend, rather than just confirming the FastAPI
    process is alive. Both checks are independent -- a down LLM
    shouldn't be reported as a down database and vice versa, and
    neither check can crash this endpoint (health_check() never raises
    per LLMInterface's contract; the DB check already had its own
    try/except from Phase 1).
    """
    db_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - we want to report any DB failure here
        db_status = f"unreachable: {exc.__class__.__name__}"

    llm_status = "ok" if llm.health_check() else "unreachable"

    overall_ok = db_status == "ok" and llm_status == "ok"

    return {
        "status": "ok" if overall_ok else "degraded",
        "database": db_status,
        "llm_mode": settings.llm_mode,
        "llm": llm_status,
    }