from __future__ import annotations

from functools import lru_cache

from app.core.config import get_settings
from app.embeddings.base import EmbeddingProvider
from app.embeddings.hashing import HashEmbeddingProvider


@lru_cache
def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    if settings.embedding_backend == "hashing":
        return HashEmbeddingProvider()
    if settings.embedding_backend == "sentence_transformers":
        from app.embeddings.sentence_transformer import SentenceTransformerEmbeddingProvider

        return SentenceTransformerEmbeddingProvider()
    raise RuntimeError(f"EMBEDDING_BACKEND no soportado: {settings.embedding_backend}")
