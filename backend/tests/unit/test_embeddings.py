from __future__ import annotations

import math

from app.embeddings.hashing import HashEmbeddingProvider


def test_hashing_embeddings_are_deterministic_and_normalized() -> None:
    provider = HashEmbeddingProvider()

    first = provider.embed_query("política de devoluciones")
    second = provider.embed_query("política de devoluciones")

    assert len(first) == 384
    assert first == second
    assert math.isclose(sum(value * value for value in first), 1.0, rel_tol=1e-6)


def test_hashing_embeddings_batch() -> None:
    provider = HashEmbeddingProvider()

    vectors = provider.embed_passages(["uno", "dos", "tres"])

    assert len(vectors) == 3
    assert all(len(vector) == provider.dimension for vector in vectors)
    assert vectors[0] != vectors[1]
