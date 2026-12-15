from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status

from app.api.deps import CurrentUser, DbSession, client_ip, require_roles
from app.core.config import get_settings
from app.core.request_id import get_request_id
from app.core.security import hash_ip
from app.models import Document, DocumentStatus, SensitivityLevel, User, UserRole
from app.modules.documents import service
from app.schemas import (
    ChunkOut,
    DocumentCreated,
    DocumentList,
    DocumentOut,
    DocumentPatch,
    JobOut,
)

router = APIRouter(prefix="/documents", tags=["documents"])

_documents_guard = require_roles(UserRole.knowledge_admin, UserRole.admin)


def _document_out(document: Document) -> DocumentOut:
    return DocumentOut.model_validate(document)


def _request_context(request: Request) -> tuple[str | None, str | None]:
    return get_request_id(), hash_ip(client_ip(request))


@router.post("", response_model=DocumentCreated, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    request: Request,
    response: Response,
    session: DbSession,
    user: Annotated[User, Depends(_documents_guard)],
    file: Annotated[UploadFile, File()],
    title: Annotated[str, Form()],
    department: Annotated[str, Form()],
    sensitivity: Annotated[str, Form()],
    allowed_roles: Annotated[str, Form()],
) -> DocumentCreated:
    request_id, ip_hash = _request_context(request)
    document = await service.create_document(
        session,
        upload=file,
        title=title,
        department=department,
        sensitivity=sensitivity,
        allowed_roles=allowed_roles,
        actor=user,
        request_id=request_id,
        ip_hash=ip_hash,
    )
    response.headers["Location"] = f"{get_settings().api_prefix}/documents/{document.id}"
    return DocumentCreated(
        id=document.id,
        status=document.status,
        created_at=document.created_at,
    )


@router.get("", response_model=DocumentList)
async def list_documents(
    session: DbSession,
    user: Annotated[User, Depends(_documents_guard)],
    status_filter: Annotated[DocumentStatus | None, Query(alias="status")] = None,
    department: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    sensitivity: Annotated[SensitivityLevel | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentList:
    documents, total = await service.list_documents(
        session,
        status=status_filter,
        department=department,
        sensitivity=sensitivity,
        limit=limit,
        offset=offset,
    )
    return DocumentList(
        items=[_document_out(document) for document in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(
    document_id: uuid.UUID,
    session: DbSession,
    user: Annotated[User, Depends(_documents_guard)],
) -> DocumentOut:
    document = await service.get_document(session, document_id)
    return _document_out(document)


@router.patch("/{document_id}", response_model=DocumentOut)
async def patch_document(
    document_id: uuid.UUID,
    payload: DocumentPatch,
    request: Request,
    session: DbSession,
    user: Annotated[User, Depends(_documents_guard)],
) -> DocumentOut:
    request_id, ip_hash = _request_context(request)
    document = await service.patch_document(
        session,
        document_id=document_id,
        payload=payload,
        actor=user,
        request_id=request_id,
        ip_hash=ip_hash,
    )
    return _document_out(document)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    request: Request,
    session: DbSession,
    user: Annotated[User, Depends(_documents_guard)],
) -> None:
    request_id, ip_hash = _request_context(request)
    await service.archive_document(
        session,
        document_id=document_id,
        actor=user,
        request_id=request_id,
        ip_hash=ip_hash,
    )


@router.post(
    "/{document_id}/reindex",
    response_model=JobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reindex_document(
    document_id: uuid.UUID,
    request: Request,
    session: DbSession,
    user: Annotated[User, Depends(_documents_guard)],
) -> JobOut:
    request_id, ip_hash = _request_context(request)
    job = await service.reindex_document(
        session,
        document_id=document_id,
        actor=user,
        request_id=request_id,
        ip_hash=ip_hash,
    )
    return JobOut(job_id=job.id, document_id=job.document_id, status=job.status.value)


@router.get("/{document_id}/chunks/{chunk_id}", response_model=ChunkOut)
async def get_document_chunk(
    document_id: uuid.UUID,
    chunk_id: uuid.UUID,
    session: DbSession,
    user: CurrentUser,
) -> ChunkOut:
    chunk, document = await service.get_document_chunk(
        session,
        document_id=document_id,
        chunk_id=chunk_id,
        user=user,
    )
    return ChunkOut(
        chunk_id=chunk.id,
        document_id=document.id,
        title=document.title,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        section=chunk.section,
        snippet=service.chunk_snippet(chunk),
    )
