from __future__ import annotations

import asyncio
import shutil
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.models import (
    AuditEvent,
    Document,
    DocumentChunk,
    DocumentStatus,
    IngestionJob,
    IngestionStatus,
    User,
)


def _session_factory() -> tuple[Any, async_sessionmaker[AsyncSession]]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, factory


def _role_value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


async def _cleanup_documents() -> None:
    settings = get_settings()
    engine, factory = _session_factory()
    try:
        async with factory() as session:
            rows = (
                await session.execute(
                    select(Document.id, Document.storage_key).where(
                        Document.title.like("TEST-%")
                    )
                )
            ).all()
            document_ids = [row[0] for row in rows]
            storage_keys = [row[1] for row in rows]
            if document_ids:
                await session.execute(
                    delete(AuditEvent).where(AuditEvent.resource_id.in_(document_ids))
                )
                await session.execute(
                    delete(Document).where(Document.id.in_(document_ids))
                )
                await session.commit()
        for storage_key in storage_keys:
            path = settings.documents_dir / storage_key
            path.unlink(missing_ok=True)
            shutil.rmtree(path.parent, ignore_errors=True)
    finally:
        await engine.dispose()


def cleanup_documents() -> None:
    asyncio.run(_cleanup_documents())


async def _get_document(document_id: str | uuid.UUID) -> dict[str, Any] | None:
    engine, factory = _session_factory()
    try:
        async with factory() as session:
            document = await session.get(Document, uuid.UUID(str(document_id)))
            if document is None:
                return None
            return {
                "id": document.id,
                "title": document.title,
                "status": document.status.value,
                "mime_type": document.mime_type,
                "size_bytes": document.size_bytes,
                "department": document.department,
                "sensitivity": document.sensitivity.value,
                "allowed_roles": [_role_value(role) for role in document.allowed_roles],
                "chunk_count": document.chunk_count,
                "error_code": document.error_code,
                "page_count": document.page_count,
                "indexed_at": document.indexed_at,
                "archived_at": document.archived_at,
                "storage_key": document.storage_key,
                "sha256": document.sha256,
            }
    finally:
        await engine.dispose()


def get_document_row(document_id: str | uuid.UUID) -> dict[str, Any] | None:
    return asyncio.run(_get_document(document_id))


async def _get_job(job_id: str | uuid.UUID) -> dict[str, Any] | None:
    engine, factory = _session_factory()
    try:
        async with factory() as session:
            job = await session.get(IngestionJob, uuid.UUID(str(job_id)))
            if job is None:
                return None
            return _job_dict(job)
    finally:
        await engine.dispose()


def _job_dict(job: IngestionJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "document_id": job.document_id,
        "job_type": job.job_type.value,
        "status": job.status.value,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "last_error": job.last_error,
        "run_after": job.run_after,
        "finished_at": job.finished_at,
    }


def get_job_row(job_id: str | uuid.UUID) -> dict[str, Any] | None:
    return asyncio.run(_get_job(job_id))


async def _latest_job(document_id: str | uuid.UUID) -> dict[str, Any] | None:
    engine, factory = _session_factory()
    try:
        async with factory() as session:
            job = await session.scalar(
                select(IngestionJob)
                .where(IngestionJob.document_id == uuid.UUID(str(document_id)))
                .order_by(IngestionJob.created_at.desc())
                .limit(1)
            )
            return _job_dict(job) if job is not None else None
    finally:
        await engine.dispose()


def get_latest_job(document_id: str | uuid.UUID) -> dict[str, Any] | None:
    return asyncio.run(_latest_job(document_id))


async def _audit_actions(resource_id: str | uuid.UUID) -> list[dict[str, Any]]:
    engine, factory = _session_factory()
    try:
        async with factory() as session:
            events = (
                await session.scalars(
                    select(AuditEvent)
                    .where(AuditEvent.resource_id == uuid.UUID(str(resource_id)))
                    .order_by(AuditEvent.created_at)
                )
            ).all()
            return [
                {"action": event.action, "outcome": event.outcome, "metadata": event.event_metadata}
                for event in events
            ]
    finally:
        await engine.dispose()


def get_audit_actions(resource_id: str | uuid.UUID) -> list[dict[str, Any]]:
    return asyncio.run(_audit_actions(resource_id))


async def _chunks(document_id: str | uuid.UUID) -> list[dict[str, Any]]:
    engine, factory = _session_factory()
    try:
        async with factory() as session:
            rows = (
                await session.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == uuid.UUID(str(document_id)))
                    .order_by(DocumentChunk.chunk_index)
                )
            ).all()
            return [
                {
                    "id": chunk.id,
                    "chunk_index": chunk.chunk_index,
                    "content": chunk.content,
                    "search_text": chunk.search_text,
                    "embedding_model": chunk.embedding_model,
                    "embedding_version": chunk.embedding_version,
                    "token_count": chunk.token_count,
                    "page_start": chunk.page_start,
                    "page_end": chunk.page_end,
                }
                for chunk in rows
            ]
    finally:
        await engine.dispose()


def get_chunks(document_id: str | uuid.UUID) -> list[dict[str, Any]]:
    return asyncio.run(_chunks(document_id))


async def _finish_active_jobs(document_id: str | uuid.UUID) -> None:
    engine, factory = _session_factory()
    try:
        async with factory() as session:
            await session.execute(
                update(IngestionJob)
                .where(
                    IngestionJob.document_id == uuid.UUID(str(document_id)),
                    IngestionJob.status.in_(
                        (
                            IngestionStatus.pending,
                            IngestionStatus.processing,
                            IngestionStatus.retry,
                        )
                    ),
                )
                .values(
                    status=IngestionStatus.done,
                    finished_at=datetime.now(UTC),
                    locked_at=None,
                    locked_by=None,
                )
            )
            await session.commit()
    finally:
        await engine.dispose()


def finish_active_jobs(document_id: str | uuid.UUID) -> None:
    asyncio.run(_finish_active_jobs(document_id))


async def _set_job_attempts(job_id: str | uuid.UUID, attempts: int) -> None:
    engine, factory = _session_factory()
    try:
        async with factory() as session:
            await session.execute(
                update(IngestionJob)
                .where(IngestionJob.id == uuid.UUID(str(job_id)))
                .values(attempts=attempts)
            )
            await session.commit()
    finally:
        await engine.dispose()


def set_job_attempts(job_id: str | uuid.UUID, attempts: int) -> None:
    asyncio.run(_set_job_attempts(job_id, attempts))


def is_archived(document_id: str | uuid.UUID) -> bool:
    row = get_document_row(document_id)
    return row is not None and row["status"] == DocumentStatus.archived.value


async def _cleanup_users(user_ids: list[uuid.UUID]) -> None:
    if not user_ids:
        return
    engine, factory = _session_factory()
    try:
        async with factory() as session:
            await session.execute(
                delete(AuditEvent).where(
                    or_(
                        AuditEvent.actor_id.in_(user_ids),
                        AuditEvent.resource_id.in_(user_ids),
                    )
                )
            )
            await session.execute(delete(User).where(User.id.in_(user_ids)))
            await session.commit()
    finally:
        await engine.dispose()


def cleanup_users(user_ids: list[uuid.UUID]) -> None:
    asyncio.run(_cleanup_users(user_ids))
