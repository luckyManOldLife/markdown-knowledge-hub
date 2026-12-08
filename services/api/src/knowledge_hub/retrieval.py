from __future__ import annotations

from dataclasses import dataclass, replace
import json
import logging
import time

from .ai import AIProviderError, AliyunAIProvider
from .config import Settings
from .models import DegradedReason, SearchResponse, SearchResult
from .repository import IndexRepository, StoredChunk

LOGGER = logging.getLogger("knowledge_hub.retrieval")


@dataclass(frozen=True)
class RankedChunk:
    chunk: StoredChunk
    lexical_rank: int | None
    dense_rank: int | None
    rrf_score: float
    rerank_score: float | None = None


class HybridRetriever:
    def __init__(
        self,
        settings: Settings,
        repository: IndexRepository,
        provider: AliyunAIProvider,
    ) -> None:
        settings.require_index_embedding_dimensions()
        self.settings = settings
        self.repository = repository
        self.provider = provider

    def search(
        self,
        raw_query: str,
        limit: int | None = None,
        scope_kind: str = "all",
        scope_path: str | None = None,
    ) -> SearchResponse:
        started = time.perf_counter()
        query = " ".join(raw_query.split())
        if not query:
            raise ValueError("Search query must not be blank")
        if len(query) > self.settings.query_max_chars:
            raise ValueError("Search query is too long")

        degraded: list[DegradedReason] = []
        lexical_started = time.perf_counter()
        if scope_kind == "all":
            lexical = self.repository.lexical_search(
                query,
                self.settings.lexical_retrieval_limit,
            )
        else:
            lexical = self.repository.lexical_search(
                query,
                self.settings.lexical_retrieval_limit,
                scope_kind,
                scope_path,
            )
        lexical_ms = _elapsed_ms(lexical_started)
        dense: list[StoredChunk] = []
        embedding_tokens: int | None = None
        embedding_ms = 0.0
        dense_ms = 0.0
        try:
            embedding_started = time.perf_counter()
            embedding = self.provider.embed([query])
            embedding_ms = _elapsed_ms(embedding_started)
            embedding_tokens = embedding.total_tokens
            dense_started = time.perf_counter()
            if scope_kind == "all":
                dense = self.repository.dense_search(
                    embedding.vectors[0],
                    self.settings.dense_retrieval_limit,
                )
            else:
                dense = self.repository.dense_search(
                    embedding.vectors[0],
                    self.settings.dense_retrieval_limit,
                    scope_kind,
                    scope_path,
                )
            dense_ms = _elapsed_ms(dense_started)
        except (AIProviderError, ValueError, IndexError):
            degraded.append(DegradedReason.EMBEDDING_UNAVAILABLE)

        fused = self._fuse(lexical, dense)
        reranked = fused
        rerank_tokens: int | None = None
        rerank_ms = 0.0
        if fused:
            try:
                documents = [self._rerank_text(item.chunk) for item in fused]
                rerank_started = time.perf_counter()
                batch = self.provider.rerank(
                    query=query,
                    documents=documents,
                    top_n=min(self.settings.rerank_limit, len(documents)),
                )
                rerank_ms = _elapsed_ms(rerank_started)
                rerank_tokens = batch.total_tokens
                reranked = [
                    replace(
                        fused[item.index],
                        rerank_score=item.relevance_score,
                    )
                    for item in batch.results
                ]
            except (AIProviderError, ValueError, IndexError):
                degraded.append(DegradedReason.RERANK_UNAVAILABLE)

        result_limit = min(limit or self.settings.rerank_limit, 50)
        results = [
            SearchResult(
                chunk_id=item.chunk.id,
                path=item.chunk.path,
                title=item.chunk.title,
                heading_path=list(item.chunk.heading_path),
                start_line=item.chunk.start_line,
                end_line=item.chunk.end_line,
                excerpt=self._excerpt(item.chunk.content),
                lexical_rank=item.lexical_rank,
                dense_rank=item.dense_rank,
                rrf_score=item.rrf_score,
                rerank_score=item.rerank_score,
            )
            for item in reranked[:result_limit]
        ]
        response = SearchResponse(
            query=query,
            results=results,
            degraded=bool(degraded),
            degraded_reasons=degraded,
            embedding_model=self.provider.embedding_model,
            rerank_model=self.provider.rerank_model,
        )
        LOGGER.info(
            json.dumps(
                {
                    "event": "retrieval",
                    "query_chars": len(query),
                    "scope_kind": scope_kind,
                    "scope_path_chars": len(scope_path or ""),
                    "lexical_count": len(lexical),
                    "dense_count": len(dense),
                    "fused_count": len(fused),
                    "result_count": len(results),
                    "embedding_tokens": embedding_tokens,
                    "rerank_tokens": rerank_tokens,
                    "lexical_ms": lexical_ms,
                    "embedding_ms": embedding_ms,
                    "dense_ms": dense_ms,
                    "rerank_ms": rerank_ms,
                    "total_ms": _elapsed_ms(started),
                    "degraded_reasons": [reason.value for reason in degraded],
                },
                sort_keys=True,
            )
        )
        return response

    def _fuse(
        self,
        lexical: list[StoredChunk],
        dense: list[StoredChunk],
    ) -> list[RankedChunk]:
        combined: dict[int, RankedChunk] = {}
        for rank, chunk in enumerate(lexical, start=1):
            combined[chunk.id] = RankedChunk(
                chunk=chunk,
                lexical_rank=rank,
                dense_rank=None,
                rrf_score=1 / (self.settings.rrf_k + rank),
            )
        for rank, chunk in enumerate(dense, start=1):
            existing = combined.get(chunk.id)
            if existing is None:
                combined[chunk.id] = RankedChunk(
                    chunk=chunk,
                    lexical_rank=None,
                    dense_rank=rank,
                    rrf_score=1 / (self.settings.rrf_k + rank),
                )
            else:
                combined[chunk.id] = replace(
                    existing,
                    dense_rank=rank,
                    rrf_score=(
                        existing.rrf_score + 1 / (self.settings.rrf_k + rank)
                    ),
                )
        return sorted(
            combined.values(),
            key=lambda item: (-item.rrf_score, item.chunk.id),
        )[: self.settings.fusion_retrieval_limit]

    def _excerpt(self, content: str) -> str:
        if len(content) <= self.settings.citation_excerpt_chars:
            return content
        return content[: self.settings.citation_excerpt_chars].rstrip() + "…"

    @staticmethod
    def _rerank_text(chunk: StoredChunk) -> str:
        heading = " > ".join(chunk.heading_path)
        return "\n".join(
            part for part in (chunk.title, heading, chunk.content) if part
        )


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 2)
