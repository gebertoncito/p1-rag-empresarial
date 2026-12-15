from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEvent, User, UserRole


def record_audit(
    session: AsyncSession,
    *,
    action: str,
    outcome: str,
    actor: User | None = None,
    actor_role: UserRole | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    request_id: str | None = None,
    ip_hash: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    """Añade un evento de auditoría a la transacción actual, sin hacer commit."""
    event = AuditEvent(
        actor_id=actor.id if actor is not None else None,
        actor_role=actor.role if actor is not None else actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        request_id=request_id,
        ip_hash=ip_hash,
        event_metadata=metadata or {},
    )
    session.add(event)
    return event
