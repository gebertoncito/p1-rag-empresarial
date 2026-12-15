from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.deps import DbSession, client_ip, require_roles
from app.core.request_id import get_request_id
from app.core.security import hash_ip
from app.models import User, UserRole
from app.modules.chat import service
from app.schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])

_chat_guard = require_roles(
    UserRole.support_agent,
    UserRole.cs_manager,
    UserRole.knowledge_admin,
    UserRole.admin,
)


@router.post("/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    request: Request,
    session: DbSession,
    user: Annotated[User, Depends(_chat_guard)],
) -> ChatResponse:
    return await service.answer_question(
        session,
        question=payload.question,
        conversation_id=payload.conversation_id,
        actor=user,
        request_id=get_request_id(),
        ip_hash=hash_ip(client_ip(request)),
    )
