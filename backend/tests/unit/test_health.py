from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.v1 import health
from app.core.config import get_settings


class _FakeResponse:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


class _FakeClient:
    def __init__(self, *, status_code: int = 200, error: Exception | None = None) -> None:
        self._status_code = status_code
        self._error = error

    async def __aenter__(self) -> _FakeClient:
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def get(self, url: str) -> _FakeResponse:
        if self._error is not None:
            raise self._error
        return _FakeResponse(self._status_code)


def _patch_httpx(
    monkeypatch: pytest.MonkeyPatch, *, status_code: int = 200, error: Exception | None = None
) -> None:
    fake_module = SimpleNamespace(
        AsyncClient=lambda **_: _FakeClient(status_code=status_code, error=error),
        HTTPError=httpx.HTTPError,
    )
    monkeypatch.setattr(health, "httpx", fake_module)


def test_healthz(client: TestClient) -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz_ok_when_all_dependencies_are_up(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "llm_backend", "ollama")
    _patch_httpx(monkeypatch, status_code=200)

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "storage": "ok", "llm": "ok"},
    }


def test_readyz_fails_when_llm_is_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "llm_backend", "ollama")
    _patch_httpx(monkeypatch, error=httpx.ConnectError("no Ollama"))

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["checks"]["llm"] == "down"
    assert response.json()["status"] == "not_ready"


def test_readyz_fails_when_llm_returns_error_status(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "llm_backend", "ollama")
    _patch_httpx(monkeypatch, status_code=500)

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["checks"]["llm"] == "down"


def test_readyz_skips_llm_probe_for_non_ollama_backend(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "llm_backend", "fake")

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json()["checks"]["llm"] == "ok"
