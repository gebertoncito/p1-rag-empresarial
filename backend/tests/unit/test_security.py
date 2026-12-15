from __future__ import annotations

import uuid

import jwt
import pytest

from app.core.security import (
    create_access_token,
    decode_access_token,
    dummy_password_hash,
    hash_ip,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    normalize_username,
    refresh_expiry,
    verify_password,
)
from app.models import UserRole


def test_normalize_username() -> None:
    assert normalize_username("  Ana.Support  ") == "ana.support"


def test_password_hash_and_verify() -> None:
    password_hash = hash_password("una-contraseña-segura")

    assert password_hash != "una-contraseña-segura"
    assert verify_password("una-contraseña-segura", password_hash)
    assert not verify_password("otra-contraseña", password_hash)
    assert not verify_password("x", dummy_password_hash())


def test_access_token_roundtrip() -> None:
    user_id = uuid.uuid4()
    token = create_access_token(
        user_id=user_id, role=UserRole.support_agent, token_version=3
    )

    payload = decode_access_token(token)

    assert payload["sub"] == str(user_id)
    assert payload["role"] == "support_agent"
    assert payload["token_version"] == 3
    assert payload["iss"] == "p1-rag"
    assert payload["aud"] == "p1-rag-web"


def test_access_token_rejects_tampering() -> None:
    token = create_access_token(
        user_id=uuid.uuid4(), role=UserRole.admin, token_version=1
    )

    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(f"{token}x")


def test_refresh_token_generation_and_hash() -> None:
    first = new_refresh_token()
    second = new_refresh_token()

    assert first != second
    assert len(first) >= 40
    assert len(hash_refresh_token(first)) == 64
    assert hash_refresh_token(first) == hash_refresh_token(first)
    assert refresh_expiry() > refresh_expiry().replace(year=2000)


def test_hash_ip_is_stable_and_salted() -> None:
    assert hash_ip("127.0.0.1") == hash_ip("127.0.0.1")
    assert hash_ip("127.0.0.1") != hash_ip("127.0.0.2")
    assert hash_ip(None) is None
