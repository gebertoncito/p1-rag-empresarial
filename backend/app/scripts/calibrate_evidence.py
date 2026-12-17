"""Calibracion reproducible de la puerta de evidencia.

Uso (desde `backend/`):

    uv run --extra embeddings python -m app.scripts.calibrate_evidence

Lee `eval/evidence_gate.json`, trocea los documentos con el mismo chunker de
produccion, calcula la similitud coseno maxima de cada consulta contra los
chunks y la puntuacion full-text de PostgreSQL, y compara el resultado con las
consultas relevantes y las negativas. La parte full-text necesita la base de
datos levantada; si no esta disponible se omite y se avisa por consola.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import math
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import asyncpg

from app.core.config import get_settings
from app.embeddings import get_embedding_provider
from app.modules.documents.chunking import chunk_pages
from app.modules.documents.extraction import ExtractedPage

DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "eval" / "evidence_gate.json"
SWEEP_START = 0.50
SWEEP_END = 0.95
SWEEP_STEP = 0.01
FTS_SWEEP: tuple[float, ...] = (0.0025, 0.005, 0.0075, 0.01, 0.02, 0.05)

_FTS_SQL = """
WITH docs AS (
    SELECT * FROM unnest($2::text[], $3::text[]) AS d(id, content)
)
SELECT d.id,
       ts_rank_cd(
           to_tsvector('spanish', unaccent(d.content)),
           websearch_to_tsquery('spanish', unaccent($1))
       ) AS rank
FROM docs d
ORDER BY rank DESC
"""


@dataclass(frozen=True)
class ChunkVector:
    document_id: str
    chunk_index: int
    vector: list[float]


@dataclass(frozen=True)
class QueryResult:
    question: str
    expected_document: str | None
    best_document: str | None
    best_chunk_index: int
    best_score: float
    fts_by_document: dict[str, float] | None = None

    @property
    def is_relevant(self) -> bool:
        return self.expected_document is not None

    @property
    def top_document_matches(self) -> bool:
        if self.expected_document is None:
            return False
        return self.best_document == self.expected_document

    @property
    def fts_best_score(self) -> float:
        if not self.fts_by_document:
            return 0.0
        return max(self.fts_by_document.values(), default=0.0)

    def fts_for(self, document_id: str | None) -> float:
        if document_id is None or not self.fts_by_document:
            return 0.0
        return self.fts_by_document.get(document_id, 0.0)


def _cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if norm_left == 0.0 or norm_right == 0.0:
        return 0.0
    return dot / (norm_left * norm_right)


def _load_dataset(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    documents: list[dict[str, Any]] = raw["documents"]
    queries: list[dict[str, Any]] = raw["queries"]
    return documents, queries


def _build_chunk_vectors(documents: list[dict[str, Any]]) -> list[ChunkVector]:
    provider = get_embedding_provider()
    entries: list[tuple[str, int, str]] = []
    for document in documents:
        document_id = str(document["id"])
        content = str(document["content"])
        drafts = chunk_pages([ExtractedPage(page_number=1, text=content)])
        for draft in drafts:
            entries.append((document_id, draft.chunk_index, draft.content))
    if not entries:
        return []
    embeddings = provider.embed_passages([content for _, _, content in entries])
    return [
        ChunkVector(document_id=document_id, chunk_index=chunk_index, vector=vector)
        for (document_id, chunk_index, _), vector in zip(entries, embeddings, strict=True)
    ]


def _evaluate(queries: list[dict[str, Any]], vectors: list[ChunkVector]) -> list[QueryResult]:
    provider = get_embedding_provider()
    results: list[QueryResult] = []
    for query in queries:
        question = str(query["question"])
        expected = query.get("relevant_document")
        expected_document = str(expected) if expected else None
        query_vector = provider.embed_query(question)
        best: ChunkVector | None = None
        best_score = -1.0
        for candidate in vectors:
            score = _cosine(query_vector, candidate.vector)
            if score > best_score:
                best_score = score
                best = candidate
        results.append(
            QueryResult(
                question=question,
                expected_document=expected_document,
                best_document=best.document_id if best else None,
                best_chunk_index=best.chunk_index if best else -1,
                best_score=max(best_score, 0.0),
            )
        )
    return results


async def _load_fts_scores(
    documents: list[dict[str, Any]], results: list[QueryResult]
) -> list[QueryResult] | None:
    dsn = get_settings().database_url.replace("+asyncpg", "")
    ids = [str(document["id"]) for document in documents]
    contents = [str(document["content"]) for document in documents]
    try:
        connection = await asyncpg.connect(dsn=dsn, timeout=5)
    except (OSError, asyncpg.PostgresError) as exc:
        print(f"FTS omitido: no se pudo conectar a PostgreSQL ({exc})")
        return None
    try:
        enriched: list[QueryResult] = []
        for result in results:
            rows = await connection.fetch(_FTS_SQL, result.question, ids, contents)
            scores = {str(row["id"]): float(row["rank"]) for row in rows}
            enriched.append(replace(result, fts_by_document=scores))
        return enriched
    finally:
        await connection.close()


@dataclass(frozen=True)
class ThresholdMetrics:
    threshold: float
    true_positives: int
    false_positives: int
    true_negatives: int
    false_negatives: int

    @property
    def accuracy(self) -> float:
        total = (
            self.true_positives + self.false_positives + self.true_negatives + self.false_negatives
        )
        return (self.true_positives + self.true_negatives) / total if total else 0.0


def _metrics(results: list[QueryResult], threshold: float) -> ThresholdMetrics:
    tp = fp = tn = fn = 0
    for result in results:
        accepted = result.best_score >= threshold
        if result.is_relevant:
            if accepted and result.top_document_matches:
                tp += 1
            else:
                fn += 1
        elif accepted:
            fp += 1
        else:
            tn += 1
    return ThresholdMetrics(threshold, tp, fp, tn, fn)


def _combined_metrics(
    results: list[QueryResult], vector_threshold: float, fts_threshold: float
) -> ThresholdMetrics:
    tp = fp = tn = fn = 0
    for result in results:
        vector_accepted = result.best_score >= vector_threshold
        fts_accepted = result.fts_best_score >= fts_threshold
        if result.is_relevant:
            vector_hit = vector_accepted and result.top_document_matches
            fts_hit = result.fts_for(result.expected_document) >= fts_threshold
            if vector_hit or fts_hit:
                tp += 1
            else:
                fn += 1
        elif vector_accepted or fts_accepted:
            fp += 1
        else:
            tn += 1
    return ThresholdMetrics(vector_threshold, tp, fp, tn, fn)


def _sweep(results: list[QueryResult]) -> list[ThresholdMetrics]:
    steps = round((SWEEP_END - SWEEP_START) / SWEEP_STEP)
    return [
        _metrics(results, round(SWEEP_START + index * SWEEP_STEP, 2)) for index in range(steps + 1)
    ]


def _combined_sweep(
    results: list[QueryResult],
) -> list[tuple[ThresholdMetrics, float]]:
    steps = round((SWEEP_END - SWEEP_START) / SWEEP_STEP)
    thresholds = [round(SWEEP_START + index * SWEEP_STEP, 2) for index in range(steps + 1)]
    return [
        (_combined_metrics(results, vector_threshold, fts_threshold), fts_threshold)
        for vector_threshold in thresholds
        for fts_threshold in FTS_SWEEP
    ]


def _suggest_threshold(results: list[QueryResult]) -> float:
    relevant = [result.best_score for result in results if result.is_relevant]
    negative = [result.best_score for result in results if not result.is_relevant]
    if not relevant or not negative:
        return get_settings().evidence_min_vector_similarity
    lowest_relevant = min(relevant)
    highest_negative = max(negative)
    if lowest_relevant <= highest_negative:
        return round(lowest_relevant, 2)
    midpoint = (lowest_relevant + highest_negative) / 2
    return round(math.floor(midpoint * 100) / 100, 2)


def _print_metrics(label: str, metrics: ThresholdMetrics) -> None:
    print(
        f"{label}: accuracy={metrics.accuracy:.3f} "
        f"TP={metrics.true_positives} FP={metrics.false_positives} "
        f"TN={metrics.true_negatives} FN={metrics.false_negatives}"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calibra la puerta de evidencia.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument(
        "--no-fts",
        action="store_true",
        help="Omite la parte full-text (no necesita PostgreSQL).",
    )
    args = parser.parse_args(argv)

    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")

    documents, queries = _load_dataset(args.dataset)
    vectors = _build_chunk_vectors(documents)
    results = _evaluate(queries, vectors)
    if not args.no_fts:
        enriched = asyncio.run(_load_fts_scores(documents, results))
        if enriched is not None:
            results = enriched
    settings = get_settings()
    current = settings.evidence_min_vector_similarity
    current_fts = settings.evidence_min_fts_rank

    print(f"Dataset: {args.dataset}")
    print(f"Embedding model: {get_embedding_provider().model_name}")
    print(f"Documents: {len(documents)} | chunks: {len(vectors)} | queries: {len(results)}")
    print("")
    print(f"{'kind':<9} {'score':>6}  {'top-1 vs expected':<22} question")
    for result in results:
        kind = "relevant" if result.is_relevant else "negative"
        outcome = (
            "pending"
            if not result.is_relevant
            else ("match" if result.top_document_matches else "MISMATCH")
        )
        print(f"{kind:<9} {result.best_score:>6.3f}  {outcome:<22} {result.question}")

    relevant_scores = [result.best_score for result in results if result.is_relevant]
    negative_scores = [result.best_score for result in results if not result.is_relevant]
    mismatches = [
        result for result in results if result.is_relevant and not result.top_document_matches
    ]
    print("")
    if relevant_scores:
        print(f"Relevant scores: min={min(relevant_scores):.3f} max={max(relevant_scores):.3f}")
    if negative_scores:
        print(f"Negative scores: min={min(negative_scores):.3f} max={max(negative_scores):.3f}")
    if mismatches:
        print(f"Relevant queries whose top chunk is another document: {len(mismatches)}")
    print("")

    print("Threshold sweep (accept if vector score >= threshold):")
    for metrics in _sweep(results):
        if metrics.false_positives == 0 and metrics.false_negatives == 0:
            print(
                f"  t={metrics.threshold:.2f} perfect: TP={metrics.true_positives} "
                f"TN={metrics.true_negatives}"
            )
    best_accuracy = max(metrics.accuracy for metrics in _sweep(results))
    for metrics in _sweep(results):
        if math.isclose(metrics.accuracy, best_accuracy, abs_tol=1e-9):
            print(
                f"  best accuracy {metrics.accuracy:.3f} at t={metrics.threshold:.2f}: "
                f"TP={metrics.true_positives} FP={metrics.false_positives} "
                f"TN={metrics.true_negatives} FN={metrics.false_negatives}"
            )

    current_metrics = _metrics(results, current)
    print("")
    _print_metrics(f"Configured vector threshold {current:.2f}", current_metrics)
    print(f"Suggested midpoint threshold: {_suggest_threshold(results):.2f}")

    if results and results[0].fts_by_document is not None:
        print("")
        print("Queries with a non-zero full-text score:")
        for result in results:
            if result.fts_best_score > 0.0:
                kind = "relevant" if result.is_relevant else "negative"
                expected_fts = result.fts_for(result.expected_document)
                print(
                    f"  {kind:<9} fts={result.fts_best_score:.4f} "
                    f"expected_fts={expected_fts:.4f} {result.question}"
                )
        combined = _combined_sweep(results)
        best_combined = max(
            (
                (metrics, fts_threshold)
                for metrics, fts_threshold in combined
                if metrics.false_negatives == 0
            ),
            key=lambda item: (
                item[0].accuracy,
                -item[0].false_positives,
                item[0].threshold,
                item[1],
            ),
            default=(None, 0.0),
        )
        print("")
        print("Combined rule (accept if vector >= v or fts >= f):")
        top_accuracy = max(
            (metrics.accuracy for metrics, _ in combined),
            default=0.0,
        )
        for metrics, fts_threshold in combined:
            if metrics.false_negatives == 0 and math.isclose(metrics.accuracy, 1.0, abs_tol=1e-9):
                print(
                    f"  perfect: v={metrics.threshold:.2f} f={fts_threshold:.4f} "
                    f"TP={metrics.true_positives} TN={metrics.true_negatives}"
                )
        for metrics, fts_threshold in combined:
            if math.isclose(metrics.accuracy, top_accuracy, abs_tol=1e-9):
                print(
                    f"  best accuracy {metrics.accuracy:.3f} "
                    f"v={metrics.threshold:.2f} f={fts_threshold:.4f}: "
                    f"TP={metrics.true_positives} FP={metrics.false_positives} "
                    f"TN={metrics.true_negatives} FN={metrics.false_negatives}"
                )
        configured = _combined_metrics(results, current, current_fts)
        _print_metrics(
            f"Configured combined vector>={current:.2f} or fts>={current_fts:.4f}",
            configured,
        )
        best_metrics, best_fts = best_combined
        if best_metrics is not None:
            print(
                f"Best combined with zero FN: v={best_metrics.threshold:.2f} "
                f"f={best_fts:.4f} accuracy={best_metrics.accuracy:.3f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
