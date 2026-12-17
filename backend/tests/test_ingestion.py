from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.embeddings import get_embedding_provider
from app.modules.ingestion.service import _record_failure, run_once
from tests.helpers import get_chunks, get_document_row, get_latest_job

API = "/api/v1"


@pytest.fixture
def hashing_embeddings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    settings = get_settings()
    monkeypatch.setattr(settings, "embedding_backend", "hashing")
    get_embedding_provider.cache_clear()
    try:
        yield
    finally:
        get_embedding_provider.cache_clear()


def _upload(
    client: TestClient,
    headers: dict[str, str],
    *,
    department: str,
    allowed_roles: str,
) -> str:
    content = (
        f"Documento de ingesta {uuid.uuid4()}\n\n"
        "Sección de devoluciones\n\n"
        "El plazo de devolución es de 30 días naturales desde la recepción.\n\n"
        "Los reembolsos tardan cinco días laborables en procesarse."
    )
    response = client.post(
        f"{API}/documents",
        headers=headers,
        files={"file": ("ingesta.txt", content.encode("utf-8"), "text/plain")},
        data={
            "title": f"TEST-ingesta-{uuid.uuid4()}",
            "department": department,
            "sensitivity": "internal",
            "allowed_roles": allowed_roles,
        },
    )
    assert response.status_code == 202, response.text
    document_id: str = response.json()["id"]
    return document_id


def _blank_pdf() -> bytes:
    buffer = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(buffer)
    return buffer.getvalue()


def _run_worker(document_id: str) -> bool:
    async def runner() -> bool:
        engine = create_async_engine(get_settings().database_url)
        factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        try:
            return await run_once(
                factory,
                worker_id="pytest-worker",
                document_id=uuid.UUID(document_id),
            )
        finally:
            await engine.dispose()

    return asyncio.run(runner())


def test_txt_document_is_ingested_with_hashing_embeddings(
    client: TestClient,
    knowledge_headers: dict[str, str],
    support_headers: dict[str, str],
    manager_headers: dict[str, str],
    hashing_embeddings: None,
) -> None:
    department = f"ingesta-{uuid.uuid4().hex[:8]}"
    document_id = _upload(
        client,
        knowledge_headers,
        department=department,
        allowed_roles='["support_agent","cs_manager"]',
    )

    job_before = get_latest_job(document_id)
    assert job_before is not None
    assert job_before["status"] == "pending"

    assert _run_worker(document_id) is True

    document = get_document_row(document_id)
    assert document is not None
    assert document["status"] == "indexed"
    assert document["error_code"] is None
    assert document["indexed_at"] is not None
    assert document["page_count"] == 1
    assert document["chunk_count"] > 0

    job_after = get_latest_job(document_id)
    assert job_after is not None
    assert job_after["status"] == "done"
    assert job_after["attempts"] == 1
    assert job_after["last_error"] is None
    assert job_after["finished_at"] is not None

    chunks = get_chunks(document_id)
    assert len(chunks) == document["chunk_count"]
    assert len(chunks) > 0
    for chunk in chunks:
        assert chunk["embedding_model"] == "hashing-dev"
        assert chunk["embedding_version"] == 1
        assert chunk["search_text"]
        assert chunk["token_count"] > 0

    chunk_id = str(chunks[0]["id"])

    allowed = client.get(
        f"{API}/documents/{document_id}/chunks/{chunk_id}",
        headers=support_headers,
    )
    assert allowed.status_code == 200, allowed.text
    body = allowed.json()
    assert body["chunk_id"] == chunk_id
    assert body["document_id"] == document_id
    assert body["title"].startswith("TEST-ingesta-")
    assert body["snippet"]

    allowed_manager = client.get(
        f"{API}/documents/{document_id}/chunks/{chunk_id}",
        headers=manager_headers,
    )
    assert allowed_manager.status_code == 200

    denied = client.get(
        f"{API}/documents/{document_id}/chunks/{chunk_id}",
        headers=knowledge_headers,
    )
    assert denied.status_code == 404
    assert denied.json()["code"] == "NOT_FOUND"


def test_pdf_without_text_fails_asynchronously(
    client: TestClient,
    knowledge_headers: dict[str, str],
) -> None:
    response = client.post(
        f"{API}/documents",
        headers=knowledge_headers,
        files={"file": ("escaneado.pdf", _blank_pdf(), "application/pdf")},
        data={
            "title": f"TEST-sin-texto-{uuid.uuid4()}",
            "department": "soporte",
            "sensitivity": "internal",
            "allowed_roles": '["support_agent"]',
        },
    )
    assert response.status_code == 202, response.text
    document_id = response.json()["id"]

    pending = get_document_row(document_id)
    assert pending is not None
    assert pending["status"] == "pending"

    assert _run_worker(document_id) is True

    document = get_document_row(document_id)
    assert document is not None
    assert document["status"] == "failed"
    assert document["error_code"] == "NO_EXTRACTABLE_TEXT"
    assert document["chunk_count"] == 0
    assert get_chunks(document_id) == []

    job = get_latest_job(document_id)
    assert job is not None
    assert job["status"] == "retry"
    assert job["last_error"] == "No se pudo extraer texto del documento."


def test_archived_document_is_not_resurrected_by_pending_job(
    client: TestClient,
    knowledge_headers: dict[str, str],
    hashing_embeddings: None,
) -> None:
    document_id = _upload(
        client,
        knowledge_headers,
        department="soporte",
        allowed_roles='["support_agent"]',
    )
    archived = client.delete(f"{API}/documents/{document_id}", headers=knowledge_headers)
    assert archived.status_code == 204

    assert _run_worker(document_id) is True

    document = get_document_row(document_id)
    assert document is not None
    assert document["status"] == "archived"
    assert document["archived_at"] is not None
    assert document["chunk_count"] == 0
    assert get_chunks(document_id) == []
    job = get_latest_job(document_id)
    assert job is not None
    assert job["status"] == "done"


def test_record_failure_keeps_archived_document_archived(
    client: TestClient,
    knowledge_headers: dict[str, str],
    hashing_embeddings: None,
) -> None:
    document_id = _upload(
        client,
        knowledge_headers,
        department="soporte",
        allowed_roles='["support_agent"]',
    )
    archived = client.delete(f"{API}/documents/{document_id}", headers=knowledge_headers)
    assert archived.status_code == 204
    job = get_latest_job(document_id)
    assert job is not None

    async def fail_job() -> None:
        engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
        factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        try:
            async with factory() as session:
                await _record_failure(
                    session,
                    job_id=uuid.UUID(str(job["id"])),
                    code="EXTRACTION_ERROR",
                    message="fallo de prueba",
                )
        finally:
            await engine.dispose()

    asyncio.run(fail_job())

    document = get_document_row(document_id)
    assert document is not None
    assert document["status"] == "archived"
    assert document["error_code"] is None
