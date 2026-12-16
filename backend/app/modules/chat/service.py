from __future__ import annotations

import json
import re
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.embeddings import get_embedding_provider
from app.llm.base import LLMProvider
from app.llm.ollama import get_llm_provider
from app.llm.prompts import (
    STRICT_SUFFIX,
    SYSTEM_CANARY,
    SYSTEM_PROMPT,
    build_prompt,
    evidence_label,
)
from app.models import (
    Conversation,
    Message,
    MessageCitation,
    MessageRole,
    MessageStatus,
    User,
)
from app.modules.audit.service import record_audit
from app.modules.retrieval.service import (
    RetrievedChunk,
    has_sufficient_evidence,
    search_chunks,
)
from app.schemas import ChatResponse, CitationOut

PROMPT_VERSION = "phase5-v2"
HISTORY_LIMIT = 6
MAX_LLM_OUTPUT_CHARS = 20000
MAX_QUOTE_CHARS = 4000


class ChatRateLimiter:
    """Límite en memoria por usuario; suficiente para una sola réplica en el MVP."""

    def __init__(self) -> None:
        self._requests: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int) -> None:
        now = time.monotonic()
        cutoff = now - 60
        requests = self._requests[key]
        while requests and requests[0] < cutoff:
            requests.popleft()
        if len(requests) >= limit:
            raise AppError(
                429,
                "RATE_LIMITED",
                "Demasiadas preguntas. Inténtalo de nuevo más tarde.",
                headers={"Retry-After": "60"},
            )
        requests.append(now)

    def reset_all(self) -> None:
        self._requests.clear()


chat_rate_limiter = ChatRateLimiter()


class _InvalidAnswer(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class _AnswerDraft:
    status: MessageStatus
    answer: str
    citations: list[tuple[RetrievedChunk, str]]


def _normalize_space(text: str) -> str:
    return " ".join(text.split())


def _normalize_match(text: str) -> str:
    return _normalize_space(text).casefold()


def _conversation_title(question: str) -> str:
    title = _normalize_space(question)
    if len(title) > 120:
        title = title[:119].rstrip() + "…"
    return title


def _contains_canary(raw: str) -> bool:
    return SYSTEM_CANARY.casefold() in raw.casefold()


_CITATION_QUOTE_KEYS = ("quote", "quote:", "quote_text", "text", "snippet")


def _citation_quote(item: dict[str, object]) -> str | None:
    for key in _CITATION_QUOTE_KEYS:
        value = item.get(key)
        if isinstance(value, str):
            return value
    return None


def _derive_quote(content: str, answer: str) -> str:
    """Devuelve la frase del chunk con más solapamiento léxico con la respuesta.

    La cita siempre procede del contenido almacenado, así que no puede inventar texto.
    """
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", content) if part.strip()]
    if not sentences:
        return content.strip()[:400]
    answer_tokens = _tokens(answer)
    best = max(
        sentences,
        key=lambda sentence: len(answer_tokens & _tokens(sentence)),
    )
    return best[:400]


def _tokens(text: str) -> set[str]:
    return {token for token in re.findall(r"\w+", text.casefold()) if len(token) > 2}


def _parse_answer(
    raw: str, chunks: list[RetrievedChunk], max_citations: int, max_words: int
) -> _AnswerDraft:
    if len(raw) > MAX_LLM_OUTPUT_CHARS:
        raise _InvalidAnswer("output_too_long")
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        raise _InvalidAnswer("invalid_json") from exc
    if not isinstance(data, dict) or not {"status", "answer", "citations"} <= set(data):
        raise _InvalidAnswer("invalid_shape")

    status_raw = data["status"]
    answer = data["answer"]
    citations_raw = data["citations"]
    if status_raw not in {MessageStatus.answered.value, MessageStatus.insufficient_evidence.value}:
        raise _InvalidAnswer("invalid_status")
    if not isinstance(answer, str) or not isinstance(citations_raw, list):
        raise _InvalidAnswer("invalid_types")

    status = MessageStatus(status_raw)
    if status is MessageStatus.insufficient_evidence:
        if answer.strip() or citations_raw:
            raise _InvalidAnswer("insufficient_not_empty")
        return _AnswerDraft(status=status, answer="", citations=[])

    cleaned_answer = answer.strip()
    if not cleaned_answer:
        raise _InvalidAnswer("empty_answer")
    if len(cleaned_answer.split()) > max_words:
        raise _InvalidAnswer("answer_too_long")
    if not 1 <= len(citations_raw) <= max_citations:
        raise _InvalidAnswer("invalid_citation_count")

    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    by_label = {
        evidence_label(index): chunk for index, chunk in enumerate(chunks, start=1)
    }
    parsed: list[tuple[RetrievedChunk, str]] = []
    seen: set[uuid.UUID] = set()
    for item in citations_raw:
        if not isinstance(item, dict):
            raise _InvalidAnswer("invalid_citation_shape")
        raw_chunk_id = item.get("chunk_id")
        quote = _citation_quote(item)
        if not isinstance(raw_chunk_id, str) or quote is None:
            raise _InvalidAnswer("invalid_citation_types")
        try:
            parsed_id: uuid.UUID | None = uuid.UUID(raw_chunk_id)
        except ValueError:
            parsed_id = None
        if parsed_id is not None:
            chunk_id = parsed_id
            chunk = by_id.get(chunk_id)
            if chunk is None:
                raise _InvalidAnswer("unauthorized_chunk")
        else:
            # El prompt presenta la evidencia con etiquetas cortas (S1, S2, ...)
            # porque el modelo local no copia UUID fiables. La etiqueta solo
            # resuelve a fragmentos ya recuperados y autorizados.
            chunk = by_label.get(raw_chunk_id.strip().upper())
            if chunk is None:
                raise _InvalidAnswer("invalid_chunk_id")
            chunk_id = chunk.chunk_id
        if chunk_id in seen:
            raise _InvalidAnswer("duplicate_citation")
        cleaned_quote = _normalize_space(quote)[:MAX_QUOTE_CHARS]
        if not cleaned_quote:
            # El modelo puede devolver la cita vacía; se deriva del chunk
            # recuperado para no aceptar texto inventado.
            cleaned_quote = _derive_quote(chunk.content, cleaned_answer)
        if not cleaned_quote:
            raise _InvalidAnswer("invalid_quote")
        if _normalize_match(cleaned_quote) not in _normalize_match(chunk.content):
            raise _InvalidAnswer("quote_not_in_chunk")
        seen.add(chunk_id)
        parsed.append((chunk, cleaned_quote))
    return _AnswerDraft(status=status, answer=cleaned_answer, citations=parsed)


def _citation_out(chunk: RetrievedChunk, quote: str) -> CitationOut:
    return CitationOut(
        document_id=chunk.document_id,
        chunk_id=chunk.chunk_id,
        title=chunk.title,
        page=chunk.page_start,
        section=chunk.section,
        snippet=quote[:500],
    )


async def _get_owned_conversation(
    session: AsyncSession, *, conversation_id: uuid.UUID, user: User
) -> Conversation:
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
            Conversation.deleted_at.is_(None),
        )
    )
    if conversation is None:
        raise AppError(404, "NOT_FOUND", "El recurso no existe.")
    return conversation


async def _load_history(session: AsyncSession, conversation_id: uuid.UUID) -> list[tuple[str, str]]:
    messages = list(
        (
            await session.scalars(
                select(Message)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.content != "",
                )
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(HISTORY_LIMIT)
            )
        ).all()
    )
    messages.reverse()
    return [(message.role.value, message.content) for message in messages]


async def _persist_turn(
    session: AsyncSession,
    *,
    conversation: Conversation | None,
    user: User,
    question: str,
    status: MessageStatus,
    answer: str,
    citations: list[tuple[RetrievedChunk, str]],
    latency_ms: int | None,
    audit_action: str,
    audit_metadata: dict[str, object],
    request_id: str | None,
    ip_hash: str | None,
) -> tuple[Conversation, Message]:
    settings = get_settings()
    now = datetime.now(UTC)
    if conversation is None:
        conversation = Conversation(user_id=user.id, title=_conversation_title(question))
        session.add(conversation)
        await session.flush()
    conversation.updated_at = now

    session.add(
        Message(
            conversation_id=conversation.id,
            role=MessageRole.user,
            content=question,
            status=MessageStatus.answered,
            created_at=now,
        )
    )
    assistant_message = Message(
        conversation_id=conversation.id,
        role=MessageRole.assistant,
        content=answer,
        status=status,
        model=settings.ollama_model if status is MessageStatus.answered else None,
        prompt_version=PROMPT_VERSION if status is MessageStatus.answered else None,
        latency_ms=latency_ms,
        created_at=now + timedelta(milliseconds=1),
    )
    session.add(assistant_message)
    await session.flush()

    for rank, (chunk, quote) in enumerate(citations, start=1):
        session.add(
            MessageCitation(
                message_id=assistant_message.id,
                document_id=chunk.document_id,
                chunk_id=chunk.chunk_id,
                rank=rank,
                document_title_snapshot=chunk.title[:300],
                snippet_snapshot=quote,
                page=chunk.page_start,
                section=chunk.section[:300] if chunk.section else None,
            )
        )

    record_audit(
        session,
        action=audit_action,
        outcome="success",
        actor=user,
        resource_type="conversation",
        resource_id=conversation.id,
        request_id=request_id,
        ip_hash=ip_hash,
        metadata=audit_metadata,
    )
    await session.commit()
    await session.refresh(conversation)
    await session.refresh(assistant_message)
    return conversation, assistant_message


async def answer_question(
    session: AsyncSession,
    *,
    question: str,
    conversation_id: uuid.UUID | None,
    actor: User,
    request_id: str | None,
    ip_hash: str | None,
) -> ChatResponse:
    settings = get_settings()
    chat_rate_limiter.check(f"user:{actor.id}", settings.chat_rate_limit_user)

    clean_question = question.strip()
    if not clean_question or len(clean_question) > settings.max_question_chars:
        raise AppError(400, "VALIDATION_ERROR", "La pregunta no es válida.")

    conversation: Conversation | None = None
    if conversation_id is not None:
        conversation = await _get_owned_conversation(
            session, conversation_id=conversation_id, user=actor
        )
        history = await _load_history(session, conversation.id)
    else:
        history = []

    retrieval_started = time.perf_counter()
    query_embedding = get_embedding_provider().embed_query(clean_question)
    chunks = await search_chunks(
        session,
        question=clean_question,
        query_embedding=query_embedding,
        role=actor.role,
    )
    retrieval_ms = max(0, round((time.perf_counter() - retrieval_started) * 1000))

    if not has_sufficient_evidence(chunks):
        conversation, message = await _persist_turn(
            session,
            conversation=conversation,
            user=actor,
            question=clean_question,
            status=MessageStatus.insufficient_evidence,
            answer="",
            citations=[],
            latency_ms=None,
            audit_action="chat.insufficient_evidence",
            audit_metadata={
                "reason": "no_evidence",
                "retrieval_ms": retrieval_ms,
                "retrieved": len(chunks),
            },
            request_id=request_id,
            ip_hash=ip_hash,
        )
        return ChatResponse(
            conversation_id=conversation.id,
            message_id=message.id,
            status=MessageStatus.insufficient_evidence,
            answer="",
            citations=[],
            request_id=request_id or "",
        )

    prompt = build_prompt(question=clean_question, chunks=chunks, history=history)
    llm: LLMProvider = get_llm_provider()
    answer_started = time.perf_counter()
    draft: _AnswerDraft | None = None
    last_reason = "invalid_answer"
    for attempt in range(2):
        prompt_text = prompt if attempt == 0 else prompt + STRICT_SUFFIX
        raw = await llm.generate(system=SYSTEM_PROMPT, prompt=prompt_text)
        if _contains_canary(raw):
            last_reason = "prompt_leak"
            continue
        try:
            draft = _parse_answer(
                raw,
                chunks,
                settings.max_citations,
                settings.max_answer_words,
            )
            break
        except _InvalidAnswer as exc:
            last_reason = exc.reason
    answer_ms = max(0, round((time.perf_counter() - answer_started) * 1000))

    if draft is None:
        record_audit(
            session,
            action="chat.queried",
            outcome="failure",
            actor=actor,
            resource_type="conversation",
            resource_id=conversation.id if conversation is not None else None,
            request_id=request_id,
            ip_hash=ip_hash,
            metadata={"reason": last_reason, "retrieval_ms": retrieval_ms},
        )
        await session.commit()
        raise AppError(
            502,
            "CITATION_INVALID",
            "La respuesta del modelo no superó la validación de citas.",
        )

    audit_metadata: dict[str, object] = {
        "chunk_ids": [str(chunk.chunk_id) for chunk, _ in draft.citations],
        "rrf_scores": [round(chunk.rrf_score, 6) for chunk, _ in draft.citations],
        "retrieval_ms": retrieval_ms,
        "retrieved": len(chunks),
    }
    if draft.status is MessageStatus.insufficient_evidence:
        audit_metadata["reason"] = "model_insufficient_evidence"
    conversation, message = await _persist_turn(
        session,
        conversation=conversation,
        user=actor,
        question=clean_question,
        status=draft.status,
        answer=draft.answer,
        citations=draft.citations,
        latency_ms=answer_ms,
        audit_action=(
            "chat.queried"
            if draft.status is MessageStatus.answered
            else "chat.insufficient_evidence"
        ),
        audit_metadata=audit_metadata,
        request_id=request_id,
        ip_hash=ip_hash,
    )
    return ChatResponse(
        conversation_id=conversation.id,
        message_id=message.id,
        status=draft.status,
        answer=draft.answer,
        citations=[_citation_out(chunk, quote) for chunk, quote in draft.citations],
        request_id=request_id or "",
    )
