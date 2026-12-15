from __future__ import annotations

from typing import Any

import pytest

from app.workers import ingest


@pytest.fixture
def fake_jobs(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    calls: dict[str, Any] = {}

    async def fake_run_once(*, worker_id: str) -> int:
        calls["once"] = worker_id
        return 0

    async def fake_run_loop(
        *, worker_id: str, interval_seconds: float, should_stop: Any
    ) -> None:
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
