from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from app.modules.documents.extraction import ExtractedPage, normalize_for_search

_TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
_HEADING_RE = re.compile(r"^(#{1,6}\s+|\d+(?:\.\d+)*\s+|[A-ZÁÉÍÓÚÑ][A-ZÁÉÍÓÚÑ0-9 ,.-]{4,}$)")


@dataclass(slots=True)
class ChunkDraft:
    chunk_index: int
    content: str
    search_text: str
    content_hash: str
    page_start: int
    page_end: int
    section: str | None
    token_count: int


def count_tokens(text: str) -> int:
    """Aproximación determinista usada para trocear; el benchmark usará el tokenizador real."""
    return len(_TOKEN_RE.findall(text))


def _split_sentences(text: str) -> list[str]:
    parts = [part.strip() for part in _SENTENCE_RE.split(text) if part.strip()]
    return parts or [text.strip()]


def _split_long(text: str, max_tokens: int) -> list[str]:
    tokens = list(_TOKEN_RE.finditer(text))
    if len(tokens) <= max_tokens:
        return [text]
    pieces: list[str] = []
    for start in range(0, len(tokens), max_tokens):
        end = min(start + max_tokens, len(tokens))
        piece = text[tokens[start].start() : tokens[end - 1].end()].strip()
        if piece:
            pieces.append(piece)
    return pieces


def _is_heading(block: str) -> bool:
    first = block.strip().splitlines()[0].strip() if block.strip() else ""
    return bool(first) and len(first) <= 120 and bool(_HEADING_RE.match(first))


def chunk_pages(
    pages: list[ExtractedPage],
    *,
    target_tokens: int = 600,
    max_tokens: int = 800,
    overlap_tokens: int = 100,
) -> list[ChunkDraft]:
    if target_tokens <= 0 or max_tokens < target_tokens or overlap_tokens < 0:
        raise ValueError("Configuración de chunking inválida")
    if overlap_tokens >= target_tokens:
        raise ValueError("El solape debe ser menor que el objetivo")

    chunks: list[ChunkDraft] = []
    current: list[tuple[str, int]] = []
    current_tokens = 0
    section: str | None = None
    chunk_section: str | None = None

    def flush() -> None:
        nonlocal current, current_tokens, chunk_section
        if not current:
            return
        content = " ".join(text for text, _ in current).strip()
        if not content:
            current = []
            current_tokens = 0
            return
        pages_in_chunk = [page for _, page in current]
        draft = ChunkDraft(
            chunk_index=len(chunks),
            content=content,
            search_text=normalize_for_search(content),
            content_hash=hashlib.sha256(content.encode("utf-8")).hexdigest(),
            page_start=min(pages_in_chunk),
            page_end=max(pages_in_chunk),
            section=chunk_section,
            token_count=current_tokens,
        )
        chunks.append(draft)

        # Solape: conserva la cola del chunk recién cerrado.
        tail: list[tuple[str, int]] = []
        tail_tokens = 0
        for text, page in reversed(current):
            size = count_tokens(text)
            if tail_tokens + size > overlap_tokens:
                break
            tail.append((text, page))
            tail_tokens += size
        current = list(reversed(tail))
        current_tokens = tail_tokens
        chunk_section = section

    for page in pages:
        blocks = [block.strip() for block in re.split(r"\n\s*\n", page.text) if block.strip()]
        for block in blocks:
            if _is_heading(block):
                section = block.splitlines()[0].strip()[:200]
            for sentence in _split_sentences(block):
                for piece in _split_long(sentence, max_tokens):
                    size = count_tokens(piece)
                    if current and current_tokens + size > max_tokens:
                        flush()
                        # El solape puede ocupar todo el presupuesto si el bloque
                        # indivisible es grande; en ese caso se descarta para no
                        # superar max_tokens.
                        if current and current_tokens + size > max_tokens:
                            current = []
                            current_tokens = 0
                    if not current:
                        chunk_section = section
                    current.append((piece, page.page_number))
                    current_tokens += size
                    if current_tokens >= target_tokens:
                        flush()

    flush()
    return chunks
