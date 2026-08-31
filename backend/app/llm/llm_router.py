"""
LLM provider selection, driven by config (LLM_MODE), never hardcoded
(spec section 14/22). Currently only "ollama_only" is implemented --
"enterprise_private" is a documented extension point for a future
external/hosted provider, deliberately NOT implemented with a real
provider here (spec section 15: don't silently assume an external
provider is safe for confidential data without that being an explicit,
reviewed decision).
"""

from functools import lru_cache

from app.core.config import get_settings
from app.llm.interface import LLMInterface
from app.llm.ollama_client import OllamaLLM


class UnsupportedLLMModeError(RuntimeError):
    pass


@lru_cache
def get_llm() -> LLMInterface:
    """
    FastAPI routes should use Depends(get_llm) -- this is the ONLY
    place that decides which LLMInterface implementation is active,
    based on settings.llm_mode. Cached like get_embedder()/get_policy_engine().
    """
    settings = get_settings()

    if settings.llm_mode == "ollama_only":
        return OllamaLLM(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            timeout_seconds=settings.ollama_timeout_seconds,
        )

    if settings.llm_mode == "enterprise_private":
        raise UnsupportedLLMModeError(
            "LLM_MODE=enterprise_private is a documented extension point, not yet "
            "implemented with a real provider. Implementing it requires an explicit "
            "decision about which external provider is appropriate for this "
            "deployment's data-sensitivity requirements (see spec section 15) -- "
            "it is intentionally not stubbed with a fake/default provider."
        )

    raise UnsupportedLLMModeError(f"Unknown LLM_MODE: '{settings.llm_mode}'")