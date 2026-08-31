"""
LLM layer tests.

Two tiers:
  1. Tests using FakeLLM (tests/conftest.py) -- always run, no Ollama
     required. These test llm_router's config-driven selection logic
     and LLMInterface's contract in isolation.
  2. Tests marked @pytest.mark.requires_ollama -- only meaningful
     with a real, running Ollama instance. Skipped automatically if
     Ollama isn't reachable, rather than failing CI on machines/
     containers that don't have it. Run explicitly with:
         pytest tests/test_llm_interface.py -v -m requires_ollama
"""

from fastapi.testclient import TestClient
import httpx
import pytest

from app.llm.interface import LLMResponse, LLMUnavailableError
from app.llm.llm_router import UnsupportedLLMModeError, get_llm
from app.llm.ollama_client import OllamaLLM
from tests.conftest import FakeLLM


def _ollama_reachable(base_url: str = "http://localhost:11434") -> bool:
    try:
        return httpx.get(f"{base_url}/api/tags", timeout=2).status_code == 200
    except Exception:
        return False


requires_ollama = pytest.mark.skipif(
    not _ollama_reachable(), reason="Ollama is not running/reachable at localhost:11434"
)


class TestFakeLLMContract:
    """Confirms our test double correctly satisfies LLMInterface -- if this fails, other tests using FakeLLM aren't trustworthy."""

    def test_fake_llm_generate_returns_llm_response(self, fake_llm: FakeLLM):
        response = fake_llm.generate([{"role": "user", "content": "hello"}])
        assert isinstance(response, LLMResponse)
        assert response.content

    def test_fake_llm_health_check_never_raises(self, fake_llm: FakeLLM):
        # Should simply return a bool, never throw, per the interface contract
        assert isinstance(fake_llm.health_check(), bool)

    def test_fake_llm_can_simulate_unavailability(self, fake_llm: FakeLLM):
        fake_llm.simulate_unavailable = True
        with pytest.raises(LLMUnavailableError):
            fake_llm.generate([{"role": "user", "content": "hello"}])
        assert fake_llm.health_check() is False


class TestOllamaClientErrorHandling:
    """
    Exercises OllamaLLM's error paths WITHOUT requiring Ollama --
    points at an address nothing is listening on, so these are
    fast and deterministic regardless of environment.
    """

    def test_connect_error_raises_llm_unavailable(self):
        llm = OllamaLLM(base_url="http://localhost:19999", model="test-model", timeout_seconds=2)
        with pytest.raises(LLMUnavailableError, match="Could not connect"):
            llm.generate([{"role": "user", "content": "hi"}])

    def test_health_check_returns_false_on_unreachable_backend(self):
        llm = OllamaLLM(base_url="http://localhost:19999", model="test-model", timeout_seconds=2)
        assert llm.health_check() is False

    def test_health_check_never_raises_even_on_garbage_url(self):
        llm = OllamaLLM(base_url="not-a-valid-url-at-all", model="test-model", timeout_seconds=2)
        # Must not raise -- per LLMInterface contract
        result = llm.health_check()
        assert result is False


class TestLLMRouter:
    def test_ollama_only_mode_returns_ollama_llm(self, monkeypatch: pytest.MonkeyPatch):
        from app.core import config as config_module

        monkeypatch.setenv("LLM_MODE", "ollama_only")
        config_module.get_settings.cache_clear()
        get_llm.cache_clear()

        llm = get_llm()
        assert isinstance(llm, OllamaLLM)

        get_llm.cache_clear()
        config_module.get_settings.cache_clear()

    def test_enterprise_private_mode_raises_explicitly(self, monkeypatch: pytest.MonkeyPatch):
        """Must NOT silently fall back to Ollama or stub a fake provider -- spec section 15."""
        from app.core import config as config_module

        monkeypatch.setenv("LLM_MODE", "enterprise_private")
        config_module.get_settings.cache_clear()
        get_llm.cache_clear()

        with pytest.raises(UnsupportedLLMModeError, match="not yet implemented"):
            get_llm()

        get_llm.cache_clear()
        monkeypatch.setenv("LLM_MODE", "ollama_only")
        config_module.get_settings.cache_clear()

    def test_unknown_llm_mode_raises(self, monkeypatch: pytest.MonkeyPatch):
        from app.core import config as config_module

        monkeypatch.setenv("LLM_MODE", "totally_made_up_mode")
        config_module.get_settings.cache_clear()
        get_llm.cache_clear()

        with pytest.raises(UnsupportedLLMModeError, match="Unknown LLM_MODE"):
            get_llm()

        get_llm.cache_clear()
        monkeypatch.setenv("LLM_MODE", "ollama_only")
        config_module.get_settings.cache_clear()

    def test_get_llm_is_cached(self):
        get_llm.cache_clear()
        a = get_llm()
        b = get_llm()
        assert a is b
        get_llm.cache_clear()


class TestHealthEndpoint:
    def test_health_reports_llm_status(self, client: TestClient):
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert "llm" in body
        assert body["llm"] in ("ok", "unreachable")
        assert "llm_mode" in body

    def test_health_never_500s_even_if_llm_unreachable(self, client: TestClient, monkeypatch: pytest.MonkeyPatch):
        """The whole point of health_check() never raising -- confirmed at the endpoint level, not just the unit level."""
        from app.llm.llm_router import get_llm as real_get_llm
        from app.main import app

        class AlwaysDownLLM:
            def health_check(self):
                return False

            def generate(self, *args, **kwargs):
                raise LLMUnavailableError("down for this test")

        app.dependency_overrides[real_get_llm] = lambda: AlwaysDownLLM()
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["llm"] == "unreachable"
        assert resp.json()["status"] == "degraded"
        app.dependency_overrides.pop(real_get_llm, None)


@requires_ollama
class TestRealOllamaIntegration:
    """
    Genuine end-to-end tests against a real, running Ollama instance.
    Automatically skipped if Ollama isn't reachable -- run these
    explicitly when you want real integration confidence:
        pytest tests/test_llm_interface.py -v -m requires_ollama
    """

    def test_real_generate_returns_nonempty_content(self):
        from app.core.config import get_settings

        settings = get_settings()
        llm = OllamaLLM(settings.ollama_base_url, settings.ollama_model, settings.ollama_timeout_seconds)
        response = llm.generate(
            [
                {"role": "system", "content": "Be extremely concise."},
                {"role": "user", "content": "Reply with only the word: pong"},
            ]
        )
        assert response.content.strip()
        assert response.model == settings.ollama_model

    def test_real_health_check_true_when_model_pulled(self):
        from app.core.config import get_settings

        settings = get_settings()
        llm = OllamaLLM(settings.ollama_base_url, settings.ollama_model, settings.ollama_timeout_seconds)
        assert llm.health_check() is True