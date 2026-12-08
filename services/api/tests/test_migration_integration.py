import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from psycopg import sql

from knowledge_hub.migration import (
    apply_migrations,
    plan_migrations,
    rollback_derived_migrations,
)

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.mark.skipif(TEST_DATABASE_URL is None, reason="TEST_DATABASE_URL is not set")
def test_migration_apply_repeat_rollback_and_rebuild() -> None:
    assert TEST_DATABASE_URL is not None
    schema = "mkh_test_" + uuid.uuid4().hex[:12]

    try:
        initial = plan_migrations(TEST_DATABASE_URL, schema)
        assert initial.applied == ()
        assert initial.pending == ("001",)

        applied = apply_migrations(TEST_DATABASE_URL, schema)
        assert applied.applied == ("001",)
        assert applied.pending == ()

        repeated = apply_migrations(TEST_DATABASE_URL, schema)
        assert repeated == applied

        with psycopg.connect(TEST_DATABASE_URL) as connection:
            tables = {
                str(row[0])
                for row in connection.execute(
                    """
                    SELECT tablename
                    FROM pg_tables
                    WHERE schemaname = %s
                    """,
                    (schema,),
                ).fetchall()
            }
            assert {
                "schema_migrations",
                "documents",
                "chunks",
                "index_runs",
            } <= tables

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
                (schema,),
            ).fetchone()
            assert vector_type == ("vector(1024)",)

        rolled_back = rollback_derived_migrations(TEST_DATABASE_URL, schema)
        assert rolled_back.applied == ()
        assert rolled_back.pending == ("001",)

        rebuilt = apply_migrations(TEST_DATABASE_URL, schema)
        assert rebuilt.applied == ("001",)
        assert rebuilt.pending == ()
    finally:
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)
                )
            )


@pytest.mark.skipif(TEST_DATABASE_URL is None, reason="TEST_DATABASE_URL is not set")
def test_concurrent_migration_application_is_serialized() -> None:
    assert TEST_DATABASE_URL is not None
    schema = "mkh_concurrent_" + uuid.uuid4().hex[:12]

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            plans = list(
                executor.map(
                    lambda _: apply_migrations(TEST_DATABASE_URL, schema),
                    range(2),
                )
            )

        assert all(plan.applied == ("001",) for plan in plans)
        assert all(plan.pending == () for plan in plans)
    finally:
        with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)
                )
            )
