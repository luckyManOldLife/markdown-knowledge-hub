from pathlib import Path
import sys
from datetime import UTC, datetime, timedelta

import pytest

from knowledge_hub.ai import AIProviderError, EmbeddingBatch
from knowledge_hub.config import Settings
from knowledge_hub.indexer import IncrementalIndexer, VaultScanner, _main
from knowledge_hub.parser import CHUNKER_VERSION, MarkdownChunker
from knowledge_hub.repository import DocumentState


class FakeRepository:
    def __init__(self, states: dict[str, DocumentState] | None = None) -> None:
        self.replaced: list[dict[str, object]] = []
        self.finished: list[dict[str, object]] = []
        self.refreshed: list[tuple[str, int, int]] = []
        self.states = states or {}

    def begin_run(self) -> int:
        return 1

    def document_states(self) -> dict[str, DocumentState]:
        return self.states

    def replace_document(self, **kwargs: object) -> None:
        self.replaced.append(kwargs)

    def refresh_source_observation(
        self,
        path: str,
        source_mtime_ns: int,
        source_size: int,
    ) -> None:
        self.refreshed.append((path, source_mtime_ns, source_size))

    def reconcile_missing(
        self,
        seen_paths: set[str],
        now: object,
        grace_seconds: float,
    ) -> int:
        assert seen_paths == {"note.md"}
        assert grace_seconds == 30
        return 0

    def finish_run(self, **kwargs: object) -> None:
        self.finished.append(kwargs)


class FlakyProvider:
    embedding_model = "qwen3.7-text-embedding"

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts: list[str]) -> EmbeddingBatch:
        self.calls += 1
        if self.calls == 1:
            raise AIProviderError("temporary", retryable=True)
        return EmbeddingBatch(
            model=self.embedding_model,
            vectors=[[0.01] * 1024 for _ in texts],
        )


class StableProvider(FlakyProvider):
    def embed(self, texts: list[str]) -> EmbeddingBatch:
        self.calls += 1
        return EmbeddingBatch(
            model=self.embedding_model,
            vectors=[[0.01] * 1024 for _ in texts],
        )


class StatefulRepository(FakeRepository):
    def __init__(self) -> None:
        super().__init__()
        self.next_id = 1

    def replace_document(self, **kwargs: object) -> None:
        super().replace_document(**kwargs)
        note = kwargs["note"]
        assert hasattr(note, "path")
        existing = self.states.get(note.path)
        self.states[note.path] = DocumentState(
            id=existing.id if existing else self.next_id,
            path=note.path,
            content_hash=note.content_hash,
            source_mtime_ns=int(kwargs["source_mtime_ns"]),
            source_size=int(kwargs["source_size"]),
            chunker_version=str(kwargs["chunker_version"]),
            embedding_model=str(kwargs["embedding_model"]),
            embedding_dimensions=1024,
            missing_since=None,
        )
        if existing is None:
            self.next_id += 1

    def refresh_source_observation(
        self,
        path: str,
        source_mtime_ns: int,
        source_size: int,
    ) -> None:
        super().refresh_source_observation(path, source_mtime_ns, source_size)
        state = self.states[path]
        self.states[path] = DocumentState(
            **{
                **state.__dict__,
                "source_mtime_ns": source_mtime_ns,
                "source_size": source_size,
                "missing_since": None,
            }
        )

    def reconcile_missing(
        self,
        seen_paths: set[str],
        now: datetime,
        grace_seconds: float,
    ) -> int:
        deleted = 0
        for path, state in list(self.states.items()):
            if path in seen_paths:
                if state.missing_since is not None:
                    self.states[path] = DocumentState(
                        **{**state.__dict__, "missing_since": None}
                    )
                continue
            if state.missing_since is None:
                self.states[path] = DocumentState(
                    **{**state.__dict__, "missing_since": now}
                )
            elif state.missing_since <= now - timedelta(seconds=grace_seconds):
                del self.states[path]
                deleted += 1
        return deleted


def test_indexer_retries_and_never_writes_vault(tmp_path: Path) -> None:
    note = tmp_path / "note.md"
    note.write_text("# 知识库\n\n用于保存长期笔记。\n", encoding="utf-8")
    original = note.read_bytes()
    repository = FakeRepository()
    provider = FlakyProvider()
    sleeps: list[float] = []
    settings = Settings(
        _env_file=None,
        vault_path=tmp_path,
        provider_retry_attempts=3,
        provider_retry_base_seconds=0.1,
    )
    scanner = VaultScanner(tmp_path, settings.max_note_bytes, {"_templates"})
    indexer = IncrementalIndexer(
        settings,
        repository,  # type: ignore[arg-type]
        provider,  # type: ignore[arg-type]
        scanner=scanner,
        sleeper=sleeps.append,
        random_value=lambda: 0.5,
    )

    result = indexer.scan_once()

    assert result.scanned == 1
    assert result.added == 1
    assert result.failed == 0
    assert provider.calls == 2
    assert sleeps == [0.1]
    assert repository.replaced[0]["source_size"] == len(original)
    assert note.read_bytes() == original
    assert repository.finished[0]["status"] == "success"


def test_scanner_excludes_templates_hidden_and_symlinks(tmp_path: Path) -> None:
    (tmp_path / "visible.md").write_text("visible", encoding="utf-8")
    template = tmp_path / "_templates" / "daily.md"
    template.parent.mkdir()
    template.write_text("template", encoding="utf-8")
    hidden = tmp_path / ".private" / "secret.md"
    hidden.parent.mkdir()
    hidden.write_text("secret", encoding="utf-8")
    outside = tmp_path.parent / (tmp_path.name + "-outside.md")
    outside.write_text("outside", encoding="utf-8")
    (tmp_path / "linked.md").symlink_to(outside)

    scanner = VaultScanner(tmp_path, 1024, {"_templates"})
    assert [candidate.path for candidate in scanner.candidates()] == ["visible.md"]


class AlwaysFailingProvider(FlakyProvider):
    def embed(self, texts: list[str]) -> EmbeddingBatch:
        self.calls += 1
        raise AIProviderError("private provider failure", retryable=True)


def test_indexer_failure_preserves_existing_state_and_bounds_retry_delay(
    tmp_path: Path,
) -> None:
    note = tmp_path / "note.md"
    note.write_text("# Existing\n\nChanged content.\n", encoding="utf-8")
    repository = FakeRepository()
    provider = AlwaysFailingProvider()
    sleeps: list[float] = []
    settings = Settings(
        _env_file=None,
        vault_path=tmp_path,
        provider_retry_attempts=4,
        provider_retry_base_seconds=4,
        provider_retry_max_seconds=5,
    )
    indexer = IncrementalIndexer(
        settings,
        repository,  # type: ignore[arg-type]
        provider,  # type: ignore[arg-type]
        sleeper=sleeps.append,
        random_value=lambda: 0.5,
    )

    result = indexer.scan_once()

    assert result.failed == 1
    assert repository.replaced == []
    assert repository.finished[0]["status"] == "partial"
    assert provider.calls == 4
    assert sleeps == [4, 5, 5]


def test_indexer_refreshes_observation_without_reembedding_unchanged_content(
    tmp_path: Path,
) -> None:
    note_path = tmp_path / "note.md"
    content = "# Stable\n\nSame content.\n"
    note_path.write_text(content, encoding="utf-8")
    candidate = VaultScanner(tmp_path, 1024, set()).candidates()[0]
    parsed = MarkdownChunker().parse("note.md", content)
    state = DocumentState(
        id=1,
        path="note.md",
        content_hash=parsed.content_hash,
        source_mtime_ns=candidate.source_mtime_ns - 1,
        source_size=candidate.source_size,
        chunker_version=CHUNKER_VERSION,
        embedding_model="qwen3.7-text-embedding",
        embedding_dimensions=1024,
        missing_since=None,
    )
    repository = FakeRepository({"note.md": state})
    provider = FlakyProvider()
    indexer = IncrementalIndexer(
        Settings(_env_file=None, vault_path=tmp_path),
        repository,  # type: ignore[arg-type]
        provider,  # type: ignore[arg-type]
    )

    result = indexer.scan_once()

    assert result.updated == 0
    assert provider.calls == 0
    assert repository.replaced == []
    assert repository.refreshed == [
        ("note.md", candidate.source_mtime_ns, candidate.source_size)
    ]


def test_indexer_rejects_non_finite_vectors(tmp_path: Path) -> None:
    class NonFiniteProvider(FlakyProvider):
        def embed(self, texts: list[str]) -> EmbeddingBatch:
            self.calls += 1
            return EmbeddingBatch(
                model=self.embedding_model,
                vectors=[[float("nan")] * 1024 for _ in texts],
            )

    (tmp_path / "note.md").write_text("# Note\n\nText.\n", encoding="utf-8")
    repository = FakeRepository()
    provider = NonFiniteProvider()
    indexer = IncrementalIndexer(
        Settings(_env_file=None, vault_path=tmp_path, provider_retry_attempts=1),
        repository,  # type: ignore[arg-type]
        provider,  # type: ignore[arg-type]
    )

    result = indexer.scan_once()

    assert result.failed == 1
    assert repository.replaced == []


def test_indexer_does_not_retry_permanent_provider_errors(tmp_path: Path) -> None:
    class PermanentFailureProvider(FlakyProvider):
        def embed(self, texts: list[str]) -> EmbeddingBatch:
            self.calls += 1
            raise AIProviderError("invalid credentials")

    (tmp_path / "note.md").write_text("# Note\n\nText.\n", encoding="utf-8")
    repository = FakeRepository()
    provider = PermanentFailureProvider()
    sleeps: list[float] = []
    indexer = IncrementalIndexer(
        Settings(_env_file=None, vault_path=tmp_path, provider_retry_attempts=4),
        repository,  # type: ignore[arg-type]
        provider,  # type: ignore[arg-type]
        sleeper=sleeps.append,
    )

    result = indexer.scan_once()

    assert result.failed == 1
    assert provider.calls == 1
    assert sleeps == []


def test_indexer_full_incremental_reconciliation_lifecycle(tmp_path: Path) -> None:
    note = tmp_path / "note.md"
    note.write_text("# Note\n\nVersion one.\n", encoding="utf-8")
    repository = StatefulRepository()
    provider = StableProvider()
    settings = Settings(_env_file=None, vault_path=tmp_path, provider_retry_attempts=1)
    indexer = IncrementalIndexer(
        settings,
        repository,  # type: ignore[arg-type]
        provider,  # type: ignore[arg-type]
    )

    first = indexer.scan_once()
    repeated = indexer.scan_once()
    note.write_text("# Note\n\nVersion two.\n", encoding="utf-8")
    modified = indexer.scan_once()

    assert (first.added, first.updated, first.failed) == (1, 0, 0)
    assert (repeated.added, repeated.updated, repeated.failed) == (0, 0, 0)
    assert (modified.added, modified.updated, modified.failed) == (0, 1, 0)

    note.unlink()
    missing = indexer.scan_once()
    assert missing.deleted == 0
    assert repository.states["note.md"].missing_since is not None

    note.write_text("# Note\n\nVersion two.\n", encoding="utf-8")
    restored = indexer.scan_once()
    assert restored.deleted == 0
    assert repository.states["note.md"].missing_since is None

    renamed = tmp_path / "renamed.md"
    note.rename(renamed)
    rename_scan = indexer.scan_once()
    assert rename_scan.added == 1
    assert repository.states["note.md"].missing_since is not None
    old = repository.states["note.md"]
    repository.states["note.md"] = DocumentState(
        **{
            **old.__dict__,
            "missing_since": datetime.now(UTC) - timedelta(seconds=31),
        }
    )
    stable_delete = indexer.scan_once()
    assert stable_delete.deleted == 1
    assert set(repository.states) == {"renamed.md"}

    restarted = IncrementalIndexer(
        settings,
        repository,  # type: ignore[arg-type]
        provider,  # type: ignore[arg-type]
    ).scan_once()
    assert restarted.added == restarted.updated == restarted.failed == 0

    (tmp_path / "invalid.md").write_bytes(b"\xff\xfe")
    partial = indexer.scan_once()
    assert partial.failed == 1
    assert "renamed.md" in repository.states


def test_indexer_rebuilds_when_model_or_chunker_version_changes(tmp_path: Path) -> None:
    note_path = tmp_path / "note.md"
    content = "# Note\n\nStable content.\n"
    note_path.write_text(content, encoding="utf-8")
    candidate = VaultScanner(tmp_path, 1024, set()).candidates()[0]
    parsed = MarkdownChunker().parse("note.md", content)
    stale = DocumentState(
        id=1,
        path="note.md",
        content_hash=parsed.content_hash,
        source_mtime_ns=candidate.source_mtime_ns,
        source_size=candidate.source_size,
        chunker_version="heading-block-v1",
        embedding_model="old-embedding-model",
        embedding_dimensions=1024,
        missing_since=None,
    )
    repository = FakeRepository({"note.md": stale})
    provider = StableProvider()

    result = IncrementalIndexer(
        Settings(_env_file=None, vault_path=tmp_path, provider_retry_attempts=1),
        repository,  # type: ignore[arg-type]
        provider,  # type: ignore[arg-type]
    ).scan_once()

    assert result.updated == 1
    assert provider.calls == 1
    assert repository.replaced[0]["chunker_version"] == CHUNKER_VERSION
    assert repository.replaced[0]["embedding_model"] == provider.embedding_model


def test_rebuild_command_requires_explicit_confirmation(monkeypatch) -> None:
    monkeypatch.setattr(sys, "argv", ["knowledge-indexer", "rebuild"])

    with pytest.raises(SystemExit) as error:
        _main()

    assert error.value.code == 2
