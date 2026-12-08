from __future__ import annotations

import argparse
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
import time
import uuid

import psycopg
from psycopg import sql

from .ai import AliyunAIProvider
from .config import Settings
from .indexer import IncrementalIndexer, VaultScanner
from .migration import apply_migrations
from .repository import IndexRepository, StoredChunk
from .retrieval import HybridRetriever


logger = logging.getLogger(__name__)
MIN_RERANK_RECALL_AT_10 = 0.90
MIN_CITATION_LINE_VALIDITY = 1.0


@dataclass(frozen=True)
class EvaluationCase:
    query: str
    expected_path: str
    expected_heading: str


def load_cases(path: Path) -> tuple[EvaluationCase, ...]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or len(raw) < 20:
        raise ValueError("Evaluation dataset must contain at least 20 cases")
    return tuple(EvaluationCase(**item) for item in raw)


def matches_expected(chunk: StoredChunk, case: EvaluationCase) -> bool:
    return (
        chunk.path == case.expected_path
        and case.expected_heading in chunk.heading_path
    )


def drop_evaluation_schema(database_url: str, schema: str) -> None:
    with psycopg.connect(database_url, autocommit=True, connect_timeout=5) as connection:
        connection.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                sql.Identifier(schema)
            )
        )


def evaluation_passes(result: dict[str, object]) -> bool:
    recall = result.get("recall_at_10")
    if not isinstance(recall, dict):
        return False
    rerank_recall = recall.get("rerank")
    citation_validity = result.get("citation_line_validity")
    return bool(
        isinstance(rerank_recall, (int, float))
        and rerank_recall >= MIN_RERANK_RECALL_AT_10
        and isinstance(citation_validity, (int, float))
        and citation_validity >= MIN_CITATION_LINE_VALIDITY
    )


def run_evaluation(
    settings: Settings,
    fixture_root: Path,
    cases: tuple[EvaluationCase, ...],
) -> dict[str, object]:
    if settings.database_url is None:
        raise RuntimeError("MKH_DATABASE_URL is required")
    settings.require_index_embedding_dimensions()
    database_url = settings.database_url.get_secret_value()
    schema = "mkh_eval_" + uuid.uuid4().hex[:12]
    provider = AliyunAIProvider(settings)
    evaluation_failed = False
    evaluation_started = time.perf_counter()
    try:
        apply_migrations(database_url, schema)
        repository = IndexRepository(database_url, schema)
        repository.ensure_ready()
        scanner = VaultScanner(
            fixture_root,
            settings.max_note_bytes,
            settings.index_excluded_directory_set,
        )
        indexer = IncrementalIndexer(settings, repository, provider, scanner=scanner)
        scan = indexer.scan_once(force=True)
        if scan.failed:
            raise RuntimeError("Fixture indexing failed")
        retriever = HybridRetriever(settings, repository, provider)

        hits = {"lexical": 0, "dense": 0, "rrf": 0, "rerank": 0}
        durations_ms = {"lexical": 0.0, "dense": 0.0, "rrf": 0.0, "rerank": 0.0}
        embedding_tokens = 0
        rerank_tokens = 0
        citations_checked = 0
        citations_valid = 0
        for case in cases:
            stage_started = time.perf_counter()
            lexical_candidates = repository.lexical_search(
                case.query,
                settings.lexical_retrieval_limit,
            )
            durations_ms["lexical"] += (time.perf_counter() - stage_started) * 1000

            stage_started = time.perf_counter()
            embedding = provider.embed([case.query])
            dense_candidates = repository.dense_search(
                embedding.vectors[0],
                settings.dense_retrieval_limit,
            )
            durations_ms["dense"] += (time.perf_counter() - stage_started) * 1000
            embedding_tokens += embedding.total_tokens or 0

            stage_started = time.perf_counter()
            fused_candidates = retriever._fuse(lexical_candidates, dense_candidates)
            fused = fused_candidates[:10]
            durations_ms["rrf"] += (time.perf_counter() - stage_started) * 1000
            reranked: list[StoredChunk] = []
            if fused_candidates:
                stage_started = time.perf_counter()
                batch = provider.rerank(
                    case.query,
                    [retriever._rerank_text(item.chunk) for item in fused_candidates],
                    min(10, len(fused_candidates)),
                )
                durations_ms["rerank"] += (time.perf_counter() - stage_started) * 1000
                rerank_tokens += batch.total_tokens or 0
                reranked = [
                    fused_candidates[item.index].chunk for item in batch.results
                ]

            stages = {
                "lexical": lexical_candidates[:10],
                "dense": dense_candidates[:10],
                "rrf": [item.chunk for item in fused],
                "rerank": reranked,
            }
            for stage, chunks in stages.items():
                if any(matches_expected(chunk, case) for chunk in chunks):
                    hits[stage] += 1
            for chunk in reranked:
                citations_checked += 1
                source = (fixture_root / chunk.path).read_text(encoding="utf-8")
                lines = source.replace("\r\n", "\n").replace("\r", "\n").splitlines()
                if (
                    1 <= chunk.start_line <= chunk.end_line <= len(lines)
                    and chunk.content in "\n".join(lines[chunk.start_line - 1 : chunk.end_line])
                ):
                    citations_valid += 1

        total = len(cases)
        result: dict[str, object] = {
            "evaluated_at": datetime.now(UTC).isoformat(),
            "case_count": total,
            "fixture_documents": scan.scanned,
            "recall_at_10": {
                stage: round(count / total, 4) for stage, count in hits.items()
            },
            "citation_line_validity": (
                round(citations_valid / citations_checked, 4)
                if citations_checked
                else 1.0
            ),
            "thresholds": {
                "rerank_recall_at_10": MIN_RERANK_RECALL_AT_10,
                "citation_line_validity": MIN_CITATION_LINE_VALIDITY,
            },
            "latency_ms": {
                "total": round((time.perf_counter() - evaluation_started) * 1000, 2),
                "stage_totals": {
                    stage: round(duration, 2)
                    for stage, duration in durations_ms.items()
                },
                "stage_averages": {
                    stage: round(duration / total, 2)
                    for stage, duration in durations_ms.items()
                },
            },
            "provider_tokens": {
                "query_embedding": embedding_tokens,
                "rerank": rerank_tokens,
            },
            "parameters": {
                "lexical_limit": settings.lexical_retrieval_limit,
                "dense_limit": settings.dense_retrieval_limit,
                "fusion_limit": settings.fusion_retrieval_limit,
                "rerank_limit": settings.rerank_limit,
                "rrf_k": settings.rrf_k,
                "chunk_target_chars": settings.chunk_target_chars,
                "chunk_max_chars": settings.chunk_max_chars,
                "chunk_overlap_chars": settings.chunk_overlap_chars,
            },
            "models": {
                "embedding": provider.embedding_model,
                "rerank": provider.rerank_model,
            },
        }
        result["passed"] = evaluation_passes(result)
        return result
    except BaseException:
        evaluation_failed = True
        raise
    finally:
        try:
            drop_evaluation_schema(database_url, schema)
        except Exception:
            if not evaluation_failed:
                raise
            logger.warning(
                "evaluation cleanup failed",
                extra={"event": "evaluation_cleanup_failed", "schema": schema},
            )


def _main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate synthetic RAG retrieval")
    parser.add_argument("--fixture-root", type=Path, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    result = run_evaluation(
        Settings(),
        arguments.fixture_root.resolve(),
        load_cases(arguments.cases.resolve()),
    )
    report = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if arguments.output is not None:
        output = arguments.output.resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(report, encoding="utf-8")
    print(report, end="")
    if not evaluation_passes(result):
        raise SystemExit(1)


if __name__ == "__main__":
    _main()
