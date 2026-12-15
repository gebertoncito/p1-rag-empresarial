from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.deps import DbSession, require_roles
from app.core.request_id import get_request_id
from app.core.security import hash_ip
from app.models import User, UserRole
from app.modules.conversations import service
from app.schemas import ConversationList, ConversationOut

router = APIRouter(prefix="/conversations", tags=["conversations"])

_conversations_guard = require_roles(
    UserRole.support_agent,
    UserRole.cs_manager,
    UserRole.knowledge_admin,
    UserRole.admin,
)


@router.get("", response_model=ConversationList)
async def list_conversations(
    session: DbSession,
    user: Annotated[User, Depends(_conversations_guard)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationList:
    return await service.list_conversations(
        session, user=user, limit=limit, offset=offset
    )


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: uuid.UUID,
    session: DbSession,
    user: Annotated[User, Depends(_conversations_guard)],
) -> ConversationOut:
    return await service.get_conversation(
        session, conversation_id=conversation_id, user=user
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    session: DbSession,
    user: Annotated[User, Depends(_conversations_guard)],
) -> None:
    ip = request.client.host if request.client else None
    await service.delete_conversation(
        session,
        conversation_id=conversation_id,
        user=user,
        request_id=get_request_id(),
        ip_hash=hash_ip(ip),
    )
