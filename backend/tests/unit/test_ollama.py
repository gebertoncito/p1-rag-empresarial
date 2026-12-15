from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.core.errors import AppError
from app.llm import ollama as ollama_module
from app.llm.ollama import OllamaLLM, get_llm_provider


class _FakeResponse:
    def __init__(self, status_code: int, payload: object) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> object:
        return self._payload


class _FakeClient:
    def __init__(
        self, *, response: _FakeResponse | None = None, error: Exception | None = None
    ) -> None:
        self._response = response
        self._error = error

    async def __aenter__(self) -> _FakeClient:
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False

    async def post(self, url: str, json: dict[str, object]) -> _FakeResponse:
        if self._error is not None:
            raise self._error
        assert self._response is not None
        return self._response


def _settings(**overrides: object) -> SimpleNamespace:
    base = {
        "ollama_base_url": "http://ollama:11434/",
        "ollama_model": "qwen2.5:3b",
        "llm_timeout_seconds": 5.0,
        "llm_backend": "ollama",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.fixture(autouse=True)
def _fake_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ollama_module, "get_settings", lambda: _settings())
    get_llm_provider.cache_clear()


def _patch(monkeypatch: pytest.MonkeyPatch, client: _FakeClient) -> None:
    monkeypatch.setattr(ollama_module.httpx, "AsyncClient", lambda **_: client)


def test_generate_returns_text(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(
        monkeypatch,
        _FakeClient(response=_FakeResponse(200, {"response": '{"answer": "hola"}'})),
    )
    llm = OllamaLLM()

    result = asyncio.run(llm.generate(system="s", prompt="p"))

    assert result == '{"answer": "hola"}'
    assert llm._base_url == "http://ollama:11434"
    assert llm._model == "qwen2.5:3b"
    assert llm._timeout == 5.0


def test_generate_raises_when_transport_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(monkeypatch, _FakeClient(error=httpx.ConnectError("down")))
    llm = OllamaLLM()

    with pytest.raises(AppError) as error:
        asyncio.run(llm.generate(system="s", prompt="p"))

    assert error.value.status_code == 503
    assert error.value.code == "LLM_UNAVAILABLE"


def test_generate_raises_on_non_200(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(monkeypatch, _FakeClient(response=_FakeResponse(500, {})))
    llm = OllamaLLM()

    with pytest.raises(AppError) as error:
        asyncio.run(llm.generate(system="s", prompt="p"))

    assert error.value.code == "LLM_UNAVAILABLE"


def test_generate_raises_on_empty_response(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(monkeypatch, _FakeClient(response=_FakeResponse(200, {"response": "   "})))
    llm = OllamaLLM()

    with pytest.raises(AppError) as error:
        asyncio.run(llm.generate(system="s", prompt="p"))

    assert error.value.code == "LLM_UNAVAILABLE"


def test_generate_raises_on_non_string_response(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(monkeypatch, _FakeClient(response=_FakeResponse(200, {"response": None})))
    llm = OllamaLLM()

    with pytest.raises(AppError):
        asyncio.run(llm.generate(system="s", prompt="p"))


def test_get_llm_provider_rejects_unknown_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ollama_module, "get_settings", lambda: _settings(llm_backend="other"))

    with pytest.raises(RuntimeError):
        get_llm_provider()


def test_get_llm_provider_builds_ollama() -> None:
    provider = get_llm_provider()

    assert isinstance(provider, OllamaLLM)
