from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import hash_password, normalize_username
from app.models import (
    AuditEvent,
    Conversation,
    Document,
    DocumentStatus,
    Message,
    MessageRole,
    MessageStatus,
    RefreshToken,
    User,
    UserRole,
)
from app.modules.audit.service import record_audit
from app.schemas import (
    AdminUserCreate,
    AdminUserPatch,
    AuditOut,
    ChatCounts,
    ConversationCounts,
    DocumentCounts,
    LatencyStats,
    MetricsOut,
)

_RETRIEVAL_PERCENTILES = text(
    """
    SELECT
        percentile_cont(0.5) WITHIN GROUP (
            ORDER BY (metadata->>'retrieval_ms')::double precision
        ) AS p50,
        percentile_cont(0.95) WITHIN GROUP (
            ORDER BY (metadata->>'retrieval_ms')::double precision
        ) AS p95
    FROM audit_events
    WHERE action IN ('chat.queried', 'chat.insufficient_evidence')
      AND metadata ? 'retrieval_ms'
      AND metadata->>'retrieval_ms' ~ '^[0-9]+$'
    """
)

_ANSWER_PERCENTILES = text(
    """
    SELECT
        percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95
    FROM messages
    WHERE role = 'assistant'
      AND status IN ('answered', 'insufficient_evidence')
      AND latency_ms IS NOT NULL
    """
)


def _rounded(value: Any) -> int | None:
    if value is None:
        return None
    return max(0, round(float(value)))


async def metrics(session: AsyncSession) -> MetricsOut:
    active_documents = Document.archived_at.is_(None)
    status_rows = (
        await session.execute(
            select(Document.status, func.count())
            .where(active_documents)
            .group_by(Document.status)
        )
    ).all()
    by_status = {status: count for status, count in status_rows}
    total_documents = sum(by_status.values())
    documents = DocumentCounts(
        total=total_documents,
        indexed=by_status.get(DocumentStatus.indexed, 0),
        failed=by_status.get(DocumentStatus.failed, 0),
        pending=by_status.get(DocumentStatus.pending, 0),
    )

    total_conversations = await session.scalar(
        select(func.count())
        .select_from(Conversation)
        .where(Conversation.deleted_at.is_(None))
    )
    chat_rows = (
        await session.execute(
            select(Message.status, func.count())
            .where(Message.role == MessageRole.assistant)
            .group_by(Message.status)
        )
    ).all()
    chat_by_status = {status: count for status, count in chat_rows}
    chat = ChatCounts(
        answered=chat_by_status.get(MessageStatus.answered, 0),
        insufficient_evidence=chat_by_status.get(MessageStatus.insufficient_evidence, 0),
        errors=chat_by_status.get(MessageStatus.error, 0),
    )

    retrieval_row = (await session.execute(_RETRIEVAL_PERCENTILES)).one()
    answer_row = (await session.execute(_ANSWER_PERCENTILES)).one()
    latency = LatencyStats(
        retrieval_p50_ms=_rounded(retrieval_row.p50),
        retrieval_p95_ms=_rounded(retrieval_row.p95),
        answer_p50_ms=_rounded(answer_row.p50),
        answer_p95_ms=_rounded(answer_row.p95),
    )
    return MetricsOut(
        documents=documents,
        conversations=ConversationCounts(total=total_conversations or 0),
        chat=chat,
        latency=latency,
    )


async def list_users(
    session: AsyncSession, *, limit: int, offset: int
) -> tuple[list[User], int]:
    items = list(
        (
            await session.scalars(
                select(User).order_by(User.username, User.id).limit(limit).offset(offset)
            )
        ).all()
    )
    total = await session.scalar(select(func.count()).select_from(User))
    return items, total or 0


async def create_user(
    session: AsyncSession,
    *,
    payload: AdminUserCreate,
    actor: User,
    request_id: str | None,
    ip_hash: str | None,
) -> User:
    username = normalize_username(payload.username)
    if len(username) < 3:
        raise AppError(400, "VALIDATION_ERROR", "El nombre de usuario no es válido.")
    existing = await session.scalar(
        select(User.id).where(func.lower(User.username) == username)
    )
    if existing is not None:
        raise AppError(409, "USERNAME_TAKEN", "El nombre de usuario ya existe.")

    user = User(
        username=username,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    session.add(user)
    await session.flush()
    record_audit(
        session,
        action="user.created",
        outcome="success",
        actor=actor,
        resource_type="user",
        resource_id=user.id,
        request_id=request_id,
        ip_hash=ip_hash,
        metadata={"role": user.role.value},
    )
    await session.commit()
    await session.refresh(user)
    return user


async def _active_admin_count(session: AsyncSession) -> int:
    count = await session.scalar(
        select(func.count())
        .select_from(User)
        .where(User.role == UserRole.admin, User.is_active.is_(True))
    )
    return count or 0


async def patch_user(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    payload: AdminUserPatch,
    actor: User,
    request_id: str | None,
    ip_hash: str | None,
) -> User:
    target = await session.get(User, user_id)
    if target is None:
        raise AppError(404, "NOT_FOUND", "El recurso no existe.")

    new_role = payload.role if payload.role is not None else target.role
    new_active = payload.is_active if payload.is_active is not None else target.is_active
    is_active_admin = target.role is UserRole.admin and target.is_active
    will_be_active_admin = new_role is UserRole.admin and new_active
    removes_active_admin = is_active_admin and not will_be_active_admin
    if removes_active_admin and await _active_admin_count(session) <= 1:
        raise AppError(
            409,
            "LAST_ADMIN",
            "No se puede degradar o desactivar al último administrador activo.",
        )

    changed: dict[str, Any] = {}
    if new_role is not target.role:
        changed["role"] = {"old": target.role.value, "new": new_role.value}
        target.role = new_role
    if new_active != target.is_active:
        changed["is_active"] = {"old": target.is_active, "new": new_active}
        target.is_active = new_active
    password_changed = payload.password is not None
    if payload.password is not None:
        target.password_hash = hash_password(payload.password)

    if changed or password_changed:
        now = datetime.now(UTC)
        target.token_version += 1
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == target.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        if password_changed:
            changed["password_changed"] = True
        record_audit(
            session,
            action="user.updated",
            outcome="success",
            actor=actor,
            resource_type="user",
            resource_id=target.id,
            request_id=request_id,
            ip_hash=ip_hash,
            metadata={"changes": changed},
        )
        await session.commit()
        await session.refresh(target)
    return target


async def list_audit_events(
    session: AsyncSession,
    *,
    actor_id: uuid.UUID | None,
    action: str | None,
    outcome: str | None,
    from_: datetime | None,
    to: datetime | None,
    limit: int,
    offset: int,
) -> tuple[list[AuditOut], int]:
    conditions = []
    if actor_id is not None:
        conditions.append(AuditEvent.actor_id == actor_id)
    if action is not None:
        conditions.append(AuditEvent.action == action)
    if outcome is not None:
        conditions.append(AuditEvent.outcome == outcome)
    if from_ is not None:
        conditions.append(AuditEvent.created_at >= from_)
    if to is not None:
        conditions.append(AuditEvent.created_at <= to)

    events = list(
        (
            await session.scalars(
                select(AuditEvent)
                .where(*conditions)
                .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).all()
    )
    total = await session.scalar(
        select(func.count()).select_from(AuditEvent).where(*conditions)
    )
    items = [
        AuditOut(
            id=event.id,
            created_at=event.created_at,
            actor_id=event.actor_id,
            actor_role=event.actor_role,
            action=event.action,
            resource_type=event.resource_type,
            resource_id=event.resource_id,
            outcome=event.outcome,
            request_id=event.request_id,
            metadata=event.event_metadata,
        )
        for event in events
    ]
    return items, total or 0
