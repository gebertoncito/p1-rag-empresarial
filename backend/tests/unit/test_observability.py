import json
import logging
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import install_exception_handlers
from app.core.logging import JsonFormatter


def test_json_formatter_includes_traceback() -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        exc_info = sys.exc_info()

    record = logging.LogRecord(
        "test",
        logging.ERROR,
        __file__,
        1,
        "fallo controlado",
        None,
        exc_info,
    )
    payload = json.loads(JsonFormatter().format(record))

    assert payload["exception"] == "RuntimeError"
    assert "RuntimeError: boom" in payload["traceback"]


def test_unexpected_error_is_logged_with_envelope(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = FastAPI()
    install_exception_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("boom")

    client = TestClient(app, raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR):
        response = client.get("/boom")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "INTERNAL_ERROR"
    records = caplog.records
    assert any(
        record.getMessage().startswith("unhandled_error") and record.exc_info for record in records
    )
