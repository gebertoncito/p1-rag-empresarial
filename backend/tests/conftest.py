from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modules.auth.service import login_rate_limiter
from app.modules.chat.service import chat_rate_limiter
from tests.helpers import cleanup_documents, cleanup_users

API = "/api/v1"
SEED_PASSWORD = os.getenv("SEED_PASSWORD", "dev-password-12345")


@pytest.fixture(autouse=True)
def reset_rate_limiters() -> Iterator[None]:
    login_rate_limiter.reset_all()
    chat_rate_limiter.reset_all()
    yield
    login_rate_limiter.reset_all()
    chat_rate_limiter.reset_all()


@pytest.fixture(scope="session", autouse=True)
def isolated_documents(request: pytest.FixtureRequest) -> Iterator[None]:
    # Los tests unitarios no deben depender de PostgreSQL: solo se limpia
    # cuando la sesión incluye tests de integración.
    def is_unit(item: pytest.Item) -> bool:
        return "/tests/unit/" in str(item.path).replace("\\", "/")

    if all(is_unit(item) for item in request.session.items):
        yield
        return
    cleanup_documents()
    yield
    cleanup_documents()


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def _login(client: TestClient, username: str) -> dict[str, str]:
    response = client.post(
        f"{API}/auth/login",
        json={"username": username, "password": SEED_PASSWORD},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="session")
def admin_headers(client: TestClient) -> dict[str, str]:
    return _login(client, "admin")


@pytest.fixture(scope="session")
def knowledge_headers(client: TestClient) -> dict[str, str]:
    return _login(client, "karla.knowledge")


@pytest.fixture(scope="session")
def support_headers(client: TestClient) -> dict[str, str]:
    return _login(client, "ana.support")


@pytest.fixture(scope="session")
def manager_headers(client: TestClient) -> dict[str, str]:
    return _login(client, "carla.manager")


@pytest.fixture(scope="session")
def auditor_headers(client: TestClient) -> dict[str, str]:
    return _login(client, "arturo.auditor")


@pytest.fixture
def user_factory(
    client: TestClient, admin_headers: dict[str, str]
) -> Iterator[Callable[[str], dict[str, Any]]]:
    created: list[uuid.UUID] = []

    def create(role: str = "support_agent") -> dict[str, Any]:
        login_rate_limiter.reset_all()
        username = f"test.{role}.{uuid.uuid4().hex[:12]}"
        password = "test-password-12345"
        response = client.post(
            f"{API}/admin/users",
            headers=admin_headers,
            json={"username": username, "password": password, "role": role},
        )
        assert response.status_code == 201, response.text
        user_id = uuid.UUID(response.json()["id"])
        created.append(user_id)
        login = client.post(
            f"{API}/auth/login",
            json={"username": username, "password": password},
        )
        assert login.status_code == 200, login.text
        return {
            "id": user_id,
            "username": username,
            "password": password,
            "role": role,
            "headers": {
                "Authorization": f"Bearer {login.json()['access_token']}",
            },
        }

    yield create
    cleanup_users(created)
