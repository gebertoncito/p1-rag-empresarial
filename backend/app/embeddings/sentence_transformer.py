from __future__ import annotations

from app.core.config import get_settings


class SentenceTransformerEmbeddingProvider:
    model_name: str
    dimension: int

    def __init__(self) -> None:
        try:
            from sentence_transformers import SentenceTransformer  # pyright: ignore[reportMissingImports]
        except ImportError as exc:  # pragma: no cover - depende del extra instalado
            raise RuntimeError(
                "sentence-transformers no está instalado. Instala el extra 'embeddings' "
                "o usa EMBEDDING_BACKEND=hashing solo para tests."
            ) from exc

        settings = get_settings()
        self.model_name = settings.embedding_model
        self.dimension = settings.embedding_dimension
        self._model = SentenceTransformer(self.model_name, device="cpu")

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        prepared = [f"passage: {text}" for text in texts]
        vectors = self._model.encode(
            prepared,
            batch_size=get_settings().embedding_batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [vector.tolist() for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        vector = self._model.encode(
            f"query: {text}",
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return vector.tolist()
