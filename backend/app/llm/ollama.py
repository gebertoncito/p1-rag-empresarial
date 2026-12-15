from __future__ import annotations

from functools import lru_cache

import httpx

from app.core.config import get_settings
from app.core.errors import AppError
from app.llm.prompts import ANSWER_SCHEMA


class OllamaLLM:
    def __init__(self) -> None:
        settings = get_settings()
        self._base_url = settings.ollama_base_url.rstrip("/")
        self._model = settings.ollama_model
        self._timeout = settings.llm_timeout_seconds

    async def generate(self, *, system: str, prompt: str) -> str:
        payload = {
            "model": self._model,
            "system": system,
            "prompt": prompt,
            "stream": False,
            "format": ANSWER_SCHEMA,
            "options": {"temperature": 0.1, "num_predict": 700},
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(f"{self._base_url}/api/generate", json=payload)
        except httpx.HTTPError as exc:
            raise AppError(503, "LLM_UNAVAILABLE", "El modelo no está disponible.") from exc
        if response.status_code != 200:
            raise AppError(503, "LLM_UNAVAILABLE", "El modelo no está disponible.")
        data = response.json()
        text = data.get("response")
        if not isinstance(text, str) or not text.strip():
            raise AppError(503, "LLM_UNAVAILABLE", "El modelo devolvió una respuesta vacía.")
        return text


@lru_cache
def get_llm_provider() -> OllamaLLM:
    settings = get_settings()
    if settings.llm_backend != "ollama":
        raise RuntimeError(f"LLM backend no soportado: {settings.llm_backend}")
    return OllamaLLM()
