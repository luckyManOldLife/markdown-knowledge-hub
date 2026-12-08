from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Iterable

import psycopg
from psycopg import sql

from .config import INDEX_EMBEDDING_DIMENSIONS

_SCHEMA_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_MIGRATION_LOCK_KEY = 1_946_425_501


class MigrationError(Exception):
    pass


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    up_sql: str
    down_sql: str


@dataclass(frozen=True)
class MigrationPlan:
    applied: tuple[str, ...]
    pending: tuple[str, ...]


def validate_schema_name(schema: str) -> str:
    if not _SCHEMA_PATTERN.fullmatch(schema):
        raise ValueError("Database schema must be a simple PostgreSQL identifier")
    return schema


def load_migrations(
    migration_root: Path | None = None,
) -> tuple[Migration, ...]:
    migration_root = migration_root or files("knowledge_hub").joinpath("sql")
    migrations: list[Migration] = []
    for up_resource in sorted(migration_root.iterdir(), key=lambda item: item.name):
        if not up_resource.name.endswith(".up.sql"):
            continue
        prefix, name, _, _ = up_resource.name.split(".", maxsplit=3)
        down_resource = migration_root.joinpath(f"{prefix}.{name}.down.sql")
        if not down_resource.is_file():
            raise MigrationError(f"Missing down migration for {up_resource.name}")
        migrations.append(
            Migration(
                version=prefix,
                name=name,
                up_sql=up_resource.read_text(encoding="utf-8"),
                down_sql=down_resource.read_text(encoding="utf-8"),
            )
        )
    if not migrations:
        raise MigrationError("No database migrations were found")
    return tuple(migrations)


def plan_migrations(database_url: str, schema: str) -> MigrationPlan:
    validated_schema = validate_schema_name(schema)
    migrations = load_migrations()
    with psycopg.connect(database_url, connect_timeout=5) as connection:
        migration_table = f"{validated_schema}.schema_migrations"
        exists = connection.execute(
            "SELECT to_regclass(%s)",
            (migration_table,),
        ).fetchone()
        applied: set[str] = set()
        if exists and exists[0] is not None:
            rows = connection.execute(
                sql.SQL("SELECT version FROM {}.schema_migrations").format(
                    sql.Identifier(validated_schema)
                )
            ).fetchall()
            applied = {str(row[0]) for row in rows}

    versions = tuple(migration.version for migration in migrations)
    return MigrationPlan(
        applied=tuple(version for version in versions if version in applied),
        pending=tuple(version for version in versions if version not in applied),
    )


def apply_migrations(database_url: str, schema: str) -> MigrationPlan:
    validated_schema = validate_schema_name(schema)
    migrations = load_migrations()
    with psycopg.connect(database_url, connect_timeout=5) as connection:
        with connection.transaction():
            connection.execute(
                "SELECT pg_advisory_xact_lock(%s)",
                (_MIGRATION_LOCK_KEY,),
            )
            _validate_extensions(connection)
            connection.execute(
                sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(
                    sql.Identifier(validated_schema)
                )
            )
            connection.execute(
                sql.SQL(
                    """
                    CREATE TABLE IF NOT EXISTS {}.schema_migrations (
                        version text PRIMARY KEY,
                        name text NOT NULL,
                        applied_at timestamptz NOT NULL DEFAULT now()
                    )
                    """
                ).format(sql.Identifier(validated_schema))
            )
            applied = {
                str(row[0])
                for row in connection.execute(
                    sql.SQL("SELECT version FROM {}.schema_migrations").format(
                        sql.Identifier(validated_schema)
                    )
                ).fetchall()
            }
            for migration in migrations:
                if migration.version in applied:
                    continue
                statement = sql.SQL(migration.up_sql).format(
                    schema=sql.Identifier(validated_schema)
                )
                connection.execute(statement, prepare=False)
                connection.execute(
                    sql.SQL(
                        "INSERT INTO {}.schema_migrations (version, name) VALUES (%s, %s)"
                    ).format(sql.Identifier(validated_schema)),
                    (migration.version, migration.name),
                )
    return plan_migrations(database_url, validated_schema)


def rollback_derived_migrations(
    database_url: str,
    schema: str,
    versions: Iterable[str] | None = None,
) -> MigrationPlan:
    validated_schema = validate_schema_name(schema)
    migrations = load_migrations()
    selected = set(versions or (migration.version for migration in migrations))
    with psycopg.connect(database_url, connect_timeout=5) as connection:
        with connection.transaction():
            connection.execute(
                "SELECT pg_advisory_xact_lock(%s)",
                (_MIGRATION_LOCK_KEY,),
            )
            table_exists = connection.execute(
                "SELECT to_regclass(%s)",
                (f"{validated_schema}.schema_migrations",),
            ).fetchone()
            if not table_exists or table_exists[0] is None:
                return plan_migrations(database_url, validated_schema)
            applied = {
                str(row[0])
                for row in connection.execute(
                    sql.SQL("SELECT version FROM {}.schema_migrations").format(
                        sql.Identifier(validated_schema)
                    )
                ).fetchall()
            }
            for migration in reversed(migrations):
                if migration.version not in applied or migration.version not in selected:
                    continue
                statement = sql.SQL(migration.down_sql).format(
                    schema=sql.Identifier(validated_schema)
                )
                connection.execute(statement, prepare=False)
                connection.execute(
                    sql.SQL(
                        "DELETE FROM {}.schema_migrations WHERE version = %s"
                    ).format(sql.Identifier(validated_schema)),
                    (migration.version,),
                )
    return plan_migrations(database_url, validated_schema)


def _validate_extensions(connection: psycopg.Connection[object]) -> None:
    rows = connection.execute(
        """
        SELECT extname
        FROM pg_extension
        WHERE extname IN ('vector', 'pg_trgm', 'unaccent')
        """
    ).fetchall()
    installed = {str(row[0]) for row in rows}
    missing = {"vector", "pg_trgm", "unaccent"} - installed
    if missing:
        raise MigrationError(
            "Required PostgreSQL extensions are missing: " + ", ".join(sorted(missing))
        )

    dimensions = INDEX_EMBEDDING_DIMENSIONS
    if dimensions != 1024:
        raise MigrationError("The current migration requires 1024 embedding dimensions")


def _main() -> None:
    parser = argparse.ArgumentParser(description="Knowledge Hub database migrations")
    parser.add_argument("command", choices=("status", "apply", "rollback-derived"))
    parser.add_argument("--database-url", required=True)
    parser.add_argument("--schema", default="knowledge")
    arguments = parser.parse_args()

    if arguments.command == "status":
        plan = plan_migrations(arguments.database_url, arguments.schema)
    elif arguments.command == "apply":
        plan = apply_migrations(arguments.database_url, arguments.schema)
    else:
        plan = rollback_derived_migrations(arguments.database_url, arguments.schema)

    print(json.dumps({"applied": plan.applied, "pending": plan.pending}))


if __name__ == "__main__":
    _main()
