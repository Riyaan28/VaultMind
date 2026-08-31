"""
Ollama implementation of LLMInterface, via direct HTTP calls to
Ollama's native /api/chat endpoint.

OLLAMA NETWORKING NOTE: Ollama normally runs on the HOST machine, not
inside Docker (it needs direct GPU/CPU access -- see docker-compose.yml's
top-level comment from Phase 1). This means OLLAMA_BASE_URL differs
depending on where the backend process itself is running:

  - Backend running LOCALLY (not in Docker):
        OLLAMA_BASE_URL=http://localhost:11434

  - Backend running INSIDE Docker, Ollama on the HOST, macOS/Windows:
        OLLAMA_BASE_URL=http://host.docker.internal:11434
    (Docker Desktop provides this special DNS name automatically)

  - Backend running INSIDE Docker, Ollama on the HOST, Linux:
        Docker Desktop's host.docker.internal is not available by
        default on Linux. Either:
          (a) run the backend outside Docker for local dev, or
          (b) add to docker-compose.yml under the backend service:
                extra_hosts:
                  - "host.docker.internal:host-gateway"
              then use OLLAMA_BASE_URL=http://host.docker.internal:11434
              same as macOS/Windows.

Get this wrong and every generate() call will raise LLMUnavailableError
with a connection error -- check this FIRST if Phase 8's chat endpoint
can't reach Ollama.
"""

import httpx

from app.llm.interface import LLMInterface, LLMResponse, LLMUnavailableError


class OllamaLLM(LLMInterface):
    def __init__(self, base_url: str, model: str, timeout_seconds: int):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def generate(self, messages: list[dict], temperature: float = 0.1) -> LLMResponse:
        try:
            response = httpx.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "stream": False,
                    "options": {"temperature": temperature},
                },
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.NetworkError) as exc:
            raise LLMUnavailableError(
                f"Could not connect to Ollama at {self.base_url}. Is Ollama running? "
                f"See app/llm/ollama_client.py module docstring for Docker networking notes."
            ) from exc
        except httpx.TimeoutException as exc:
            raise LLMUnavailableError(
                f"Ollama request timed out after {self.timeout_seconds}s. "
                f"The model may still be loading, or the prompt/context may be too large for this hardware."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise LLMUnavailableError(
                f"Ollama returned an error (status {exc.response.status_code}): {exc.response.text[:300]}. "
                f"Common cause: model '{self.model}' is not pulled -- run: ollama pull {self.model}"
            ) from exc

        data = response.json()
        message = data.get("message", {})
        content = message.get("content", "")

        if not content.strip():
            raise LLMUnavailableError(
                f"Ollama returned an empty response for model '{self.model}'. "
                f"This can happen if the model failed to load correctly."
            )

        return LLMResponse(
            content=content,
            model=self.model,
            prompt_tokens=data.get("prompt_eval_count"),
            completion_tokens=data.get("eval_count"),
        )

    def health_check(self) -> bool:
        try:
            response = httpx.get(f"{self.base_url}/api/tags", timeout=5)
            if response.status_code != 200:
                return False
            models = [m["name"] for m in response.json().get("models", [])]
            # Health means "Ollama is up AND the configured model is pulled" --
            # a reachable-but-model-missing Ollama isn't actually usable.
            return any(self.model in m or m.startswith(self.model.split(":")[0]) for m in models)
        except Exception:  # noqa: BLE001 -- health_check must never raise, per interface contract
            return False