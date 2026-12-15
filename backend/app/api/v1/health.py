from __future__ import annotations

from pathlib import Path
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(session: Annotated[AsyncSession, Depends(get_session)]) -> JSONResponse:
    settings = get_settings()
    checks: dict[str, str] = {}

    try:
        await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "down"

    docs_dir = Path(settings.documents_dir)
    try:
        docs_dir.mkdir(parents=True, exist_ok=True)
        checks["storage"] = "ok" if docs_dir.is_dir() else "down"
    except OSError:
        checks["storage"] = "down"

    if settings.llm_backend == "ollama":
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                response = await client.get(f"{settings.ollama_base_url}/api/tags")
            checks["llm"] = "ok" if response.status_code == 200 else "down"
        except httpx.HTTPError:
            checks["llm"] = "down"
    else:
        checks["llm"] = "ok"

    ready = all(value == "ok" for value in checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not_ready", "checks": checks},
    )
