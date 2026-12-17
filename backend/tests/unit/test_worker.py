from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest

from app.modules.ingestion import service
from app.workers import ingest


@pytest.fixture
def fake_jobs(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    calls: dict[str, Any] = {}

    async def fake_run_once(*, worker_id: str) -> int:
        calls["once"] = worker_id
        return 0

    async def fake_run_loop(*, worker_id: str, interval_seconds: float, should_stop: Any) -> None:
        calls["loop"] = (worker_id, interval_seconds)

    monkeypatch.setattr(ingest, "run_once", fake_run_once)
    monkeypatch.setattr(ingest, "run_loop", fake_run_loop)
    return calls


def test_main_once_runs_a_single_pass(fake_jobs: dict[str, Any]) -> None:
    exit_code = ingest.main(["--once", "--worker-id", "test-worker"])

    assert exit_code == 0
    assert fake_jobs["once"] == "test-worker"


def test_main_loop_uses_interval(fake_jobs: dict[str, Any]) -> None:
    exit_code = ingest.main(["--interval", "0.5", "--worker-id", "loop-worker"])

    assert exit_code == 0
    assert fake_jobs["loop"] == ("loop-worker", 0.5)


def test_main_generates_worker_id_by_default(fake_jobs: dict[str, Any]) -> None:
    exit_code = ingest.main(["--once"])

    assert exit_code == 0
    assert fake_jobs["once"]


def test_run_loop_survives_transient_errors(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls: dict[str, int] = {"count": 0}

    async def flaky_run_once(*_args: Any, worker_id: str) -> bool:
        calls["count"] += 1
        if calls["count"] == 1:
            raise ConnectionRefusedError("base de datos no disponible")
        return False

    monkeypatch.setattr(service, "run_once", flaky_run_once)

    with caplog.at_level(logging.ERROR):
        asyncio.run(
            service.run_loop(
                worker_id="loop-worker",
                interval_seconds=0.01,
                should_stop=lambda: calls["count"] >= 2,
            )
        )

    assert calls["count"] == 2
    assert any(
        record.getMessage().startswith("worker_iteration_failed") for record in caplog.records
    )
