from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.api.deps import CurrentUser, DbSession, client_ip
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.request_id import get_request_id
from app.core.security import (
    create_access_token,
    hash_ip,
)
from app.models import User
from app.modules.audit.service import record_audit
from app.modules.auth.service import (
    authenticate_user,
    create_refresh_session,
    login_rate_limiter,
    permissions_for_role,
    revoke_refresh_token,
    rotate_refresh_token,
)
from app.schemas import LoginRequest, MeResponse, TokenResponse, UserPublic

router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(tags=["auth"])


def _cookie_path() -> str:
    return f"{get_settings().api_prefix}/auth"


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=raw_token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="strict",
        path=_cookie_path(),
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=_cookie_path(),
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite="strict",
    )


def _token_response(user: User) -> TokenResponse:
    settings = get_settings()
    return TokenResponse(
        access_token=create_access_token(
            user_id=user.id,
            role=user.role,
            token_version=user.token_version,
        ),
        expires_in=settings.access_token_minutes * 60,
        user=UserPublic.model_validate(user),
    )


def _validate_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin and origin not in get_settings().cors_origins:
        raise AppError(403, "FORBIDDEN", "Origen no permitido.")


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
) -> TokenResponse:
    settings = get_settings()
    ip = client_ip(request)
    ip_key = f"ip:{ip}"
    user_key = f"user:{payload.username.lower()}"

    login_rate_limiter.check(ip_key, settings.login_rate_limit_ip)
    login_rate_limiter.check(user_key, settings.login_rate_limit_user)

    try:
        user = await authenticate_user(
            session, username=payload.username, password=payload.password
        )
    except AppError as exc:
        login_rate_limiter.record_failure(ip_key)
        login_rate_limiter.record_failure(user_key)
        record_audit(
            session,
            action="auth.login",
            outcome="failure",
            request_id=get_request_id(),
            ip_hash=hash_ip(ip),
            metadata={"reason": exc.code},
        )
        await session.commit()
        raise

    raw_refresh = await create_refresh_session(
        session,
        user=user,
        user_agent=request.headers.get("user-agent"),
        ip_hash=hash_ip(ip),
    )
    record_audit(
        session,
        action="auth.login",
        outcome="success",
        actor=user,
        request_id=get_request_id(),
        ip_hash=hash_ip(ip),
    )
    await session.commit()

    login_rate_limiter.reset(ip_key)
    login_rate_limiter.reset(user_key)
    _set_refresh_cookie(response, raw_refresh)
    return _token_response(user)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    request: Request,
    response: Response,
    session: DbSession,
) -> TokenResponse:
    _validate_origin(request)
    settings = get_settings()
    raw_token = request.cookies.get(settings.refresh_cookie_name)
    if not raw_token:
        raise AppError(401, "AUTH_REQUIRED", "Sesión no válida o expirada.")

    ip = client_ip(request)
    user, raw_refresh = await rotate_refresh_token(
        session,
        raw_token=raw_token,
        user_agent=request.headers.get("user-agent"),
        ip_hash=hash_ip(ip),
        request_id=get_request_id(),
    )
    _set_refresh_cookie(response, raw_refresh)
    return _token_response(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    session: DbSession,
) -> None:
    _validate_origin(request)
    settings = get_settings()
    raw_token = request.cookies.get(settings.refresh_cookie_name)
    ip = client_ip(request)
    await revoke_refresh_token(
        session,
        raw_token=raw_token,
        request_id=get_request_id(),
        ip_hash=hash_ip(ip),
    )
    _clear_refresh_cookie(response)


@me_router.get("/me", response_model=MeResponse)
async def me(user: CurrentUser) -> MeResponse:
    return MeResponse(
        id=user.id,
        username=user.username,
        role=user.role,
        permissions=permissions_for_role(user.role),
    )
