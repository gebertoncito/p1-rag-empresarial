from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import (
    Conversation,
    Document,
    DocumentChunk,
    DocumentStatus,
    Message,
    MessageCitation,
    MessageRole,
    MessageStatus,
    User,
    UserRole,
)
from app.modules.audit.service import record_audit
from app.schemas import (
    CitationOut,
    ConversationList,
    ConversationOut,
    ConversationSummary,
    MessageOut,
)


def _can_read(document: Document, role: UserRole) -> bool:
    return (
        document.status == DocumentStatus.indexed
        and document.archived_at is None
        and (role == UserRole.admin or role in document.allowed_roles)
    )


async def list_conversations(
    session: AsyncSession, *, user: User, limit: int, offset: int
) -> ConversationList:
    base = select(Conversation).where(
        Conversation.user_id == user.id, Conversation.deleted_at.is_(None)
    )
    total = await session.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = (
        await session.scalars(
            base.order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    return ConversationList(
        items=[
            ConversationSummary(
                id=item.id,
                title=item.title,
                created_at=item.created_at,
                updated_at=item.updated_at,
            )
            for item in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


async def get_conversation(
    session: AsyncSession, *, user: User, conversation_id: uuid.UUID
) -> ConversationOut:
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
            Conversation.deleted_at.is_(None),
        )
    )
    if conversation is None:
        raise AppError(404, "NOT_FOUND", "Conversación no encontrada.")

    messages = (
        await session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at, Message.id)
        )
    ).all()
    message_ids = [message.id for message in messages]
    citations = (
        (
            await session.scalars(
                select(MessageCitation)
                .where(MessageCitation.message_id.in_(message_ids))
                .order_by(MessageCitation.rank)
            )
        ).all()
        if message_ids
        else []
    )

    chunk_ids = [citation.chunk_id for citation in citations if citation.chunk_id]
    accessible: dict[uuid.UUID, Document] = {}
    if chunk_ids:
        rows = (
            await session.execute(
                select(DocumentChunk.id, Document)
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(DocumentChunk.id.in_(chunk_ids))
            )
        ).all()
        accessible = {
            chunk_id: document for chunk_id, document in rows if _can_read(document, user.role)
        }

    by_message: dict[uuid.UUID, list[CitationOut]] = {}
    for citation in citations:
        document = accessible.get(citation.chunk_id) if citation.chunk_id else None
        if document is None:
            by_message.setdefault(citation.message_id, []).append(
                CitationOut(
                    document_id=citation.document_id,
                    chunk_id=citation.chunk_id,
                    title=None,
                    page=citation.page,
                    section=citation.section,
                    snippet=None,
                    redacted=True,
                )
            )
        else:
            by_message.setdefault(citation.message_id, []).append(
                CitationOut(
                    document_id=document.id,
                    chunk_id=citation.chunk_id,
                    title=citation.document_title_snapshot,
                    page=citation.page,
                    section=citation.section,
                    snippet=citation.snippet_snapshot,
                )
            )

    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        messages=[
            MessageOut(
                id=message.id,
                role=message.role,
                content=message.content,
                status=message.status,
                created_at=message.created_at,
                citations=by_message.get(message.id, []),
            )
            for message in messages
        ],
    )


async def delete_conversation(
    session: AsyncSession,
    *,
    user: User,
    conversation_id: uuid.UUID,
    request_id: str | None,
    ip_hash: str | None,
) -> None:
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
            Conversation.deleted_at.is_(None),
        )
    )
    if conversation is None:
        raise AppError(404, "NOT_FOUND", "Conversación no encontrada.")
    record_audit(
        session,
        action="conversation.deleted",
        outcome="success",
        actor=user,
        resource_type="conversation",
        resource_id=conversation.id,
        request_id=request_id,
        ip_hash=ip_hash,
    )
    await session.delete(conversation)
    await session.commit()


def history_for_prompt(messages: list[Message], *, limit: int = 6) -> list[dict[str, str]]:
    recent = messages[-limit:]
    return [{"role": message.role.value, "content": message.content} for message in recent]


def new_conversation(user: User, question: str) -> Conversation:
    now = datetime.now(UTC)
    return Conversation(
        user_id=user.id,
        title=question.strip()[:120] or "Nueva conversación",
        created_at=now,
        updated_at=now,
    )


def user_message(conversation_id: uuid.UUID, question: str) -> Message:
    return Message(
        conversation_id=conversation_id,
        role=MessageRole.user,
        content=question,
        status=MessageStatus.answered,
    )
