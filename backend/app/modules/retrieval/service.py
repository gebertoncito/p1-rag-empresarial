from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import UserRole

RRF_K = 60
CANDIDATES_PER_SOURCE = 20


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    content: str
    page_start: int | None
    page_end: int | None
    section: str | None
    rrf_score: float
    vector_score: float
    fts_score: float


def _vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


async def search_chunks(
    session: AsyncSession,
    *,
    question: str,
    query_embedding: list[float],
    role: UserRole,
    top_k: int | None = None,
) -> list[RetrievedChunk]:
    settings = get_settings()
    limit = min(top_k or settings.default_top_k, settings.max_top_k)

    statement = text(
        """
        WITH authorized AS (
            SELECT
                c.id,
                c.document_id,
                c.content,
                c.embedding,
                c.tsv,
                c.page_start,
                c.page_end,
                c.section,
                d.title
            FROM document_chunks c
            JOIN documents d ON d.id = c.document_id
            WHERE d.status = 'indexed'
              AND d.archived_at IS NULL
              AND (
                  :is_admin
                  OR d.allowed_roles @> ARRAY[CAST(:role AS user_role)]
              )
        ),
        vector_hits AS (
            SELECT
                id,
                1 - (embedding <=> CAST(:embedding AS vector)) AS vector_score,
                row_number() OVER (
                    ORDER BY embedding <=> CAST(:embedding AS vector)
                ) AS rank
            FROM authorized
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :candidates
        ),
        text_query AS (
            SELECT websearch_to_tsquery('spanish', unaccent(:question)) AS query
        ),
        text_hits AS (
            SELECT
                a.id,
                ts_rank_cd(a.tsv, q.query) AS fts_score,
                row_number() OVER (
                    ORDER BY ts_rank_cd(a.tsv, q.query) DESC
                ) AS rank
            FROM authorized a, text_query q
            WHERE a.tsv @@ q.query
            ORDER BY ts_rank_cd(a.tsv, q.query) DESC
            LIMIT :candidates
        ),
        fused AS (
            SELECT id, SUM(1.0 / (:rrf_k + rank)) AS rrf_score
            FROM (
                SELECT id, rank FROM vector_hits
                UNION ALL
                SELECT id, rank FROM text_hits
            ) ranked
            GROUP BY id
        )
        SELECT
            a.id AS chunk_id,
            a.document_id,
            a.title,
            a.content,
            a.page_start,
            a.page_end,
            a.section,
            f.rrf_score,
            COALESCE(v.vector_score, 0) AS vector_score,
            COALESCE(t.fts_score, 0) AS fts_score
        FROM fused f
        JOIN authorized a ON a.id = f.id
        LEFT JOIN vector_hits v ON v.id = f.id
        LEFT JOIN text_hits t ON t.id = f.id
        ORDER BY f.rrf_score DESC, a.id
        LIMIT :top_k
        """
    )

    rows = await session.execute(
        statement,
        {
            "is_admin": role == UserRole.admin,
            "role": role.value,
            "embedding": _vector_literal(query_embedding),
            "question": question,
            "candidates": CANDIDATES_PER_SOURCE,
            "rrf_k": RRF_K,
            "top_k": limit,
        },
    )

    return [
        RetrievedChunk(
            chunk_id=row["chunk_id"],
            document_id=row["document_id"],
            title=row["title"],
            content=row["content"],
            page_start=row["page_start"],
            page_end=row["page_end"],
            section=row["section"],
            rrf_score=float(row["rrf_score"]),
            vector_score=float(row["vector_score"]),
            fts_score=float(row["fts_score"]),
        )
        for row in rows.mappings()
    ]


def has_sufficient_evidence(chunks: list[RetrievedChunk]) -> bool:
    if not chunks:
        return False
    settings = get_settings()
    best = chunks[0]
    return (
        best.vector_score >= settings.evidence_min_vector_similarity
        or best.fts_score >= settings.evidence_min_fts_rank
    )
