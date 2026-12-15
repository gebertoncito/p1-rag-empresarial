from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import get_settings

API = "/api/v1"


def test_metrics_allowed_only_for_manager_and_admin(
    client: TestClient,
    manager_headers: dict[str, str],
    admin_headers: dict[str, str],
    support_headers: dict[str, str],
    knowledge_headers: dict[str, str],
    auditor_headers: dict[str, str],
) -> None:
    manager = client.get(f"{API}/admin/metrics", headers=manager_headers)
    assert manager.status_code == 200, manager.text
    body = manager.json()
    assert set(body) == {"documents", "conversations", "chat", "latency"}
    assert set(body["documents"]) == {"total", "indexed", "failed", "pending"}
    assert set(body["chat"]) == {"answered", "insufficient_evidence", "errors"}
    assert set(body["latency"]) == {
        "retrieval_p50_ms",
        "retrieval_p95_ms",
        "answer_p50_ms",
        "answer_p95_ms",
    }
    assert body["documents"]["total"] >= 0
    assert "title" not in body["documents"]

    assert client.get(f"{API}/admin/metrics", headers=admin_headers).status_code == 200
    for headers in (support_headers, knowledge_headers, auditor_headers):
        denied = client.get(f"{API}/admin/metrics", headers=headers)
        assert denied.status_code == 403
        assert denied.json()["code"] == "FORBIDDEN"


def test_admin_users_list_hides_password_hash(
    client: TestClient,
    admin_headers: dict[str, str],
    support_headers: dict[str, str],
) -> None:
    response = client.get(f"{API}/admin/users", headers=admin_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] >= 5
    assert body["items"]
    for item in body["items"]:
        assert "password_hash" not in item
        assert set(item) == {
            "id",
            "username",
            "role",
            "is_active",
            "created_at",
            "last_login_at",
        }

    denied = client.get(f"{API}/admin/users", headers=support_headers)
    assert denied.status_code == 403


def test_admin_creates_user_and_rejects_duplicate(
    client: TestClient,
    admin_headers: dict[str, str],
    user_factory: Callable[..., dict[str, Any]],
) -> None:
    user = user_factory("support_agent")
    created = client.get(
        f"{API}/admin/users",
        headers=admin_headers,
        params={"limit": 100},
    )
    assert created.status_code == 200
    items = {item["username"]: item for item in created.json()["items"]}
    assert user["username"] in items
    body = items[user["username"]]
    assert body["role"] == "support_agent"
    assert body["is_active"] is True
    assert "password_hash" not in body

    duplicate = client.post(
        f"{API}/admin/users",
        headers=admin_headers,
        json={
            "username": user["username"].upper(),
            "password": user["password"],
            "role": "support_agent",
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "USERNAME_TAKEN"


def test_role_change_revokes_access_and_refresh_tokens(
    client: TestClient,
    admin_headers: dict[str, str],
    user_factory: Callable[..., dict[str, Any]],
) -> None:
    user = user_factory("support_agent")
    login = client.post(
        f"{API}/auth/login",
        json={"username": user["username"], "password": user["password"]},
    )
    assert login.status_code == 200
    refresh_token = login.cookies.get(get_settings().refresh_cookie_name)
    assert refresh_token

    me = client.get(f"{API}/me", headers=user["headers"])
    assert me.status_code == 200
    assert me.json()["role"] == "support_agent"

    updated = client.patch(
        f"{API}/admin/users/{user['id']}",
        headers=admin_headers,
        json={"role": "cs_manager"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["role"] == "cs_manager"

    stale = client.get(f"{API}/me", headers=user["headers"])
    assert stale.status_code == 401
    assert stale.json()["code"] == "AUTH_REQUIRED"

    client.cookies.clear()
    client.cookies.set(get_settings().refresh_cookie_name, refresh_token)
    refreshed = client.post(f"{API}/auth/refresh")
    assert refreshed.status_code == 401
    assert refreshed.json()["code"] == "AUTH_REQUIRED"
    client.cookies.clear()

    relogin = client.post(
        f"{API}/auth/login",
        json={"username": user["username"], "password": user["password"]},
    )
    assert relogin.status_code == 200
    assert relogin.json()["user"]["role"] == "cs_manager"


def test_last_active_admin_cannot_be_demoted_or_deactivated(
    client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    me = client.get(f"{API}/me", headers=admin_headers)
    assert me.status_code == 200
    admin_id = me.json()["id"]

    demote = client.patch(
        f"{API}/admin/users/{admin_id}",
        headers=admin_headers,
        json={"role": "support_agent"},
    )
    assert demote.status_code == 409
    assert demote.json()["code"] == "LAST_ADMIN"

    deactivate = client.patch(
        f"{API}/admin/users/{admin_id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert deactivate.status_code == 409
    assert deactivate.json()["code"] == "LAST_ADMIN"

    still_admin = client.get(f"{API}/me", headers=admin_headers)
    assert still_admin.status_code == 200
    assert still_admin.json()["role"] == "admin"
    assert still_admin.json()["permissions"]


def test_password_change_revokes_sessions(
    client: TestClient,
    admin_headers: dict[str, str],
    user_factory: Callable[..., dict[str, Any]],
) -> None:
    user = user_factory("support_agent")
    changed = client.patch(
        f"{API}/admin/users/{user['id']}",
        headers=admin_headers,
        json={"password": "new-test-password-12345"},
    )
    assert changed.status_code == 200, changed.text

    stale = client.get(f"{API}/me", headers=user["headers"])
    assert stale.status_code == 401

    old_login = client.post(
        f"{API}/auth/login",
        json={"username": user["username"], "password": user["password"]},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        f"{API}/auth/login",
        json={"username": user["username"], "password": "new-test-password-12345"},
    )
    assert new_login.status_code == 200


def test_audit_listing_permissions_and_shape(
    client: TestClient,
    admin_headers: dict[str, str],
    auditor_headers: dict[str, str],
    support_headers: dict[str, str],
    knowledge_headers: dict[str, str],
) -> None:
    for headers in (admin_headers, auditor_headers):
        response = client.get(f"{API}/audit", headers=headers, params={"limit": 5})
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body) == {"items", "total", "limit", "offset"}
        assert body["limit"] == 5
        for item in body["items"]:
            assert "ip_hash" not in item
            assert isinstance(item["metadata"], dict)
            assert set(item) == {
                "id",
                "created_at",
                "actor_id",
                "actor_role",
                "action",
                "resource_type",
                "resource_id",
                "outcome",
                "request_id",
                "metadata",
            }

    for headers in (support_headers, knowledge_headers):
        denied = client.get(f"{API}/audit", headers=headers)
        assert denied.status_code == 403


def test_audit_filters_by_action_and_outcome(
    client: TestClient,
    admin_headers: dict[str, str],
) -> None:
    filters = {"action": "auth.login", "outcome": "success", "limit": 100}
    response = client.get(f"{API}/audit", headers=admin_headers, params=filters)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] >= 1
    assert body["items"]
    assert all(item["action"] == "auth.login" for item in body["items"])
    assert all(item["outcome"] == "success" for item in body["items"])

    future = client.get(
        f"{API}/audit",
        headers=admin_headers,
        params={"from": "2999-01-01T00:00:00Z"},
    )
    assert future.status_code == 200
    assert future.json()["total"] == 0
