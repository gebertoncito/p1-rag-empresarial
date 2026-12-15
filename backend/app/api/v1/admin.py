from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import DbSession, client_ip, require_roles
from app.core.request_id import get_request_id
from app.core.security import hash_ip
from app.models import User, UserRole
from app.modules.admin import service
from app.schemas import AdminUserCreate, AdminUserList, AdminUserOut, AdminUserPatch, MetricsOut

router = APIRouter(prefix="/admin", tags=["admin"])

_metrics_guard = require_roles(UserRole.cs_manager, UserRole.admin)
_users_guard = require_roles(UserRole.admin)


def _context(request: Request) -> tuple[str | None, str | None]:
    return get_request_id(), hash_ip(client_ip(request))


@router.get("/metrics", response_model=MetricsOut)
async def metrics(
    session: DbSession,
    user: Annotated[User, Depends(_metrics_guard)],
) -> MetricsOut:
    return await service.metrics(session)


@router.get("/users", response_model=AdminUserList)
async def list_users(
    session: DbSession,
    user: Annotated[User, Depends(_users_guard)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AdminUserList:
    users, total = await service.list_users(session, limit=limit, offset=offset)
    return AdminUserList(
        items=[AdminUserOut.model_validate(item) for item in users],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/users",
    response_model=AdminUserOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_user(
    payload: AdminUserCreate,
    request: Request,
    session: DbSession,
    user: Annotated[User, Depends(_users_guard)],
) -> AdminUserOut:
    request_id, ip_hash = _context(request)
    created = await service.create_user(
        session,
        payload=payload,
        actor=user,
        request_id=request_id,
        ip_hash=ip_hash,
    )
    return AdminUserOut.model_validate(created)


@router.patch("/users/{user_id}", response_model=AdminUserOut)
async def patch_user(
    user_id: uuid.UUID,
    payload: AdminUserPatch,
    request: Request,
    session: DbSession,
    user: Annotated[User, Depends(_users_guard)],
) -> AdminUserOut:
    request_id, ip_hash = _context(request)
    updated = await service.patch_user(
        session,
        user_id=user_id,
        payload=payload,
        actor=user,
        request_id=request_id,
        ip_hash=ip_hash,
    )
    return AdminUserOut.model_validate(updated)
