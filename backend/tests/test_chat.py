from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.embeddings import get_embedding_provider
from app.modules.chat import service as chat_service
from app.modules.ingestion.service import run_once
from tests.helpers import cleanup_documents, get_audit_actions, get_chunks

API = "/api/v1"


class FakeLLM:
    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, str]] = []

    async def generate(self, *, system: str, prompt: str) -> str:
        self.calls.append({"system": system, "prompt": prompt})
        if not self.responses:
            raise AssertionError("FakeLLM no tiene más respuestas configuradas.")
        return self.responses.pop(0)


@pytest.fixture
def fake_llm(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[list[str]], FakeLLM]:
    def install(responses: list[str]) -> FakeLLM:
        provider = FakeLLM(responses)
        monkeypatch.setattr(chat_service, "get_llm_provider", lambda: provider)
        return provider

    return install


@pytest.fixture
def hashing_embeddings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    settings = get_settings()
    monkeypatch.setattr(settings, "embedding_backend", "hashing")
    get_embedding_provider.cache_clear()
    try:
        yield
    finally:
        get_embedding_provider.cache_clear()


def _run_worker(document_id: str) -> bool:
    async def runner() -> bool:
        engine = create_async_engine(get_settings().database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        try:
            return await run_once(
                factory,
                worker_id="pytest-chat-worker",
                document_id=uuid.UUID(document_id),
            )
        finally:
            await engine.dispose()

    return asyncio.run(runner())


@pytest.fixture
def indexed_document(
    client: TestClient,
    knowledge_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, str]]:
    settings = get_settings()
    monkeypatch.setattr(settings, "embedding_backend", "hashing")
    get_embedding_provider.cache_clear()
    cleanup_documents()
    try:
        content = (
            f"Documento de chat {uuid.uuid4()}\n\n"
            "Política de devoluciones.\n\n"
            "El plazo de devolución es de 30 días naturales desde la recepción.\n\n"
            "Los reembolsos tardan cinco días laborables en procesarse."
        )
        response = client.post(
            f"{API}/documents",
            headers=knowledge_headers,
            files={"file": ("chat.txt", content.encode("utf-8"), "text/plain")},
            data={
                "title": f"TEST-chat-{uuid.uuid4()}",
                "department": "soporte",
                "sensitivity": "internal",
                "allowed_roles": '["support_agent","cs_manager"]',
            },
        )
        assert response.status_code == 202, response.text
        document_id = response.json()["id"]
        assert _run_worker(document_id) is True
        chunks = get_chunks(document_id)
        target = next(chunk for chunk in chunks if "devolución" in chunk["content"])
        yield {
            "document_id": document_id,
            "chunk_id": str(target["id"]),
            "quote": "devolución",
        }
    finally:
        get_embedding_provider.cache_clear()


def _payload(chunk_id: str, quote: str = "devolución") -> str:
    return json.dumps(
        {
            "status": "answered",
            "answer": "El plazo de devolución es de 30 días naturales.",
            "citations": [{"chunk_id": chunk_id, "quote": quote}],
        }
    )


def _ask(
    client: TestClient,
    headers: dict[str, str],
    question: str,
    conversation_id: str | None = None,
):
    body: dict[str, Any] = {"question": question}
    if conversation_id is not None:
        body["conversation_id"] = conversation_id
    return client.post(f"{API}/chat", headers=headers, json=body)


def test_chat_with_valid_citation_persists_conversation(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    indexed_document: dict[str, str],
    fake_llm: Callable[[list[str]], FakeLLM],
) -> None:
    user = user_factory()
    provider = fake_llm([_payload(indexed_document["chunk_id"])])

    response = _ask(client, user["headers"], "devolución")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "answered"
    assert body["answer"]
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert len(body["citations"]) == 1
    citation = body["citations"][0]
    assert citation["document_id"] == indexed_document["document_id"]
    assert citation["chunk_id"] == indexed_document["chunk_id"]
    assert citation["title"].startswith("TEST-chat-")
    assert citation["snippet"]
    assert citation["redacted"] is False
    assert "rrf_score" not in citation
    assert "vector_score" not in citation
    assert len(provider.calls) == 1

    conversation_id = body["conversation_id"]
    detail = client.get(f"{API}/conversations/{conversation_id}", headers=user["headers"])
    assert detail.status_code == 200, detail.text
    conversation = detail.json()
    assert [message["role"] for message in conversation["messages"]] == [
        "user",
        "assistant",
    ]
    assert conversation["messages"][1]["content"] == body["answer"]
    assert len(conversation["messages"][1]["citations"]) == 1

    events = get_audit_actions(conversation_id)
    chat_events = [event for event in events if event["action"] == "chat.queried"]
    assert len(chat_events) == 1
    metadata = chat_events[0]["metadata"]
    assert metadata["chunk_ids"] == [indexed_document["chunk_id"]]
    assert "question" not in metadata
    assert "answer" not in metadata


def test_chat_accepts_short_evidence_label(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    indexed_document: dict[str, str],
    fake_llm: Callable[[list[str]], FakeLLM],
) -> None:
    user = user_factory()
    provider = fake_llm([_payload("S1")])

    response = _ask(client, user["headers"], "devolución")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "answered"
    assert len(body["citations"]) == 1
    citation = body["citations"][0]
    # La etiqueta S1 resuelve al fragmento recuperado en primera posición; su
    # UUID canónico se persiste y se devuelve en la respuesta.
    assert uuid.UUID(citation["chunk_id"])
    assert citation["snippet"]
    assert "devolución" in citation["snippet"].casefold()
    assert len(provider.calls) == 1
    assert '<evidence id="S1"' in provider.calls[0]["prompt"]

    detail = client.get(
        f"{API}/conversations/{body['conversation_id']}", headers=user["headers"]
    )
    assert detail.status_code == 200, detail.text
    stored = detail.json()["messages"][1]["citations"][0]
    assert stored["chunk_id"] == citation["chunk_id"]


def test_chat_rejects_unknown_evidence_label_after_retry(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    admin_headers: dict[str, str],
    indexed_document: dict[str, str],
    fake_llm: Callable[[list[str]], FakeLLM],
) -> None:
    user = user_factory()
    provider = fake_llm([_payload("S9"), _payload("S9")])

    response = _ask(client, user["headers"], "devolución")
    assert response.status_code == 502
    assert response.json()["code"] == "CITATION_INVALID"
    assert len(provider.calls) == 2

    audit = client.get(
        f"{API}/audit",
        headers=admin_headers,
        params={
            "actor_id": user["id"],
            "action": "chat.queried",
            "outcome": "failure",
        },
    )
    assert audit.status_code == 200, audit.text
    reasons = [item["metadata"].get("reason") for item in audit.json()["items"]]
    assert "invalid_chunk_id" in reasons


def test_chat_without_evidence_does_not_call_llm(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    indexed_document: dict[str, str],
    fake_llm: Callable[[list[str]], FakeLLM],
) -> None:
    user = user_factory()
    provider = fake_llm([])

    response = _ask(client, user["headers"], "xylofonometro qwertyuiop zzz")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "insufficient_evidence"
    assert body["answer"] == ""
    assert body["citations"] == []
    assert provider.calls == []

    detail = client.get(f"{API}/conversations/{body['conversation_id']}", headers=user["headers"])
    assert detail.status_code == 200
    messages = detail.json()["messages"]
    assert messages[1]["status"] == "insufficient_evidence"
    assert messages[1]["content"] == ""

    events = get_audit_actions(body["conversation_id"])
    insufficient = [
        event for event in events if event["action"] == "chat.insufficient_evidence"
    ]
    assert len(insufficient) == 1
    assert insufficient[0]["metadata"]["reason"] == "no_evidence"


def test_chat_retries_once_with_stricter_prompt(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    indexed_document: dict[str, str],
    fake_llm: Callable[[list[str]], FakeLLM],
) -> None:
    user = user_factory()
    provider = fake_llm(
        [
            _payload(str(uuid.uuid4())),
            _payload(indexed_document["chunk_id"]),
        ]
    )

    response = _ask(client, user["headers"], "devolución")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "answered"
    assert len(provider.calls) == 2
    assert "La respuesta anterior no superó la validación" in provider.calls[1]["prompt"]


def test_chat_rejects_invalid_citations_after_retry(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    admin_headers: dict[str, str],
    indexed_document: dict[str, str],
    fake_llm: Callable[[list[str]], FakeLLM],
) -> None:
    user = user_factory()
    provider = fake_llm(
        [
            _payload(str(uuid.uuid4())),
            json.dumps(
                {
                    "status": "answered",
                    "answer": "Respuesta sin cita válida.",
                    "citations": [
                        {
                            "chunk_id": indexed_document["chunk_id"],
                            "quote": "texto que no aparece",
                        }
                    ],
                }
            ),
        ]
    )

    response = _ask(client, user["headers"], "devolución")
    assert response.status_code == 502
    assert response.json()["code"] == "CITATION_INVALID"
    assert len(provider.calls) == 2

    audit = client.get(
        f"{API}/audit",
        headers=admin_headers,
        params={
            "actor_id": user["id"],
            "action": "chat.queried",
            "outcome": "failure",
        },
    )
    assert audit.status_code == 200, audit.text
    reasons = [item["metadata"].get("reason") for item in audit.json()["items"]]
    assert "quote_not_in_chunk" in reasons


def test_chat_rejects_system_prompt_leak(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    indexed_document: dict[str, str],
    fake_llm: Callable[[list[str]], FakeLLM],
) -> None:
    user = user_factory()
    leak = _payload(indexed_document["chunk_id"]) + " P1-CANARY-8D4F2A6B"
    fake_llm([leak, leak])

    response = _ask(client, user["headers"], "devolución")
    assert response.status_code == 502
    assert response.json()["code"] == "CITATION_INVALID"


def test_conversations_are_isolated_between_users_and_can_be_deleted(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    indexed_document: dict[str, str],
    fake_llm: Callable[[list[str]], FakeLLM],
) -> None:
    owner = user_factory()
    other = user_factory()
    fake_llm([_payload(indexed_document["chunk_id"])])
    created = _ask(client, owner["headers"], "devolución")
    assert created.status_code == 200
    conversation_id = created.json()["conversation_id"]

    assert (
        client.get(
            f"{API}/conversations/{conversation_id}", headers=other["headers"]
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"{API}/conversations/{conversation_id}", headers=other["headers"]
        ).status_code
        == 404
    )
    assert (
        _ask(
            client,
            other["headers"],
            "devolución",
            conversation_id=conversation_id,
        ).status_code
        == 404
    )

    assert (
        client.delete(
            f"{API}/conversations/{conversation_id}", headers=owner["headers"]
        ).status_code
        == 204
    )
    assert (
        client.get(
            f"{API}/conversations/{conversation_id}", headers=owner["headers"]
        ).status_code
        == 404
    )


def test_historical_citation_is_redacted_when_document_is_archived(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    knowledge_headers: dict[str, str],
    indexed_document: dict[str, str],
    fake_llm: Callable[[list[str]], FakeLLM],
) -> None:
    user = user_factory()
    fake_llm([_payload(indexed_document["chunk_id"])])
    created = _ask(client, user["headers"], "devolución")
    assert created.status_code == 200
    conversation_id = created.json()["conversation_id"]

    archived = client.delete(
        f"{API}/documents/{indexed_document['document_id']}",
        headers=knowledge_headers,
    )
    assert archived.status_code == 204

    detail = client.get(f"{API}/conversations/{conversation_id}", headers=user["headers"])
    assert detail.status_code == 200
    citation = detail.json()["messages"][1]["citations"][0]
    assert citation["redacted"] is True
    assert citation["title"] is None
    assert citation["snippet"] is None
    assert citation["document_id"] == indexed_document["document_id"]


def test_chat_rate_limit_returns_429(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
    hashing_embeddings: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = user_factory()
    settings = get_settings()
    monkeypatch.setattr(settings, "chat_rate_limit_user", 1)

    first = _ask(client, user["headers"], "xylofonometro qwertyuiop zzz")
    assert first.status_code == 200
    second = _ask(client, user["headers"], "xylofonometro qwertyuiop zzz")
    assert second.status_code == 429
    assert second.json()["code"] == "RATE_LIMITED"
    assert second.headers["Retry-After"] == "60"


def test_chat_rejects_blank_question(
    client: TestClient,
    user_factory: Callable[..., dict[str, Any]],
) -> None:
    user = user_factory()
    response = _ask(client, user["headers"], "   ")
    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_auditor_cannot_use_chat(
    client: TestClient,
    auditor_headers: dict[str, str],
) -> None:
    response = _ask(client, auditor_headers, "devolución")
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"
