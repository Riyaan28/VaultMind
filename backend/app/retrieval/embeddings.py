"""
Local embedding model wrapper (sentence-transformers, CPU by default).

Loaded once per process via get_embedder() and reused -- loading the
model is relatively expensive (~1-2s), so this must not happen per
request. No network calls at inference time: the model is downloaded
once on first run (or at Docker build time, see Dockerfile note below)
and cached locally, consistent with this project's local/private
inference stance.
"""

from functools import lru_cache

from sentence_transformers import SentenceTransformer

from app.core.config import get_settings


class Embedder:
    """
    Thin wrapper so the rest of the app depends on this interface, not
    directly on sentence_transformers -- if the model is swapped later
    (e.g. for an Ollama embedding model), only this file changes.
    """

    def __init__(self, model_name: str):
        self.model_name = model_name
        self._model = SentenceTransformer(model_name)
        self.dimension = self._model.get_sentence_embedding_dimension()

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Batch-embeds a list of chunk texts. Returns one vector per input, same order."""
        if not texts:
            return []
        vectors = self._model.encode(texts, show_progress_bar=False, convert_to_numpy=True)
        return vectors.tolist()

    def embed_query(self, query: str) -> list[float]:
        """Embeds a single search query -- same model/space as embed_texts, kept as a separate method for readability at call sites."""
        return self.embed_texts([query])[0]


@lru_cache
def get_embedder() -> Embedder:
    """
    Cached so the model loads once per process. FastAPI routes should
    use Depends(get_embedder).
    """
    settings = get_settings()
    return Embedder(settings.embedding_model_name)