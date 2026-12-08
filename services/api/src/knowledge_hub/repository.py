from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
from typing import Iterator, Sequence

import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg import sql

from .config import INDEX_EMBEDDING_DIMENSIONS
from .migration import validate_schema_name
from .models import IndexStatus
from .parser import ParsedNote

_INDEXER_LOCK_NAMESPACE = b"markdown-knowledge-hub-indexer\0"


class IndexRepositoryError(Exception):
    pass


@dataclass(frozen=True)
class DocumentState:
    id: int
    path: str
    content_hash: str
    source_mtime_ns: int
    source_size: int
    chunker_version: str
    embedding_model: str
    embedding_dimensions: int
    missing_since: datetime | None


@dataclass(frozen=True)
class StoredChunk:
    id: int
    path: str
    title: str
    heading_path: tuple[str, ...]
    content: str
    start_line: int
    end_line: int
    lexical_rank: int | None = None
    dense_rank: int | None = None
    score: float | None = None


class IndexRepository:
    def __init__(self, database_url: str, schema: str) -> None:
        self.database_url = database_url
        self.schema = validate_schema_name(schema)

    def ensure_ready(self) -> None:
        with self._connect() as connection:
            table_name = f"{self.schema}.chunks"
            table = connection.execute(
                "SELECT to_regclass(%s)",
                (table_name,),
            ).fetchone()
            if not table or table[0] is None:
                raise IndexRepositoryError("Index schema has not been migrated")
            vector_type = connection.execute(
                """
                SELECT format_type(attribute.atttypid, attribute.atttypmod)
                FROM pg_attribute AS attribute
                JOIN pg_class AS relation ON relation.oid = attribute.attrelid
                JOIN pg_namespace AS namespace ON namespace.oid = relation.relnamespace
                WHERE namespace.nspname = %s
                  AND relation.relname = 'chunks'
                  AND attribute.attname = 'embedding'
                """,
                (self.schema,),
            ).fetchone()
            expected = f"vector({INDEX_EMBEDDING_DIMENSIONS})"
            if vector_type != (expected,):
                raise IndexRepositoryError(
                    f"Index vector column must be {expected}"
                )

    def document_states(self) -> dict[str, DocumentState]:
        with self._connect() as connection:
            rows = connection.execute(
                sql.SQL(
                    """
                    SELECT id, path, content_hash, source_mtime_ns, source_size,
                           chunker_version, embedding_model,
                           embedding_dimensions, missing_since
                    FROM {}.documents
                    """
                ).format(sql.Identifier(self.schema))
            ).fetchall()
        return {
            str(row[1]): DocumentState(
                id=int(row[0]),
                path=str(row[1]),
                content_hash=str(row[2]).strip(),
                source_mtime_ns=int(row[3]),
                source_size=int(row[4]),
                chunker_version=str(row[5]),
                embedding_model=str(row[6]),
                embedding_dimensions=int(row[7]),
                missing_since=row[8],
            )
            for row in rows
        }

    def replace_document(
        self,
        note: ParsedNote,
        source_mtime_ns: int,
        source_size: int,
        chunker_version: str,
        embedding_model: str,
        vectors: Sequence[Sequence[float]],
    ) -> None:
        if len(vectors) != len(note.chunks):
            raise ValueError("Vector count must match chunk count")
        if any(len(vector) != INDEX_EMBEDDING_DIMENSIONS for vector in vectors):
            raise ValueError("All index vectors must have 1024 dimensions")

        with self._connect() as connection:
            with connection.transaction():
                row = connection.execute(
                    sql.SQL(
                        """
                        INSERT INTO {}.documents (
                            path, title, tags, aliases, content_hash,
                            source_mtime_ns, source_size, chunker_version,
                            embedding_model, embedding_dimensions,
                            missing_since, indexed_at
                        )
                        VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, now()
                        )
                        ON CONFLICT (path) DO UPDATE SET
                            title = EXCLUDED.title,
                            tags = EXCLUDED.tags,
                            aliases = EXCLUDED.aliases,
                            content_hash = EXCLUDED.content_hash,
                            source_mtime_ns = EXCLUDED.source_mtime_ns,
                            source_size = EXCLUDED.source_size,
                            chunker_version = EXCLUDED.chunker_version,
                            embedding_model = EXCLUDED.embedding_model,
                            embedding_dimensions = EXCLUDED.embedding_dimensions,
                            missing_since = NULL,
                            indexed_at = now()
                        RETURNING id
                        """
                    ).format(sql.Identifier(self.schema)),
                    (
                        note.path,
                        note.title,
                        list(note.tags),
                        list(note.aliases),
                        note.content_hash,
                        source_mtime_ns,
                        source_size,
                        chunker_version,
                        embedding_model,
                        INDEX_EMBEDDING_DIMENSIONS,
                    ),
                ).fetchone()
                if row is None:
                    raise IndexRepositoryError("Document upsert returned no id")
                document_id = int(row[0])
                connection.execute(
                    sql.SQL("DELETE FROM {}.chunks WHERE document_id = %s").format(
                        sql.Identifier(self.schema)
                    ),
                    (document_id,),
                )
                if note.chunks:
                    insert = sql.SQL(
                        """
                        INSERT INTO {}.chunks (
                            document_id, ordinal, heading_path, heading_text,
                            content, start_line, end_line, content_hash, embedding
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """
                    ).format(sql.Identifier(self.schema))
                    cursor = connection.cursor()
                    cursor.executemany(
                        insert,
                        [
                            (
                                document_id,
                                chunk.ordinal,
                                list(chunk.heading_path),
                                " / ".join(chunk.heading_path),
                                chunk.content,
                                chunk.start_line,
                                chunk.end_line,
                                chunk.content_hash,
                                Vector(vector),
                            )
                            for chunk, vector in zip(note.chunks, vectors, strict=True)
                        ],
                    )

    def refresh_source_observation(
        self,
        path: str,
        source_mtime_ns: int,
        source_size: int,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                sql.SQL(
                    """
                    UPDATE {}.documents
                    SET source_mtime_ns = %s,
                        source_size = %s,
                        missing_since = NULL
                    WHERE path = %s
                    """
                ).format(sql.Identifier(self.schema)),
                (source_mtime_ns, source_size, path),
            )

    def reconcile_missing(
        self,
        seen_paths: set[str],
        now: datetime,
        grace_seconds: float,
    ) -> int:
        seen = sorted(seen_paths)
        cutoff = now - timedelta(seconds=grace_seconds)
        with self._connect() as connection:
            with connection.transaction():
                if seen:
                    connection.execute(
                        sql.SQL(
                            """
                            UPDATE {}.documents
                            SET missing_since = NULL
                            WHERE path = ANY(%s) AND missing_since IS NOT NULL
                            """
                        ).format(sql.Identifier(self.schema)),
                        (seen,),
                    )
                    connection.execute(
                        sql.SQL(
                            """
                            UPDATE {}.documents
                            SET missing_since = %s
                            WHERE NOT (path = ANY(%s)) AND missing_since IS NULL
                            """
                        ).format(sql.Identifier(self.schema)),
                        (now, seen),
                    )
                    deleted = connection.execute(
                        sql.SQL(
                            """
                            DELETE FROM {}.documents
                            WHERE NOT (path = ANY(%s))
                              AND missing_since <= %s
                            """
                        ).format(sql.Identifier(self.schema)),
                        (seen, cutoff),
                    ).rowcount
                else:
                    connection.execute(
                        sql.SQL(
                            """
                            UPDATE {}.documents
                            SET missing_since = %s
                            WHERE missing_since IS NULL
                            """
                        ).format(sql.Identifier(self.schema)),
                        (now,),
                    )
                    deleted = connection.execute(
                        sql.SQL(
                            "DELETE FROM {}.documents WHERE missing_since <= %s"
                        ).format(sql.Identifier(self.schema)),
                        (cutoff,),
                    ).rowcount
        return max(0, deleted or 0)

    def begin_run(self) -> int:
        with self._connect() as connection:
            row = connection.execute(
                sql.SQL(
                    "INSERT INTO {}.index_runs (status) VALUES ('running') RETURNING id"
                ).format(sql.Identifier(self.schema))
            ).fetchone()
            if row is None:
                raise IndexRepositoryError("Index run insert returned no id")
            return int(row[0])

    def finish_run(
        self,
        run_id: int,
        status: str,
        scanned: int,
        added: int,
        updated: int,
        deleted: int,
        failed: int,
        error_summary: str | None,
    ) -> None:
        if status not in {"success", "partial", "failed"}:
            raise ValueError("Invalid index run status")
        summary = error_summary[:1000] if error_summary else None
        with self._connect() as connection:
            connection.execute(
                sql.SQL(
                    """
                    UPDATE {}.index_runs
                    SET status = %s,
                        finished_at = now(),
                        scanned_count = %s,
                        added_count = %s,
                        updated_count = %s,
                        deleted_count = %s,
                        failed_count = %s,
                        error_summary = %s
                    WHERE id = %s
                    """
                ).format(sql.Identifier(self.schema)),
                (
                    status,
                    scanned,
                    added,
                    updated,
                    deleted,
                    failed,
                    summary,
                    run_id,
                ),
            )

    def status(self) -> IndexStatus:
        with self._connect() as connection:
            counts = connection.execute(
                sql.SQL(
                    """
                    SELECT
                        (SELECT count(*) FROM {}.documents),
                        (SELECT count(*) FROM {}.chunks)
                    """
                ).format(
                    sql.Identifier(self.schema),
                    sql.Identifier(self.schema),
                )
            ).fetchone()
            last = connection.execute(
                sql.SQL(
                    """
                    SELECT status, started_at, finished_at, failed_count
                    FROM {}.index_runs
                    ORDER BY started_at DESC
                    LIMIT 1
                    """
                ).format(sql.Identifier(self.schema))
            ).fetchone()
            success = connection.execute(
                sql.SQL(
                    """
                    SELECT finished_at
                    FROM {}.index_runs
                    WHERE status = 'success'
                    ORDER BY finished_at DESC
                    LIMIT 1
                    """
                ).format(sql.Identifier(self.schema))
            ).fetchone()
            model = connection.execute(
                sql.SQL(
                    """
                    SELECT embedding_model, embedding_dimensions, chunker_version
                    FROM {}.documents
                    ORDER BY indexed_at DESC
                    LIMIT 1
                    """
                ).format(sql.Identifier(self.schema))
            ).fetchone()

        documents = int(counts[0]) if counts else 0
        chunks = int(counts[1]) if counts else 0
        return IndexStatus(
            ready=documents > 0 and chunks > 0,
            documents=documents,
            chunks=chunks,
            failed_documents=int(last[3]) if last else 0,
            last_run_status=str(last[0]) if last else None,
            last_run_started_at=last[1] if last else None,
            last_run_finished_at=last[2] if last else None,
            last_success_at=success[0] if success else None,
            embedding_model=str(model[0]) if model else None,
            embedding_dimensions=int(model[1]) if model else None,
            chunker_version=str(model[2]) if model else None,
        )

    def lexical_search(
        self,
        query: str,
        limit: int,
        scope_kind: str = "all",
        scope_path: str | None = None,
    ) -> list[StoredChunk]:
        escaped_query = (
            query.replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        pattern = f"%{escaped_query}%"
        scope_clause, scope_params = _scope_filter(scope_kind, scope_path)
        with self._connect() as connection:
            rows = connection.execute(
                sql.SQL(
                    """
                    SELECT
                        chunk.id, document.path, document.title,
                        chunk.heading_path, chunk.content,
                        chunk.start_line, chunk.end_line,
                        greatest(
                            similarity(document.path, %s),
                            similarity(document.title, %s),
                            similarity(chunk.heading_text, %s),
                            similarity(chunk.content, %s)
                        ) AS lexical_score
                    FROM {}.chunks AS chunk
                    JOIN {}.documents AS document ON document.id = chunk.document_id
                    WHERE document.missing_since IS NULL
                      {}
                      AND (
                        document.path ILIKE %s
                        OR document.title ILIKE %s
                        OR chunk.heading_text ILIKE %s
                        OR chunk.content ILIKE %s
                        OR document.path %% %s
                        OR document.title %% %s
                        OR chunk.heading_text %% %s
                        OR chunk.content %% %s
                      )
                    ORDER BY lexical_score DESC, chunk.id
                    LIMIT %s
                    """
                ).format(
                    sql.Identifier(self.schema),
                    sql.Identifier(self.schema),
                    sql.SQL(scope_clause),
                ),
                (
                    query,
                    query,
                    query,
                    query,
                    *scope_params,
                    pattern,
                    pattern,
                    pattern,
                    pattern,
                    query,
                    query,
                    query,
                    query,
                    limit,
                ),
            ).fetchall()
        return [
            StoredChunk(
                id=int(row[0]),
                path=str(row[1]),
                title=str(row[2]),
                heading_path=tuple(row[3] or ()),
                content=str(row[4]),
                start_line=int(row[5]),
                end_line=int(row[6]),
                lexical_rank=index + 1,
                score=float(row[7]),
            )
            for index, row in enumerate(rows)
        ]

    def dense_search(
        self,
        vector: Sequence[float],
        limit: int,
        scope_kind: str = "all",
        scope_path: str | None = None,
    ) -> list[StoredChunk]:
        if len(vector) != INDEX_EMBEDDING_DIMENSIONS:
            raise ValueError("Dense query vector must have 1024 dimensions")
        scope_clause, scope_params = _scope_filter(scope_kind, scope_path)
        with self._connect() as connection:
            rows = connection.execute(
                sql.SQL(
                    """
                    SELECT
                        chunk.id, document.path, document.title,
                        chunk.heading_path, chunk.content,
                        chunk.start_line, chunk.end_line,
                        1 - (chunk.embedding <=> %s) AS dense_score
                    FROM {}.chunks AS chunk
                    JOIN {}.documents AS document ON document.id = chunk.document_id
                    WHERE document.missing_since IS NULL
                      {}
                    ORDER BY chunk.embedding <=> %s, chunk.id
                    LIMIT %s
                    """
                ).format(
                    sql.Identifier(self.schema),
                    sql.Identifier(self.schema),
                    sql.SQL(scope_clause),
                ),
                (Vector(vector), *scope_params, Vector(vector), limit),
            ).fetchall()
        return [
            StoredChunk(
                id=int(row[0]),
                path=str(row[1]),
                title=str(row[2]),
                heading_path=tuple(row[3] or ()),
                content=str(row[4]),
                start_line=int(row[5]),
                end_line=int(row[6]),
                dense_rank=index + 1,
                score=float(row[7]),
            )
            for index, row in enumerate(rows)
        ]

    @contextmanager
    def indexer_lock(self) -> Iterator[bool]:
        connection = self._connect()
        lock_key = _indexer_lock_key(self.schema)
        try:
            row = connection.execute(
                "SELECT pg_try_advisory_lock(%s)",
                (lock_key,),
            ).fetchone()
            acquired = bool(row and row[0])
            yield acquired
            if acquired:
                connection.execute(
                    "SELECT pg_advisory_unlock(%s)",
                    (lock_key,),
                )
        finally:
            connection.close()

    def _connect(self) -> psycopg.Connection[object]:
        connection = psycopg.connect(self.database_url, connect_timeout=5)
        register_vector(connection)
        return connection


def _scope_filter(scope_kind: str, scope_path: str | None) -> tuple[str, tuple[str, ...]]:
    if scope_kind == "all":
        return "", ()
    if not scope_path:
        raise ValueError("scope_path is required for scoped retrieval")
    if scope_kind == "note":
        return "AND document.path = %s", (scope_path,)
    if scope_kind == "folder":
        prefix = f"{scope_path}/"
        return (
            "AND left(document.path, char_length(%s)) = %s",
            (prefix, prefix),
        )
    raise ValueError("Unknown retrieval scope")


def _indexer_lock_key(schema: str) -> int:
    digest = hashlib.blake2b(
        _INDEXER_LOCK_NAMESPACE + schema.encode("utf-8"),
        digest_size=8,
    ).digest()
    return int.from_bytes(digest, byteorder="big", signed=True)
