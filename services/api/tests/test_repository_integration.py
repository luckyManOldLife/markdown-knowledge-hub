import os
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from psycopg import sql

from knowledge_hub.migration import apply_migrations
from knowledge_hub.parser import CHUNKER_VERSION, MarkdownChunker
from knowledge_hub.repository import IndexRepository

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.mark.skipif(TEST_DATABASE_URL is None, reason="TEST_DATABASE_URL is not set")
def test_repository_replace_status_missing_grace_and_lock() -> None:
    assert TEST_DATABASE_URL is not None
    schema = "mkh_repo_" + uuid.uuid4().hex[:12]
    apply_migrations(TEST_DATABASE_URL, schema)
    repository = IndexRepository(TEST_DATABASE_URL, schema)
    repository.ensure_ready()
    note = MarkdownChunker(target_chars=200, max_chars=400).parse(
        "同步/手机.md",
        "# 手机同步\n\n使用 Setup URI 配置手机。\n",
    )
    vectors = [[0.01] * 1024 for _ in note.chunks]

    try:
        repository.replace_document(
            note=note,
            source_mtime_ns=123,
            source_size=42,
            chunker_version=CHUNKER_VERSION,
            embedding_model="qwen3.7-text-embedding",
            vectors=vectors,
        )
        state = repository.document_states()["同步/手机.md"]
        assert state.content_hash == note.content_hash
        assert state.source_mtime_ns == 123
        assert state.missing_since is None

        run_id = repository.begin_run()
        repository.finish_run(
            run_id=run_id,
            status="success",
            scanned=1,
            added=1,
            updated=0,
            deleted=0,
            failed=0,
            error_summary=None,
        )
        status = repository.status()
        assert status.ready is True
        assert status.documents == 1
        assert status.chunks == len(note.chunks)
        assert status.embedding_dimensions == 1024

        with pytest.raises(ValueError):
            repository.replace_document(
                note=note,
                source_mtime_ns=124,
                source_size=43,
                chunker_version=CHUNKER_VERSION,
                embedding_model="qwen3.7-text-embedding",
                vectors=[[0.1] * 10 for _ in note.chunks],
            )
        assert repository.document_states()["同步/手机.md"].source_mtime_ns == 123

        now = datetime.now(UTC)
        assert repository.reconcile_missing(set(), now, 30) == 0
        assert repository.document_states()["同步/手机.md"].missing_since is not None
        assert repository.reconcile_missing(set(), now + timedelta(seconds=31), 30) == 1
        assert repository.document_states() == {}

        with repository.indexer_lock() as first:
            assert first is True
            with repository.indexer_lock() as second:
                assert second is False
            other_schema = "mkh_lock_" + uuid.uuid4().hex[:12]
            apply_migrations(TEST_DATABASE_URL, other_schema)
            try:
                with IndexRepository(TEST_DATABASE_URL, other_schema).indexer_lock() as other:
                    assert other is True
            finally:
                with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as connection:
                    connection.execute(
                        sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                            sql.Identifier(other_schema)
                        )
                    )
    finally:
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)
                )
            )


@pytest.mark.skipif(TEST_DATABASE_URL is None, reason="TEST_DATABASE_URL is not set")
def test_repository_lexical_dense_search_and_query_plans() -> None:
    assert TEST_DATABASE_URL is not None
    schema = "mkh_search_" + uuid.uuid4().hex[:12]
    apply_migrations(TEST_DATABASE_URL, schema)
    repository = IndexRepository(TEST_DATABASE_URL, schema)
    chunker = MarkdownChunker(target_chars=200, max_chars=400)
    phone_note = chunker.parse(
        "同步/手机.md",
        "# 手机同步\n\n手机需要连接同一个 LiveSync 服务。\n",
    )
    database_note = chunker.parse(
        "运维/数据库.md",
        "# 数据库备份\n\n数据库备份需要定期验证恢复。\n",
    )
    phone_vector = [1.0] + [0.0] * 1023
    database_vector = [0.0, 1.0] + [0.0] * 1022

    try:
        repository.replace_document(
            note=phone_note,
            source_mtime_ns=1,
            source_size=50,
            chunker_version=CHUNKER_VERSION,
            embedding_model="qwen3.7-text-embedding",
            vectors=[phone_vector for _ in phone_note.chunks],
        )
        repository.replace_document(
            note=database_note,
            source_mtime_ns=2,
            source_size=60,
            chunker_version=CHUNKER_VERSION,
            embedding_model="qwen3.7-text-embedding",
            vectors=[database_vector for _ in database_note.chunks],
        )

        lexical = repository.lexical_search("手机同步", 10)
        dense = repository.dense_search(phone_vector, 10)
        folder_lexical = repository.lexical_search(
            "手机同步", 10, "folder", "同步"
        )
        note_dense = repository.dense_search(
            phone_vector, 10, "note", "同步/手机.md"
        )
        unrelated_folder = repository.lexical_search(
            "手机同步", 10, "folder", "同步手机"
        )
        wildcard = repository.lexical_search("%", 10)
        repository.lexical_search("手机_%'同步", 10)

        assert lexical
        assert lexical[0].path == "同步/手机.md"
        assert dense
        assert dense[0].path == "同步/手机.md"
        assert folder_lexical
        assert all(item.path.startswith("同步/") for item in folder_lexical)
        assert note_dense
        assert {item.path for item in note_dense} == {"同步/手机.md"}
        assert unrelated_folder == []
        assert wildcard == []
        assert len(repository.document_states()) == 2

        precise_note = chunker.parse(
            "项目/2026-09-08-Alice.md",
            "# 发布记录\n\nAlice 在 2026-09-08 执行 `make evaluate`。\n",
        )
        repository.replace_document(
            note=precise_note,
            source_mtime_ns=3,
            source_size=70,
            chunker_version=CHUNKER_VERSION,
            embedding_model="qwen3.7-text-embedding",
            vectors=[database_vector for _ in precise_note.chunks],
        )
        assert repository.lexical_search("Alice", 10)[0].path == precise_note.path
        assert repository.lexical_search("2026-09-08", 10)[0].path == precise_note.path
        assert repository.lexical_search("make evaluate", 10)[0].path == precise_note.path
        assert repository.lexical_search("项目/2026-09-08-Alice.md", 10)[0].path == precise_note.path

        original_state = repository.document_states()[phone_note.path]
        duplicate_chunk = replace(
            phone_note.chunks[0],
            content="This insert must roll back.",
            content_hash="f" * 64,
        )
        invalid_replacement = replace(
            phone_note,
            content_hash="e" * 64,
            chunks=(phone_note.chunks[0], duplicate_chunk),
        )
        with pytest.raises(psycopg.errors.UniqueViolation):
            repository.replace_document(
                note=invalid_replacement,
                source_mtime_ns=99,
                source_size=99,
                chunker_version=CHUNKER_VERSION,
                embedding_model="qwen3.7-text-embedding",
                vectors=[phone_vector, phone_vector],
            )
        restored_state = repository.document_states()[phone_note.path]
        assert restored_state.content_hash == original_state.content_hash
        assert repository.lexical_search("LiveSync", 10)[0].path == phone_note.path

        with psycopg.connect(TEST_DATABASE_URL) as connection:
            connection.execute("SET LOCAL enable_seqscan = off")
            lexical_plan = "\n".join(
                str(row[0])
                for row in connection.execute(
                    sql.SQL(
                        """
                        EXPLAIN
                        SELECT id
                        FROM {}.documents
                        WHERE title ILIKE %s
                        """
                    ).format(sql.Identifier(schema)),
                    ("%手机同步%",),
                ).fetchall()
            )
            dense_plan = "\n".join(
                str(row[0])
                for row in connection.execute(
                    sql.SQL(
                        """
                        EXPLAIN
                        SELECT id
                        FROM {}.chunks
                        ORDER BY embedding <=> %s::vector
                        LIMIT 10
                        """
                    ).format(sql.Identifier(schema)),
                    ("[" + ",".join(str(value) for value in phone_vector) + "]",),
                ).fetchall()
            )

        assert "documents_title_trgm_idx" in lexical_plan
        assert "chunks_embedding_hnsw_idx" in dense_plan
    finally:
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)
                )
            )
