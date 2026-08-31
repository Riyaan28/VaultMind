"""
Central configuration for SecureContext AI (VaultMind).

Why this exists as its own module:
Every secret, hostname, and model name in this project comes from the
environment, never from hardcoded strings scattered across the codebase.
That matters for two reasons: (1) you can swap Postgres/Qdrant/Ollama
endpoints or the LLM model without touching application code, and
(2) it makes it obvious, in one place, exactly what has to be configured
before the app will run.

If a *required* setting is missing, we fail at startup with a clear
error instead of limping along and failing mysteriously later (e.g.
a confusing SQLAlchemy connection error three requests in).
"""

import os
from functools import lru_cache
from pathlib import Path
from dotenv import load_dotenv

# Load .env file if present so local development and tests can set environment variables
ROOT_DIR = Path(__file__).resolve().parents[3]
load_dotenv(ROOT_DIR / ".env")


class MissingConfigError(RuntimeError):
    """Raised when a required environment variable is not set."""


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise MissingConfigError(
            f"Missing required environment variable: {name}. "
            f"Set it in your .env file (see .env.example)."
        )
    return value


def _optional(name: str, default: str) -> str:
    return os.environ.get(name, default)


class Settings:
    """
    Loaded once at process startup (see get_settings()). All values come
    from environment variables so the same code runs identically in
    local dev, Docker, and any future deployment.
    """

    def __init__(self) -> None:
        # --- Database -------------------------------------------------
        self.database_url: str = _require("DATABASE_URL")

        # --- Auth / JWT -------------------------------------------------
        # JWT_SECRET_KEY signs session tokens. If this leaks, anyone can
        # forge a token claiming to be any user/role -- treat it like a
        # password, never commit it, rotate it if it's ever exposed.
        self.jwt_secret_key: str = _require("JWT_SECRET_KEY")
        self.jwt_algorithm: str = _optional("JWT_ALGORITHM", "HS256")
        self.jwt_expire_minutes: int = int(_optional("JWT_EXPIRE_MINUTES", "60"))

        # --- Vector store (Qdrant) --------------------------------------
        self.qdrant_url: str = _optional("QDRANT_URL", "http://localhost:6333")
        self.qdrant_collection: str = _optional("QDRANT_COLLECTION", "securecontext_chunks")

        # --- Embeddings (local sentence-transformers, no external API) --
        # 384-dim, CPU-friendly. Changing this AFTER chunks have been
        # indexed requires re-indexing everything in Qdrant -- the
        # collection's vector size is fixed at creation time.
        self.embedding_model_name: str = _optional(
            "EMBEDDING_MODEL_NAME", "sentence-transformers/all-MiniLM-L6-v2"
        )

        # --- Hybrid retrieval (RRF fusion) ------------------------------
        self.rrf_k: int = int(_optional("RRF_K", "60"))

        # --- Ollama (local/private LLM) ---------------------------------
        # Ollama normally runs on the HOST machine, not inside Docker,
        # because it needs direct GPU/CPU access. From inside a Docker
        # container on Linux, "localhost" refers to the container itself,
        # not your host -- see the README for the correct URL to use
        # depending on your OS (this is explained in ollama_client.py too).
        self.ollama_base_url: str = _optional("OLLAMA_BASE_URL", "http://localhost:11434")
        self.ollama_model: str = _optional("OLLAMA_MODEL", "llama3.1:latest")
        self.ollama_timeout_seconds: int = int(_optional("OLLAMA_TIMEOUT_SECONDS", "120"))

                # --- Generation behavior -----------------------------------------
        # Low temperature by default -- this is a grounded-answer system
        # (spec section 17), not a creative one. Configurable in case a
        # specific local model needs tuning.
        self.llm_temperature: float = float(_optional("LLM_TEMPERATURE", "0.1"))

        # --- LLM routing --------------------------------------------------
        # "ollama_only" is the default and recommended mode for this
        # portfolio build: everything stays local. "enterprise_private"
        # would route to an external API in a zero-retention mode -- left
        # as a documented extension point, not implemented with a real
        # provider here (see llm_router.py).
        self.llm_mode: str = _optional("LLM_MODE", "ollama_only")

        # --- App / server ---------------------------------------------
        self.app_env: str = _optional("APP_ENV", "development")
        self.cors_allow_origins: list[str] = _optional(
            "CORS_ALLOW_ORIGINS", "http://localhost:5173"
        ).split(",")

        # --- Ingestion / chunking --------------------------------------
        self.chunk_size_chars: int = int(_optional("CHUNK_SIZE_CHARS", "1200"))
        self.chunk_overlap_chars: int = int(_optional("CHUNK_OVERLAP_CHARS", "200"))

                # --- RAG context budget -----------------------------------------
        # Approximate token budget for retrieved context (NOT total
        # prompt size -- system prompt + question are additional).
        # Conservative default leaves headroom for most local LLM
        # context windows (Phase 7's Ollama models commonly run 4k-8k
        # context) after accounting for the system prompt and response.
        self.max_context_tokens: int = int(_optional("MAX_CONTEXT_TOKENS", "2000"))


@lru_cache
def get_settings() -> Settings:
    """
    Cached so we parse the environment once per process, not on every
    request. FastAPI endpoints should depend on this via Depends(get_settings)
    where they need config, rather than importing a global.
    """
    return Settings()