from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import (
    Document,
    DocumentChunk,
    DocumentStatus,
    IngestionJob,
    IngestionJobType,
    IngestionStatus,
    SensitivityLevel,
    User,
    UserRole,
)
from app.modules.audit.service import record_audit
from app.schemas import DocumentPatch
from app.storage.local import LocalDocumentStorage

_PDF_MIME = "application/pdf"
_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# extensión -> (mime_type, tipo de firma)
_EXTENSIONS: dict[str, tuple[str, str]] = {
    ".pdf": (_PDF_MIME, "pdf"),
    ".docx": (_DOCX_MIME, "docx"),
    ".txt": ("text/plain", "text"),
    ".md": ("text/markdown", "text"),
}

_ACTIVE_JOB_STATUSES = (
    IngestionStatus.pending,
    IngestionStatus.processing,
    IngestionStatus.retry,
)

_CHUNK_SNIPPET_CHARS = 500


def _validation_error(message: str) -> AppError:
    return AppError(400, "VALIDATION_ERROR", message)


def _not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "El recurso no existe.")


def _safe_filename(raw: str | None) -> str:
    name = Path(raw or "").name.strip()
    name = "".join(ch for ch in name if ch.isprintable()).strip()
    if not name or name in {".", ".."}:
        name = "documento"
    return name[:255]


def _parse_allowed_roles(raw: str) -> list[UserRole]:
    try:
        data: Any = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise _validation_error("allowed_roles debe ser un JSON válido.") from exc
    if not isinstance(data, list) or not data:
        raise _validation_error("allowed_roles debe ser una lista no vacía.")
    roles: list[UserRole] = []
    for item in data:
        try:
            role = UserRole(str(item))
        except ValueError as exc:
            raise _validation_error("allowed_roles contiene un rol no válido.") from exc
        if role not in roles:
            roles.append(role)
    return roles


def _parse_sensitivity(raw: str) -> SensitivityLevel:
    try:
        return SensitivityLevel(raw.strip())
    except ValueError as exc:
        raise _validation_error("sensitivity no es válido.") from exc


def _clean_text(value: str, *, field: str, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise _validation_error(f"{field} no puede estar vacío.")
    if len(cleaned) > max_length:
        raise _validation_error(f"{field} supera la longitud máxima de {max_length}.")
    return cleaned


async def _persist_upload(upload: UploadFile, destination: Path) -> tuple[int, str]:
    settings = get_settings()
    digest = hashlib.sha256()
    total = 0
    with destination.open("wb") as handle:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > settings.max_upload_bytes:
                raise AppError(
                    413,
                    "FILE_TOO_LARGE",
                    "El archivo supera el tamaño máximo permitido.",
                )
            digest.update(chunk)
            handle.write(chunk)
    if total == 0:
        raise AppError(422, "INVALID_DOCUMENT", "El archivo está vacío o es ilegible.")
    return total, digest.hexdigest()


def _validate_signature(path: Path, kind: str) -> None:
    if kind in {"pdf", "docx"}:
        with path.open("rb") as handle:
            header = handle.read(1024)
        if kind == "pdf" and not header.startswith(b"%PDF-"):
            raise AppError(422, "INVALID_DOCUMENT", "El archivo no es un PDF válido.")
        if kind == "docx" and not header.startswith(b"PK"):
            raise AppError(422, "INVALID_DOCUMENT", "El archivo no es un DOCX válido.")
        return

    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AppError(
            422, "INVALID_DOCUMENT", "El archivo de texto no está codificado en UTF-8."
        ) from exc
    if "\x00" in text:
        raise AppError(422, "INVALID_DOCUMENT", "El archivo de texto contiene datos binarios.")


def _tmp_dir() -> Path:
    directory = get_settings().documents_dir / ".tmp"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


async def create_document(
    session: AsyncSession,
    *,
    upload: UploadFile,
    title: str,
    department: str,
    sensitivity: str,
    allowed_roles: str,
    actor: User,
    request_id: str | None,
    ip_hash: str | None,
) -> Document:
    clean_title = _clean_text(title, field="title", max_length=300)
    clean_department = _clean_text(department, field="department", max_length=100)
    sensitivity_level = _parse_sensitivity(sensitivity)
    roles = _parse_allowed_roles(allowed_roles)

    original_filename = _safe_filename(upload.filename)
    extension = Path(original_filename).suffix.lower()
    spec = _EXTENSIONS.get(extension)
    if spec is None:
        raise AppError(
            415,
            "UNSUPPORTED_MEDIA_TYPE",
            "El tipo de archivo no está soportado.",
        )
    mime_type, kind = spec

    storage = LocalDocumentStorage()
    document_id = uuid.uuid4()
    storage_key = f"documents/{document_id}/{uuid.uuid4()}.{extension.lstrip('.')}"

    fd, tmp_name = tempfile.mkstemp(dir=_tmp_dir(), suffix=extension)
    tmp_path = Path(tmp_name)
    # mkstemp devuelve un descriptor abierto; lo cerramos antes de reabrirlo en escritura.
    os.close(fd)

    try:
        size_bytes, sha256 = await _persist_upload(upload, tmp_path)
        _validate_signature(tmp_path, kind)

        existing_id = await session.scalar(select(Document.id).where(Document.sha256 == sha256))
        if existing_id is not None:
            raise AppError(
                409,
                "DUPLICATE_DOCUMENT",
                "Ya existe un documento con el mismo contenido.",
                details={"existing_id": str(existing_id)},
            )

        with tmp_path.open("rb") as source:
            storage.save(storage_key, source)

        document = Document(
            id=document_id,
            title=clean_title,
            original_filename=original_filename,
            storage_key=storage_key,
            mime_type=mime_type,
            size_bytes=size_bytes,
            sha256=sha256,
            department=clean_department,
            sensitivity=sensitivity_level,
            allowed_roles=roles,
            status=DocumentStatus.pending,
            chunk_count=0,
            created_by=actor.id,
        )
        session.add(document)
        session.add(
            IngestionJob(
                document_id=document_id,
                job_type=IngestionJobType.ingest,
                status=IngestionStatus.pending,
            )
        )
        record_audit(
            session,
            action="document.uploaded",
            outcome="success",
            actor=actor,
            resource_type="document",
            resource_id=document_id,
            request_id=request_id,
            ip_hash=ip_hash,
            metadata={"size_bytes": size_bytes, "mime_type": mime_type},
        )
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            storage.delete(storage_key)
            existing_id = await session.scalar(select(Document.id).where(Document.sha256 == sha256))
            if existing_id is not None:
                raise AppError(
                    409,
                    "DUPLICATE_DOCUMENT",
                    "Ya existe un documento con el mismo contenido.",
                    details={"existing_id": str(existing_id)},
                ) from exc
            raise
        except Exception:
            await session.rollback()
            storage.delete(storage_key)
            raise

        await session.refresh(document)
        return document
    finally:
        tmp_path.unlink(missing_ok=True)


async def list_documents(
    session: AsyncSession,
    *,
    status: DocumentStatus | None,
    department: str | None,
    sensitivity: SensitivityLevel | None,
    limit: int,
    offset: int,
) -> tuple[list[Document], int]:
    conditions = []
    if status is not None:
        conditions.append(Document.status == status)
    if department is not None:
        conditions.append(Document.department == department)
    if sensitivity is not None:
        conditions.append(Document.sensitivity == sensitivity)

    items_stmt = (
        select(Document)
        .where(*conditions)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .limit(limit)
        .offset(offset)
    )
    count_stmt = select(func.count()).select_from(Document).where(*conditions)

    items = list((await session.scalars(items_stmt)).all())
    total = await session.scalar(count_stmt) or 0
    return items, total


async def get_document(session: AsyncSession, document_id: uuid.UUID) -> Document:
    document = await session.get(Document, document_id)
    if document is None:
        raise _not_found()
    return document


async def patch_document(
    session: AsyncSession,
    *,
    document_id: uuid.UUID,
    payload: DocumentPatch,
    actor: User,
    request_id: str | None,
    ip_hash: str | None,
) -> Document:
    document = await get_document(session, document_id)

    old_values: dict[str, Any] = {}
    new_values: dict[str, Any] = {}

    if payload.title is not None:
        title = _clean_text(payload.title, field="title", max_length=300)
        if title != document.title:
            old_values["title"] = document.title
            new_values["title"] = title
            document.title = title

    if payload.department is not None:
        department = _clean_text(payload.department, field="department", max_length=100)
        if department != document.department:
            old_values["department"] = document.department
            new_values["department"] = department
            document.department = department

    if payload.sensitivity is not None and payload.sensitivity != document.sensitivity:
        old_values["sensitivity"] = document.sensitivity.value
        new_values["sensitivity"] = payload.sensitivity.value
        document.sensitivity = payload.sensitivity

    if payload.allowed_roles is not None:
        if not payload.allowed_roles:
            raise _validation_error("allowed_roles no puede estar vacío.")
        old_roles = [role.value for role in document.allowed_roles]
        new_roles = [role.value for role in payload.allowed_roles]
        if old_roles != new_roles:
            old_values["allowed_roles"] = old_roles
            new_values["allowed_roles"] = new_roles
            document.allowed_roles = payload.allowed_roles

    if not new_values:
        return document

    action = "document.acl_changed" if "allowed_roles" in new_values else "document.updated"
    record_audit(
        session,
        action=action,
        outcome="success",
        actor=actor,
        resource_type="document",
        resource_id=document.id,
        request_id=request_id,
        ip_hash=ip_hash,
        metadata={"old": old_values, "new": new_values},
    )
    await session.commit()
    await session.refresh(document)
    return document


async def archive_document(
    session: AsyncSession,
    *,
    document_id: uuid.UUID,
    actor: User,
    request_id: str | None,
    ip_hash: str | None,
) -> None:
    document = await get_document(session, document_id)
    if document.status != DocumentStatus.archived:
        document.status = DocumentStatus.archived
        document.archived_at = datetime.now(UTC)
        record_audit(
            session,
            action="document.archived",
            outcome="success",
            actor=actor,
            resource_type="document",
            resource_id=document.id,
            request_id=request_id,
            ip_hash=ip_hash,
        )
        await session.commit()


async def reindex_document(
    session: AsyncSession,
    *,
    document_id: uuid.UUID,
    actor: User,
    request_id: str | None,
    ip_hash: str | None,
) -> IngestionJob:
    document = await get_document(session, document_id)
    if document.status == DocumentStatus.archived:
        raise AppError(
            409,
            "DOCUMENT_ARCHIVED",
            "No se puede reindexar un documento archivado.",
        )

    active_job_id = await session.scalar(
        select(IngestionJob.id).where(
            IngestionJob.document_id == document.id,
            IngestionJob.status.in_(_ACTIVE_JOB_STATUSES),
        )
    )
    if active_job_id is not None:
        raise AppError(
            409,
            "INGESTION_IN_PROGRESS",
            "Ya hay una ingesta activa para este documento.",
            details={"job_id": str(active_job_id)},
        )

    job = IngestionJob(
        document_id=document.id,
        job_type=IngestionJobType.reindex,
        status=IngestionStatus.pending,
    )
    session.add(job)
    await session.flush()
    record_audit(
        session,
        action="document.reindexed",
        outcome="success",
        actor=actor,
        resource_type="document",
        resource_id=document.id,
        request_id=request_id,
        ip_hash=ip_hash,
        metadata={"job_id": str(job.id)},
    )
    await session.commit()
    await session.refresh(job)
    return job


def can_read_document(user: User, document: Document) -> bool:
    if user.role == UserRole.auditor:
        return False
    if user.role == UserRole.admin:
        return True
    return user.role in document.allowed_roles


async def get_document_chunk(
    session: AsyncSession,
    *,
    document_id: uuid.UUID,
    chunk_id: uuid.UUID,
    user: User,
) -> tuple[DocumentChunk, Document]:
    document = await session.get(Document, document_id)
    if document is None or not can_read_document(user, document):
        raise _not_found()

    chunk = await session.get(DocumentChunk, chunk_id)
    if chunk is None or chunk.document_id != document.id:
        raise _not_found()
    return chunk, document


def chunk_snippet(chunk: DocumentChunk) -> str:
    content = chunk.content.strip()
    if len(content) <= _CHUNK_SNIPPET_CHARS:
        return content
    return content[: _CHUNK_SNIPPET_CHARS - 1].rstrip() + "…"
