"""
Provider-agnostic LLM interface (spec section 14).

Everything above this module (RAG context building, grounded-generation
logic in Phase 8, the chat endpoint) depends ONLY on LLMInterface, never
on OllamaLLM or any other concrete provider directly. This is what
makes "add OpenAI/Anthropic/enterprise provider later" a matter of
writing one new class, not rewriting the RAG/security pipeline.

SECURITY NOTE (spec section 15): implementing this interface for an
external/hosted provider later does NOT automatically make that
provider appropriate for confidential data. RAG limits *what context
is retrieved* (Phase 5); it says nothing about what's safe to *send*
to a given LLM backend. That's a data-handling decision made at the
call site / deployment config, not something this interface enforces.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


class LLMUnavailableError(RuntimeError):
    """
    Raised when the configured LLM backend cannot be reached or fails
    to respond. Callers (Phase 8's generation endpoint) must handle
    this explicitly and return a clear error to the user -- never let
    it surface as an unhandled 500 with an internal stack trace (spec
    section 23).
    """


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model: str
    # Token counts are provider-reported when available; None if a
    # provider doesn't expose them. Not used for billing here (this
    # project targets local Ollama), kept for future providers that do.
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMInterface(ABC):
    """
    Abstract contract every LLM provider implementation must satisfy.
    `messages` is always the provider-agnostic [{role, content}, ...]
    shape produced by app/rag/prompt_templates.py -- adapting that
    shape to a specific provider's actual wire format is this
    interface's implementation's job, not the caller's.
    """

    @abstractmethod
    def generate(self, messages: list[dict], temperature: float = 0.1) -> LLMResponse:
        """
        Synchronous chat completion. Low default temperature -- this
        is a grounded-answer system (spec section 17), not a creative
        one; keep responses close to the retrieved evidence rather
        than encouraging variation.

        Must raise LLMUnavailableError (not let a raw connection/HTTP
        exception propagate) if the backend cannot be reached or errors.
        """
        raise NotImplementedError

    @abstractmethod
    def health_check(self) -> bool:
        """
        Returns True if the backend is reachable and ready, False
        otherwise. Must never raise -- used by /health (Phase 1) to
        report LLM status without crashing the health endpoint itself.
        """
        raise NotImplementedError