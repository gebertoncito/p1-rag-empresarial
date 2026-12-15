from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import signal

from app.core.logging import configure_logging
from app.modules.ingestion.service import default_worker_id, run_loop, run_once

logger = logging.getLogger(__name__)


async def _run(args: argparse.Namespace) -> int:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError, RuntimeError):  # pragma: no cover - Windows
            loop.add_signal_handler(sig, stop.set)

    worker_id = args.worker_id or default_worker_id()

    if args.once:
        processed = await run_once(worker_id=worker_id)
        logger.info("worker_once_done processed=%s worker_id=%s", processed, worker_id)
        return 0

    logger.info("worker_loop_started worker_id=%s interval=%s", worker_id, args.interval)
    await run_loop(
        worker_id=worker_id,
        interval_seconds=args.interval,
        should_stop=stop.is_set,
    )
    logger.info("worker_loop_stopped worker_id=%s", worker_id)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Worker de ingesta de documentos.")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Procesa como máximo un job y termina.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=5.0,
        help="Segundos de espera entre sondeos en modo loop (default: 5).",
    )
    parser.add_argument("--worker-id", default=None, help="Identificador del worker.")
    args = parser.parse_args(argv)

    configure_logging()
    try:
        return asyncio.run(_run(args))
    except KeyboardInterrupt:  # pragma: no cover - parada manual
        logger.info("worker_interrupted")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
