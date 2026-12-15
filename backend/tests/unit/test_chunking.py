from __future__ import annotations

from app.modules.documents.chunking import chunk_pages, count_tokens
from app.modules.documents.extraction import ExtractedPage


def test_count_tokens_counts_words_and_punctuation() -> None:
    assert count_tokens("hola mundo") == 2
    assert count_tokens("hola, mundo.") >= 2
    assert count_tokens("") == 0


def test_chunk_pages_preserves_page_and_metadata() -> None:
    pages = [
        ExtractedPage(page_number=1, text="Introducción\n\nPrimer párrafo de prueba."),
        ExtractedPage(page_number=2, text="Segundo párrafo en otra página."),
    ]

    chunks = chunk_pages(pages, target_tokens=100, max_tokens=150, overlap_tokens=10)

    assert chunks
    assert chunks[0].chunk_index == 0
    assert chunks[0].page_start == 1
    assert chunks[-1].page_end == 2
    assert len(chunks[0].content_hash) == 64
    assert chunks[0].search_text == chunks[0].search_text.lower()
    assert "prueba" in chunks[0].content


def test_chunk_pages_splits_long_text() -> None:
    text = " ".join(f"palabra{i}" for i in range(1200))
    chunks = chunk_pages(
        [ExtractedPage(page_number=1, text=text)],
        target_tokens=100,
        max_tokens=150,
        overlap_tokens=20,
    )

    assert len(chunks) > 5
    assert all(chunk.token_count <= 150 for chunk in chunks)
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))


def test_chunk_pages_returns_empty_for_no_text() -> None:
    assert chunk_pages([], target_tokens=100, max_tokens=150, overlap_tokens=20) == []
