from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings

API = "/api/v1"
PASSWORD = os.getenv("SEED_PASSWORD", "dev-password-12345")


def _login(
    client: TestClient,
    username: str = "ana.support",
    password: str = PASSWORD,
):
    return client.post(
        f"{API}/auth/login",
        json={"username": username, "password": password},
    )


def test_login_rejects_wrong_password(client: TestClient) -> None:
    client.cookies.clear()

    response = _login(client, password="contraseña-incorrecta")

    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_CREDENTIALS"


def test_login_rejects_unknown_user(client: TestClient) -> None:
    client.cookies.clear()

    response = _login(client, username="nadie.existe")

    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_CREDENTIALS"


def test_login_sets_refresh_cookie(client: TestClient) -> None:
    client.cookies.clear()

    response = _login(client)

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["user"]["username"] == "ana.support"
    assert body["expires_in"] > 0
    assert client.cookies.get(get_settings().refresh_cookie_name)


def test_login_rate_limit_blocks_after_failures(client: TestClient) -> None:
    client.cookies.clear()

    for _ in range(5):
        response = _login(client, username="rate.limit.user", password="mala-clave-123")
        assert response.status_code == 401

    blocked = _login(client, username="rate.limit.user", password="mala-clave-123")

    assert blocked.status_code == 429
    assert blocked.json()["code"] == "RATE_LIMITED"
    assert blocked.headers["Retry-After"] == "60"


def test_refresh_requires_cookie(client: TestClient) -> None:
    client.cookies.clear()

    response = client.post(f"{API}/auth/refresh")

    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_REQUIRED"


def test_refresh_rejects_unknown_origin(client: TestClient) -> None:
    client.cookies.clear()
    assert _login(client).status_code == 200

    response = client.post(f"{API}/auth/refresh", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


def test_refresh_rotates_cookie(client: TestClient) -> None:
    client.cookies.clear()
    assert _login(client).status_code == 200
    name = get_settings().refresh_cookie_name
    previous = client.cookies.get(name)

    response = client.post(f"{API}/auth/refresh")

    assert response.status_code == 200
    current = client.cookies.get(name)
    assert current
    assert current != previous


def test_refresh_reuse_revokes_family(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    client.cookies.clear()
    monkeypatch.setattr(get_settings(), "refresh_reuse_grace_seconds", 0.0)
    assert _login(client).status_code == 200
    name = get_settings().refresh_cookie_name
    previous = client.cookies.get(name)

    assert client.post(f"{API}/auth/refresh").status_code == 200
    rotated = client.cookies.get(name)

    client.cookies.clear()
    client.cookies.set(name, previous, path=f"{API}/auth")
    reused = client.post(f"{API}/auth/refresh")

    assert reused.status_code == 401
    assert reused.json()["code"] == "REFRESH_REUSED"

    client.cookies.clear()
    client.cookies.set(name, rotated, path=f"{API}/auth")
    after_reuse = client.post(f"{API}/auth/refresh")
    assert after_reuse.status_code == 401


def test_refresh_replay_within_grace_does_not_revoke_family(client: TestClient) -> None:
    client.cookies.clear()
    settings = get_settings()
    assert settings.refresh_reuse_grace_seconds > 0
    assert _login(client).status_code == 200
    name = settings.refresh_cookie_name
    previous = client.cookies.get(name)

    assert client.post(f"{API}/auth/refresh").status_code == 200
    rotated = client.cookies.get(name)
    assert rotated and rotated != previous

    # Otra pestaña que aún tenía la cookie anterior: no debe tumbar la sesión.
    client.cookies.clear()
    client.cookies.set(name, previous, path=f"{API}/auth")
    replay = client.post(f"{API}/auth/refresh")
    assert replay.status_code == 401
    assert replay.json()["code"] == "AUTH_REQUIRED"

    # La cookie rotada sigue siendo válida y puede seguir rotando.
    client.cookies.clear()
    client.cookies.set(name, rotated, path=f"{API}/auth")
    still_valid = client.post(f"{API}/auth/refresh")
    assert still_valid.status_code == 200
    assert still_valid.json()["access_token"]


def test_logout_revokes_refresh_token(client: TestClient) -> None:
    client.cookies.clear()
    assert _login(client).status_code == 200

    assert client.post(f"{API}/auth/logout").status_code == 204

    response = client.post(f"{API}/auth/refresh")
    assert response.status_code == 401


def test_logout_without_cookie_is_idempotent(client: TestClient) -> None:
    client.cookies.clear()

    assert client.post(f"{API}/auth/logout").status_code == 204


def test_inactive_user_cannot_login(
    client: TestClient,
    admin_headers: dict[str, str],
    user_factory,
) -> None:
    client.cookies.clear()
    created = user_factory("support_agent")

    patched = client.patch(
        f"{API}/admin/users/{created['id']}",
        json={"is_active": False},
        headers=admin_headers,
    )
    assert patched.status_code == 200

    response = _login(client, username=created["username"], password=created["password"])

    assert response.status_code == 403
    assert response.json()["code"] == "USER_DISABLED"


def test_me_returns_role_permissions(client: TestClient, auditor_headers: dict[str, str]) -> None:
    response = client.get(f"{API}/me", headers=auditor_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "auditor"
    assert "audit:read" in body["permissions"]
    assert "document:manage" not in body["permissions"]
