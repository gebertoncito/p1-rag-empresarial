from __future__ import annotations

from typing import Protocol


class LLMProvider(Protocol):
    async def generate(self, *, system: str, prompt: str) -> str: ...
