from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from app.embeddings.sentence_transformer import SentenceTransformerEmbeddingProvider


class _Vector:
    def __init__(self, values: list[float]) -> None:
        self._values = values

    def tolist(self) -> list[float]:
        return self._values


class _FakeModel:
    def __init__(self) -> None:
        self.calls: list[tuple[object, dict[str, object]]] = []

    def encode(self, texts: object, **kwargs: object) -> object:
        self.calls.append((texts, kwargs))
        if isinstance(texts, list):
            return [_Vector([float(index), 0.5]) for index, _ in enumerate(texts)]
        return _Vector([0.25, 0.75])


class _FakeSentenceTransformer:
    model = _FakeModel()

    def __new__(cls, *args: object, **kwargs: object) -> _FakeModel:
        return cls.model


def test_provider_encodes_passages_with_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _FakeSentenceTransformer.model = _FakeModel()
    monkeypatch.setitem(
        sys.modules,
        "sentence_transformers",
        SimpleNamespace(SentenceTransformer=_FakeSentenceTransformer),
    )

    provider = SentenceTransformerEmbeddingProvider()
    vectors = provider.embed_passages(["uno", "dos"])

    assert provider.dimension == 384
    assert vectors == [[0.0, 0.5], [1.0, 0.5]]
    texts, kwargs = _FakeSentenceTransformer.model.calls[0]
    assert texts == ["passage: uno", "passage: dos"]
    assert kwargs["normalize_embeddings"] is True
    assert kwargs["show_progress_bar"] is False


def test_provider_encodes_query_with_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    _FakeSentenceTransformer.model = _FakeModel()
    monkeypatch.setitem(
        sys.modules,
        "sentence_transformers",
        SimpleNamespace(SentenceTransformer=_FakeSentenceTransformer),
    )

    provider = SentenceTransformerEmbeddingProvider()
    vector = provider.embed_query("devoluciones")

    assert vector == [0.25, 0.75]
    texts, _ = _FakeSentenceTransformer.model.calls[0]
    assert texts == "query: devoluciones"


def test_provider_raises_clear_error_when_extra_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)

    with pytest.raises(RuntimeError, match="sentence-transformers"):
        SentenceTransformerEmbeddingProvider()
