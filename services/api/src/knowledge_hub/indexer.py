from __future__ import annotations

import argparse
import json
import logging
import math
import random
import signal
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from threading import Event
from typing import Callable, Sequence

from .ai import AIProviderError, AliyunAIProvider
from .config import INDEX_EMBEDDING_DIMENSIONS, Settings
from .parser import CHUNKER_VERSION, MarkdownChunker, ParsedNote
from .repository import DocumentState, IndexRepository

LOGGER = logging.getLogger("knowledge_hub.indexer")


@dataclass(frozen=True)
class VaultCandidate:
    path: str
    absolute_path: Path
    source_mtime_ns: int
    source_size: int


@dataclass(frozen=True)
class ScanResult:
    scanned: int
    added: int
    updated: int
    deleted: int
    failed: int
    errors: tuple[str, ...]


class VaultScanner:
    def __init__(
        self,
        root: Path,
        max_note_bytes: int,
        excluded_directories: set[str],
    ) -> None:
        self.root = root.expanduser().resolve()
        self.max_note_bytes = max_note_bytes
        self.excluded_directories = excluded_directories

    def candidates(self) -> list[VaultCandidate]:
        candidates: list[VaultCandidate] = []
        for absolute_path in self.root.rglob("*.md"):
            if not absolute_path.is_file() or absolute_path.is_symlink():
                continue
            relative = PurePosixPath(absolute_path.relative_to(self.root).as_posix())
            if not MarkdownChunker.should_index_path(
                relative,
                self.excluded_directories,
            ):
                continue
            stat = absolute_path.stat()
            candidates.append(
                VaultCandidate(
                    path=relative.as_posix(),
                    absolute_path=absolute_path,
                    source_mtime_ns=stat.st_mtime_ns,
                    source_size=stat.st_size,
                )
            )
        return sorted(candidates, key=lambda item: item.path)

    def read(self, candidate: VaultCandidate) -> str:
        if candidate.source_size > self.max_note_bytes:
            raise ValueError("Note exceeds the configured index size limit")
        return candidate.absolute_path.read_text(encoding="utf-8")


class IncrementalIndexer:
    def __init__(
        self,
        settings: Settings,
        repository: IndexRepository,
        provider: AliyunAIProvider,
        scanner: VaultScanner | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        random_value: Callable[[], float] = random.random,
    ) -> None:
        settings.require_index_embedding_dimensions()
        self.settings = settings
        self.repository = repository
        self.provider = provider
        self.scanner = scanner or VaultScanner(
            settings.vault_path,
            settings.max_note_bytes,
            settings.index_excluded_directory_set,
        )
        self.chunker = MarkdownChunker(
            target_chars=settings.chunk_target_chars,
            max_chars=settings.chunk_max_chars,
            overlap_chars=settings.chunk_overlap_chars,
        )
        self.sleeper = sleeper
        self.random_value = random_value

    def scan_once(self, force: bool = False) -> ScanResult:
        run_id = self.repository.begin_run()
        states = self.repository.document_states()
        candidates = self.scanner.candidates()
        seen_paths = {candidate.path for candidate in candidates}
        added = 0
        updated = 0
        failed = 0
        errors: list[str] = []

        try:
            for candidate in candidates:
                state = states.get(candidate.path)
                if not force and self._observation_is_current(state, candidate):
                    continue
                try:
                    content = self.scanner.read(candidate)
                    note = self.chunker.parse(candidate.path, content)
                    if not force and self._content_is_current(state, note):
                        self.repository.refresh_source_observation(
                            candidate.path,
                            candidate.source_mtime_ns,
                            candidate.source_size,
                        )
                        continue
                    vectors = self._embed_note(note)
                    self.repository.replace_document(
                        note=note,
                        source_mtime_ns=candidate.source_mtime_ns,
                        source_size=candidate.source_size,
                        chunker_version=CHUNKER_VERSION,
                        embedding_model=self.provider.embedding_model,
                        vectors=vectors,
                    )
                    if state is None:
                        added += 1
                    else:
                        updated += 1
                except (AIProviderError, OSError, UnicodeError, ValueError) as error:
                    failed += 1
                    errors.append(f"{candidate.path}: {type(error).__name__}")

            deleted = self.repository.reconcile_missing(
                seen_paths=seen_paths,
                now=datetime.now(UTC),
                grace_seconds=self.settings.index_delete_grace_seconds,
            )
            status = "success" if failed == 0 else "partial"
            result = ScanResult(
                scanned=len(candidates),
                added=added,
                updated=updated,
                deleted=deleted,
                failed=failed,
                errors=tuple(errors),
            )
            self.repository.finish_run(
                run_id=run_id,
                status=status,
                scanned=result.scanned,
                added=added,
                updated=updated,
                deleted=deleted,
                failed=failed,
                error_summary="; ".join(errors) or None,
            )
            return result
        except Exception as error:
            self.repository.finish_run(
                run_id=run_id,
                status="failed",
                scanned=len(candidates),
                added=added,
                updated=updated,
                deleted=0,
                failed=failed + 1,
                error_summary=type(error).__name__,
            )
            raise

    def check(self) -> dict[str, object]:
        states = self.repository.document_states()
        candidates = self.scanner.candidates()
        seen = {candidate.path for candidate in candidates}
        missing = sorted(set(states) - seen)
        new = sorted(seen - set(states))
        changed: list[str] = []
        for candidate in candidates:
            state = states.get(candidate.path)
            if state is None:
                continue
            if not self._observation_is_current(state, candidate):
                changed.append(candidate.path)
        return {
            "converged": not new and not changed and not missing,
            "new": new,
            "changed": changed,
            "missing": missing,
        }

    def _observation_is_current(
        self,
        state: DocumentState | None,
        candidate: VaultCandidate,
    ) -> bool:
        return bool(
            state is not None
            and state.source_mtime_ns == candidate.source_mtime_ns
            and state.source_size == candidate.source_size
            and state.chunker_version == CHUNKER_VERSION
            and state.embedding_model == self.provider.embedding_model
            and state.embedding_dimensions == INDEX_EMBEDDING_DIMENSIONS
            and state.missing_since is None
        )

    def _content_is_current(
        self,
        state: DocumentState | None,
        note: ParsedNote,
    ) -> bool:
        return bool(
            state is not None
            and state.content_hash == note.content_hash
            and state.chunker_version == CHUNKER_VERSION
            and state.embedding_model == self.provider.embedding_model
            and state.embedding_dimensions == INDEX_EMBEDDING_DIMENSIONS
        )

    def _embed_note(self, note: ParsedNote) -> list[list[float]]:
        texts = [chunk.embedding_text for chunk in note.chunks]
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.settings.embedding_batch_size):
            batch = texts[start : start + self.settings.embedding_batch_size]
            result = self._embed_with_retry(batch)
            if len(result) != len(batch):
                raise AIProviderError("Embedding provider returned an invalid item count")
            vectors.extend(result)
        return vectors

    def _embed_with_retry(self, texts: Sequence[str]) -> list[list[float]]:
        last_error: AIProviderError | None = None
        for attempt in range(self.settings.provider_retry_attempts):
            try:
                batch = self.provider.embed(list(texts))
                for vector in batch.vectors:
                    if len(vector) != INDEX_EMBEDDING_DIMENSIONS:
                        raise AIProviderError("Embedding vector has an invalid dimension")
                    if any(not math.isfinite(value) for value in vector):
                        raise AIProviderError("Embedding vector contains a non-finite value")
                return batch.vectors
            except AIProviderError as error:
                last_error = error
                if (
                    not error.retryable
                    or attempt + 1 >= self.settings.provider_retry_attempts
                ):
                    break
                exponential = self.settings.provider_retry_base_seconds * (2**attempt)
                bounded = min(exponential, self.settings.provider_retry_max_seconds)
                delay = bounded * (0.8 + 0.4 * self.random_value())
                self.sleeper(delay)
        assert last_error is not None
        raise last_error


def _build_indexer(settings: Settings) -> tuple[IndexRepository, IncrementalIndexer]:
    if settings.database_url is None:
        raise RuntimeError("MKH_DATABASE_URL is required")
    if not settings.ai_is_configured:
        raise RuntimeError("Embedding and rerank provider configuration is required")
    repository = IndexRepository(
        settings.database_url.get_secret_value(),
        settings.database_schema,
    )
    repository.ensure_ready()
    provider = AliyunAIProvider(settings)
    return repository, IncrementalIndexer(settings, repository, provider)


def _write_health(path: Path) -> None:
    path.write_text(datetime.now(UTC).isoformat(), encoding="utf-8")


def _log_result(result: ScanResult) -> None:
    LOGGER.info(
        json.dumps(
            {
                "event": "index_scan",
                "scanned": result.scanned,
                "added": result.added,
                "updated": result.updated,
                "deleted": result.deleted,
                "failed": result.failed,
                "error_count": len(result.errors),
            }
        )
    )


def _run_service(
    settings: Settings,
    repository: IndexRepository,
    indexer: IncrementalIndexer,
) -> None:
    stop = Event()

    def request_stop(signum: int, frame: object) -> None:
        del signum, frame
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    with repository.indexer_lock() as acquired:
        if not acquired:
            raise RuntimeError("Another indexer already holds the advisory lock")
        while not stop.is_set():
            result = indexer.scan_once()
            _log_result(result)
            _write_health(settings.indexer_health_path)
            stop.wait(settings.index_scan_interval_seconds)


def _main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description="Markdown Knowledge Hub indexer")
    parser.add_argument(
        "command",
        choices=("run", "status", "scan-once", "check", "rebuild"),
    )
    parser.add_argument(
        "--confirm-rebuild",
        action="store_true",
        help="Confirm the paid full re-embedding operation",
    )
    arguments = parser.parse_args()
    if arguments.command == "rebuild" and not arguments.confirm_rebuild:
        parser.error("rebuild requires --confirm-rebuild")
    settings = Settings()
    repository, indexer = _build_indexer(settings)

    if arguments.command == "status":
        print(repository.status().model_dump_json())
        return
    if arguments.command == "check":
        print(json.dumps(indexer.check(), ensure_ascii=False))
        return
    if arguments.command == "run":
        _run_service(settings, repository, indexer)
        return

    with repository.indexer_lock() as acquired:
        if not acquired:
            raise RuntimeError("Another indexer already holds the advisory lock")
        result = indexer.scan_once(force=arguments.command == "rebuild")
    _log_result(result)
    print(json.dumps(result.__dict__, ensure_ascii=False))


if __name__ == "__main__":
    _main()
