from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import (
    dummy_password_hash,
    hash_refresh_token,
    new_refresh_token,
    normalize_username,
    refresh_expiry,
    verify_password,
)
from app.models import RefreshToken, User, UserRole
from app.modules.audit.service import record_audit


class LoginRateLimiter:
    """Límite en memoria; suficiente para una sola réplica en el MVP."""

    def __init__(self) -> None:
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, window_seconds: int = 60) -> None:
        cutoff = time.monotonic() - window_seconds
        attempts = self._attempts[key]
        while attempts and attempts[0] < cutoff:
            attempts.popleft()

    def check(self, key: str, limit: int) -> None:
        self._prune(key)
        if len(self._attempts[key]) >= limit:
            raise AppError(
                429,
                "RATE_LIMITED",
                "Demasiados intentos. Inténtalo de nuevo más tarde.",
                headers={"Retry-After": "60"},
            )

    def record_failure(self, key: str) -> None:
        self._attempts[key].append(time.monotonic())

    def reset(self, key: str) -> None:
        self._attempts.pop(key, None)

    def reset_all(self) -> None:
        self._attempts.clear()


login_rate_limiter = LoginRateLimiter()


async def authenticate_user(session: AsyncSession, *, username: str, password: str) -> User:
    normalized = normalize_username(username)
    user = await session.scalar(select(User).where(func.lower(User.username) == normalized))

    if user is None:
        verify_password(password, dummy_password_hash())
        raise AppError(401, "INVALID_CREDENTIALS", "Usuario o contraseña incorrectos.")

    if not verify_password(password, user.password_hash):
        raise AppError(401, "INVALID_CREDENTIALS", "Usuario o contraseña incorrectos.")

    if not user.is_active:
        raise AppError(403, "USER_DISABLED", "La cuenta está desactivada.")

    user.last_login_at = datetime.now(UTC)
    await session.flush()
    return user


async def create_refresh_session(
    session: AsyncSession,
    *,
    user: User,
    user_agent: str | None,
    ip_hash: str | None,
    family_id: uuid.UUID | None = None,
) -> str:
    raw_token = new_refresh_token()
    token = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(raw_token),
        family_id=family_id or uuid.uuid4(),
        expires_at=refresh_expiry(),
        user_agent=(user_agent or "")[:500] or None,
        ip_hash=ip_hash,
    )
    session.add(token)
    await session.flush()
    return raw_token


async def rotate_refresh_token(
    session: AsyncSession,
    *,
    raw_token: str,
    user_agent: str | None,
    ip_hash: str | None,
    request_id: str | None,
) -> tuple[User, str]:
    token_hash = hash_refresh_token(raw_token)
    token = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
    )
    if token is None:
        raise AppError(401, "AUTH_REQUIRED", "Sesión no válida o expirada.")

    now = datetime.now(UTC)

    if token.revoked_at is not None:
        if token.replaced_by_id is not None:
            grace = timedelta(seconds=get_settings().refresh_reuse_grace_seconds)
            if grace > timedelta(0) and now - token.revoked_at <= grace:
                record_audit(
                    session,
                    action="auth.refresh",
                    outcome="failure",
                    actor_role=None,
                    request_id=request_id,
                    ip_hash=ip_hash,
                    metadata={"reason": "refresh_race"},
                )
                await session.commit()
                raise AppError(401, "AUTH_REQUIRED", "Sesión no válida o expirada.")
            family = await session.scalars(
                select(RefreshToken)
                .where(RefreshToken.family_id == token.family_id)
                .with_for_update()
            )
            for member in family:
                if member.revoked_at is None:
                    member.revoked_at = now
            record_audit(
                session,
                action="auth.refresh",
                outcome="failure",
                actor_role=None,
                request_id=request_id,
                ip_hash=ip_hash,
                metadata={"reason": "refresh_reused"},
            )
            await session.commit()
            raise AppError(401, "REFRESH_REUSED", "Sesión revocada por seguridad.")
        raise AppError(401, "AUTH_REQUIRED", "Sesión no válida o expirada.")

    if token.expires_at <= now:
        token.revoked_at = now
        await session.commit()
        raise AppError(401, "AUTH_REQUIRED", "Sesión no válida o expirada.")

    user = await session.get(User, token.user_id)
    if user is None or not user.is_active:
        token.revoked_at = now
        await session.commit()
        raise AppError(401, "AUTH_REQUIRED", "Sesión no válida o expirada.")

    raw_new = await create_refresh_session(
        session,
        user=user,
        user_agent=user_agent,
        ip_hash=ip_hash,
        family_id=token.family_id,
    )
    new_token = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_new))
    )
    if new_token is None:
        raise AppError(500, "INTERNAL_ERROR", "No se pudo renovar la sesión.")

    token.revoked_at = now
    token.replaced_by_id = new_token.id
    token.last_used_at = now

    record_audit(
        session,
        action="auth.refresh",
        outcome="success",
        actor=user,
        request_id=request_id,
        ip_hash=ip_hash,
    )
    await session.commit()
    return user, raw_new


async def revoke_refresh_token(
    session: AsyncSession,
    *,
    raw_token: str | None,
    request_id: str | None,
    ip_hash: str | None,
) -> None:
    if raw_token:
        token = await session.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_token))
        )
        if token is not None and token.revoked_at is None:
            token.revoked_at = datetime.now(UTC)
            user = await session.get(User, token.user_id)
            record_audit(
                session,
                action="auth.logout",
                outcome="success",
                actor=user,
                request_id=request_id,
                ip_hash=ip_hash,
            )
            await session.commit()


def permissions_for_role(role: UserRole) -> list[str]:
    if role is UserRole.admin:
        return [
            "admin:all",
            "audit:read",
            "chat:ask",
            "conversation:own",
            "document:manage",
            "metrics:read",
        ]
    if role is UserRole.knowledge_admin:
        return ["chat:ask", "conversation:own", "document:manage"]
    if role is UserRole.cs_manager:
        return ["chat:ask", "conversation:own", "metrics:read"]
    if role is UserRole.auditor:
        return ["audit:read", "metrics:read"]
    return ["chat:ask", "conversation:own"]
