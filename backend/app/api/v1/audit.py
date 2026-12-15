from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DbSession, require_roles
from app.models import User, UserRole
from app.modules.admin import service
from app.schemas import AuditList

router = APIRouter(prefix="/audit", tags=["audit"])

_audit_guard = require_roles(UserRole.auditor, UserRole.admin)


@router.get("", response_model=AuditList)
async def list_audit(
    session: DbSession,
    user: Annotated[User, Depends(_audit_guard)],
    actor_id: Annotated[uuid.UUID | None, Query()] = None,
    action: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
    outcome: Annotated[str | None, Query(min_length=1, max_length=20)] = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditList:
    items, total = await service.list_audit_events(
        session,
        actor_id=actor_id,
        action=action,
        outcome=outcome,
        from_=from_,
        to=to,
        limit=limit,
        offset=offset,
    )
    return AuditList(items=items, total=total, limit=limit, offset=offset)
