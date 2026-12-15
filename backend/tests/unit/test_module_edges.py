from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime

import pytest

import app.embeddings as embeddings_module
from app.embeddings import get_embedding_provider
from app.llm.prompts import build_prompt
from app.models import Document, DocumentStatus, Message, MessageRole, UserRole
from app.modules.conversations.service import (
    _can_read,
    history_for_prompt,
    user_message,
)
from app.modules.documents.chunking import chunk_pages
from app.modules.documents.extraction import ExtractedPage
from app.modules.retrieval.service import RetrievedChunk


def test_chunk_pages_rejects_invalid_configuration() -> None:
    pages = [ExtractedPage(page_number=1, text="texto")]

    with pytest.raises(ValueError):
        chunk_pages(pages, target_tokens=0, max_tokens=10, overlap_tokens=0)
    with pytest.raises(ValueError):
        chunk_pages(pages, target_tokens=100, max_tokens=50, overlap_tokens=10)
    with pytest.raises(ValueError):
        chunk_pages(pages, target_tokens=100, max_tokens=150, overlap_tokens=100)


def test_chunk_pages_tracks_heading_section() -> None:
    pages = [
        ExtractedPage(
            page_number=1,
            text="# Devoluciones\n\nTexto sobre el procedimiento de devolución.",
        )
    ]

    chunks = chunk_pages(pages, target_tokens=100, max_tokens=150, overlap_tokens=10)

    assert chunks[0].section == "# Devoluciones"


def _chunk() -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        title="Manual",
        content="El plazo de devolución es de 30 días.",
        page_start=1,
        page_end=1,
        section="Devoluciones",
        rrf_score=0.5,
        vector_score=0.9,
        fts_score=0.2,
    )


def test_build_prompt_includes_history_and_evidence() -> None:
    prompt = build_prompt(
        question="¿Cuál es el plazo?",
        chunks=[_chunk()],
        history=[("user", "Hola"), ("assistant", "¿En qué puedo ayudarte?")],
    )

    assert "Historial reciente" in prompt
    assert "user: Hola" in prompt
    assert "¿Cuál es el plazo?" in prompt
    assert "<evidence" in prompt


def test_embedding_factory_rejects_unknown_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        embeddings_module,
        "get_settings",
        lambda: type("S", (), {"embedding_backend": "desconocido"})(),
    )
    get_embedding_provider.cache_clear()

    with pytest.raises(RuntimeError):
        get_embedding_provider()

    get_embedding_provider.cache_clear()


def test_embedding_factory_requires_sentence_transformers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        embeddings_module,
        "get_settings",
        lambda: type("S", (), {"embedding_backend": "sentence_transformers"})(),
    )
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    get_embedding_provider.cache_clear()

    with pytest.raises(RuntimeError):
        get_embedding_provider()

    get_embedding_provider.cache_clear()


def test_can_read_requires_indexed_unarchived_and_allowed_role() -> None:
    document = Document(
        id=uuid.uuid4(),
        title="Manual",
        status=DocumentStatus.indexed,
        allowed_roles=[UserRole.support_agent],
        archived_at=None,
    )

    assert _can_read(document, UserRole.support_agent)
    assert _can_read(document, UserRole.admin)
    assert not _can_read(document, UserRole.auditor)

    document.archived_at = datetime.now(UTC)
    assert not _can_read(document, UserRole.support_agent)


def test_history_for_prompt_keeps_recent_messages() -> None:
    conversation_id = uuid.uuid4()
    messages = [
        Message(
            id=uuid.uuid4(),
            conversation_id=conversation_id,
            role=MessageRole.user if index % 2 == 0 else MessageRole.assistant,
            content=f"mensaje {index}",
        )
        for index in range(8)
    ]

    history = history_for_prompt(messages, limit=4)

    assert len(history) == 4
    assert history[0] == {"role": "user", "content": "mensaje 4"}


def test_user_message_carries_question() -> None:
    conversation_id = uuid.uuid4()

    message = user_message(conversation_id, "¿Cómo devuelvo un pedido?")

    assert message.role is MessageRole.user
    assert message.content == "¿Cómo devuelvo un pedido?"
    assert message.conversation_id == conversation_id
