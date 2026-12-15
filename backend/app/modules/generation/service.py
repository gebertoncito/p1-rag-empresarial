from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, ValidationError

from app.core.config import get_settings
from app.core.errors import AppError
from app.llm.base import LLMProvider
from app.llm.ollama import get_llm_provider
from app.llm.prompts import STRICT_SUFFIX, SYSTEM_PROMPT, build_prompt
from app.modules.documents.extraction import normalize_for_search
from app.modules.retrieval.service import RetrievedChunk


class _CitationPayload(BaseModel):
    chunk_id: str
    quote: str = Field(min_length=1, max_length=1000)


class _AnswerPayload(BaseModel):
    status: str
    answer: str = ""
    citations: list[_CitationPayload] = Field(default_factory=list)


@dataclass(slots=True)
class GeneratedCitation:
    chunk: RetrievedChunk
    quote: str


@dataclass(slots=True)
class GeneratedAnswer:
    status: str
    answer: str
    citations: list[GeneratedCitation] = field(default_factory=list)


def _extract_json(raw: str) -> dict:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("JSON object not found")
    parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("JSON root must be an object")
    return parsed


def _normalize_text(text: str) -> str:
    return " ".join(normalize_for_search(text).split())


def _validate(
    payload: _AnswerPayload, chunks: list[RetrievedChunk]
) -> GeneratedAnswer:
    if payload.status not in {"answered", "insufficient_evidence"}:
        raise ValueError("invalid status")

    if payload.status == "insufficient_evidence":
        return GeneratedAnswer(status="insufficient_evidence", answer="")

    answer = payload.answer.strip()
    if not answer:
        raise ValueError("empty answer")
    if len(answer.split()) > get_settings().max_answer_words:
        raise ValueError("answer too long")
    if not payload.citations:
        raise ValueError("answered without citations")
    if len(payload.citations) > get_settings().max_citations:
        raise ValueError("too many citations")

    by_id = {str(chunk.chunk_id): chunk for chunk in chunks}
    citations: list[GeneratedCitation] = []
    seen: set[str] = set()

    for item in payload.citations:
        chunk = by_id.get(item.chunk_id)
        if chunk is None or item.chunk_id in seen:
            raise ValueError("citation does not resolve to retrieved chunk")
        seen.add(item.chunk_id)
        quote = item.quote.strip()
        if not quote or _normalize_text(quote) not in _normalize_text(chunk.content):
            raise ValueError("citation quote not found in chunk")
        citations.append(GeneratedCitation(chunk=chunk, quote=quote))

    return GeneratedAnswer(status="answered", answer=answer, citations=citations)


async def generate_answer(
    *,
    question: str,
    chunks: list[RetrievedChunk],
    history: list[tuple[str, str]] | None = None,
    provider: LLMProvider | None = None,
) -> GeneratedAnswer:
    if not chunks:
        return GeneratedAnswer(status="insufficient_evidence", answer="")

    llm = provider or get_llm_provider()
    base_prompt = build_prompt(question=question, chunks=chunks, history=history or [])

    for strict in (False, True):
        prompt = base_prompt + (STRICT_SUFFIX if strict else "")
        raw = await llm.generate(system=SYSTEM_PROMPT, prompt=prompt)
        try:
            payload = _AnswerPayload.model_validate(_extract_json(raw))
            return _validate(payload, chunks)
        except (ValueError, ValidationError):
            if strict:
                break

    raise AppError(
        status_code=502,
        code="CITATION_INVALID",
        message="No se pudo validar la respuesta generada.",
    )
