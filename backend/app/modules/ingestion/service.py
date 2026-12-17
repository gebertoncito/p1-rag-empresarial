from __future__ import annotations

import asyncio
import logging
import os
import shutil
import socket
import tempfile
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.embeddings import get_embedding_provider
from app.models import (
    EMBEDDING_DIMENSION,
    Document,
    DocumentChunk,
    DocumentStatus,
    IngestionJob,
    IngestionStatus,
)
from app.modules.documents.chunking import ChunkDraft, chunk_pages
from app.modules.documents.extraction import (
    ExtractionError,
    NoTextExtractedError,
    TooManyPagesError,
    extract_pages,
)
from app.storage.local import LocalDocumentStorage

logger = logging.getLogger(__name__)

LEASE_SECONDS = 10 * 60
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 30

_ACTIVE_CLAIMABLE = (IngestionStatus.pending, IngestionStatus.retry)

_ERROR_MESSAGES: dict[str, str] = {
    "NO_EXTRACTABLE_TEXT": "No se pudo extraer texto del documento.",
    "TOO_MANY_PAGES": "El documento supera el máximo de páginas permitido.",
    "EXTRACTION_ERROR": "No se pudo procesar el documento.",
    "EMBEDDING_ERROR": "No se pudo generar la representación semántica.",
}


class EmbeddingFailure(Exception):
    """Fallo interno al calcular embeddings."""


SessionFactory = async_sessionmaker[AsyncSession]


def default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


def _error_code(exc: BaseException) -> str:
    if isinstance(exc, NoTextExtractedError):
        return "NO_EXTRACTABLE_TEXT"
    if isinstance(exc, TooManyPagesError):
        return "TOO_MANY_PAGES"
    if isinstance(exc, EmbeddingFailure):
        return "EMBEDDING_ERROR"
    if isinstance(exc, ExtractionError):
        return "EXTRACTION_ERROR"
    return "EXTRACTION_ERROR"


async def claim_job(
    session: AsyncSession,
    *,
    worker_id: str,
    document_id: uuid.UUID | None = None,
) -> uuid.UUID | None:
    """Reclama un job con lease y bloqueo SKIP LOCKED."""
    now = datetime.now(UTC)
    lease_cutoff = now - timedelta(seconds=LEASE_SECONDS)

    conditions = or_(
        and_(
            IngestionJob.status.in_(_ACTIVE_CLAIMABLE),
            IngestionJob.run_after <= now,
        ),
        and_(
            IngestionJob.status == IngestionStatus.processing,
            IngestionJob.locked_at < lease_cutoff,
        ),
    )
    stmt = select(IngestionJob).where(conditions)
    if document_id is not None:
        stmt = stmt.where(IngestionJob.document_id == document_id)
    stmt = (
        stmt.order_by(IngestionJob.run_after, IngestionJob.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )

    job = await session.scalar(stmt)
    if job is None:
        await session.rollback()
        return None

    job.status = IngestionStatus.processing
    job.locked_at = now
    job.locked_by = worker_id
    job.attempts += 1

    document = await session.get(Document, job.document_id)
    if document is not None and document.status != DocumentStatus.archived:
        document.status = DocumentStatus.processing

    await session.commit()
    logger.info(
        "job_claimed job_id=%s document_id=%s attempts=%s",
        job.id,
        job.document_id,
        job.attempts,
    )
    return job.id


def _copy_from_storage(storage_key: str, suffix: str) -> Path:
    settings = get_settings()
    tmp_dir = settings.documents_dir / ".tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    storage = LocalDocumentStorage()

    fd, name = tempfile.mkstemp(dir=tmp_dir, suffix=suffix)
    path = Path(name)
    try:
        with os.fdopen(fd, "wb") as destination, storage.open(storage_key) as source:
            shutil.copyfileobj(source, destination, length=1024 * 1024)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path


def _embed_drafts(drafts: list[ChunkDraft]) -> list[list[float]]:
    settings = get_settings()
    try:
        provider = get_embedding_provider()
        vectors: list[list[float]] = []
        batch_size = max(1, settings.embedding_batch_size)
        for start in range(0, len(drafts), batch_size):
            batch = drafts[start : start + batch_size]
            batch_vectors = provider.embed_passages([draft.content for draft in batch])
            if len(batch_vectors) != len(batch):
                raise EmbeddingFailure("Número de embeddings inesperado.")
            for vector in batch_vectors:
                if len(vector) != EMBEDDING_DIMENSION:
                    raise EmbeddingFailure("Dimensión de embedding inesperada.")
            vectors.extend(batch_vectors)
        return vectors
    except EmbeddingFailure:
        raise
    except Exception as exc:  # pragma: no cover - depende del proveedor
        raise EmbeddingFailure("No se pudieron calcular los embeddings.") from exc


def _sanitize_error(exc: BaseException) -> tuple[str, str]:
    code = _error_code(exc)
    return code, _ERROR_MESSAGES[code]


async def _finish_job(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    drafts: list[ChunkDraft],
    vectors: list[list[float]],
    page_count: int,
    embedding_model: str,
) -> None:
    job = await session.get(IngestionJob, job_id)
    if job is None:
        await session.rollback()
        return

    document = await session.get(Document, job.document_id)
    if document is None:
        job.status = IngestionStatus.failed
        job.last_error = _ERROR_MESSAGES["EXTRACTION_ERROR"]
        job.locked_at = None
        job.locked_by = None
        job.finished_at = datetime.now(UTC)
        await session.commit()
        return

    if document.status == DocumentStatus.archived:
        # El documento se archivó mientras se procesaba: no se resucita ni se
        # tocan sus fragmentos; el trabajo simplemente termina.
        job.status = IngestionStatus.done
        job.last_error = None
        job.locked_at = None
        job.locked_by = None
        job.finished_at = datetime.now(UTC)
        await session.commit()
        logger.info(
            "ingestion_skipped_archived job_id=%s document_id=%s",
            job.id,
            document.id,
        )
        return

    await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))

    now = datetime.now(UTC)
    for draft, vector in zip(drafts, vectors, strict=True):
        session.add(
            DocumentChunk(
                document_id=document.id,
                chunk_index=draft.chunk_index,
                content=draft.content,
                search_text=draft.search_text,
                content_hash=draft.content_hash,
                page_start=draft.page_start,
                page_end=draft.page_end,
                section=draft.section,
                token_count=draft.token_count,
                embedding=vector,
                embedding_model=embedding_model,
                embedding_version=1,
            )
        )

    document.status = DocumentStatus.indexed
    document.error_code = None
    document.page_count = page_count
    document.chunk_count = len(drafts)
    document.indexed_at = now

    job.status = IngestionStatus.done
    job.last_error = None
    job.locked_at = None
    job.locked_by = None
    job.finished_at = now

    await session.commit()


async def _record_failure(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    code: str,
    message: str,
) -> None:
    job = await session.get(IngestionJob, job_id)
    if job is None:
        await session.rollback()
        return

    now = datetime.now(UTC)
    job.last_error = message
    job.locked_at = None
    job.locked_by = None

    document = await session.get(Document, job.document_id)
    if document is not None and document.status != DocumentStatus.archived:
        document.status = DocumentStatus.failed
        document.error_code = code

    if job.attempts >= job.max_attempts:
        job.status = IngestionStatus.failed
        job.finished_at = now
    else:
        job.status = IngestionStatus.retry
        job.run_after = now + timedelta(seconds=BACKOFF_BASE_SECONDS * (2**job.attempts))

    await session.commit()
    logger.warning(
        "job_failed job_id=%s document_id=%s code=%s attempts=%s status=%s",
        job.id,
        job.document_id,
        code,
        job.attempts,
        job.status.value,
    )


async def process_job(
    session_factory: SessionFactory,
    *,
    job_id: uuid.UUID,
) -> None:
    async with session_factory() as session:
        job = await session.get(IngestionJob, job_id)
        if job is None or job.status != IngestionStatus.processing:
            return
        document = await session.get(Document, job.document_id)
        if document is None:
            await session.rollback()
            await _record_failure(
                session,
                job_id=job_id,
                code="EXTRACTION_ERROR",
                message=_ERROR_MESSAGES["EXTRACTION_ERROR"],
            )
            return
        if document.status == DocumentStatus.archived:
            job.status = IngestionStatus.done
            job.locked_at = None
            job.locked_by = None
            job.finished_at = datetime.now(UTC)
            await session.commit()
            return
        storage_key = document.storage_key
        mime_type = document.mime_type
        suffix = Path(storage_key).suffix

    settings = get_settings()
    local_path: Path | None = None
    try:
        local_path = _copy_from_storage(storage_key, suffix)
        pages = extract_pages(local_path, mime_type, settings.max_pdf_pages)
        drafts = chunk_pages(pages)
        if not drafts:
            raise NoTextExtractedError("El documento no contiene texto indexable.")
        vectors = _embed_drafts(drafts)
        page_count = max((page.page_number for page in pages), default=0) or len(pages)
        embedding_model = get_embedding_provider().model_name
    except BaseException as exc:
        code, message = _sanitize_error(exc)
        async with session_factory() as session:
            await _record_failure(session, job_id=job_id, code=code, message=message)
        return
    finally:
        if local_path is not None:
            local_path.unlink(missing_ok=True)

    try:
        async with session_factory() as session:
            await _finish_job(
                session,
                job_id=job_id,
                drafts=drafts,
                vectors=vectors,
                page_count=page_count,
                embedding_model=embedding_model,
            )
    except Exception as exc:
        logger.exception("job_finish_failed job_id=%s", job_id)
        code, message = _sanitize_error(exc)
        async with session_factory() as session:
            await _record_failure(session, job_id=job_id, code=code, message=message)


async def run_once(
    session_factory: SessionFactory | None = None,
    *,
    worker_id: str | None = None,
    document_id: uuid.UUID | None = None,
) -> bool:
    factory = session_factory or SessionLocal
    worker = worker_id or default_worker_id()

    async with factory() as session:
        job_id = await claim_job(session, worker_id=worker, document_id=document_id)

    if job_id is None:
        return False

    await process_job(factory, job_id=job_id)
    return True


async def run_loop(
    *,
    session_factory: SessionFactory | None = None,
    worker_id: str | None = None,
    interval_seconds: float = 5.0,
    should_stop: Callable[[], bool] = lambda: False,
) -> None:
    factory = session_factory or SessionLocal
    worker = worker_id or default_worker_id()
    while not should_stop():
        try:
            processed = await run_once(factory, worker_id=worker)
        except Exception:
            # Un fallo transitorio (p. ej. PostgreSQL no disponible) no debe
            # tumbar el worker: se registra y se reintenta en la siguiente vuelta.
            logger.exception("worker_iteration_failed worker_id=%s", worker)
            await asyncio.sleep(max(0.1, interval_seconds))
            continue
        if processed:
            continue
        await asyncio.sleep(max(0.1, interval_seconds))
