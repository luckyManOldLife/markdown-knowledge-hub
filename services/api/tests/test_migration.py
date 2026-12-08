from pathlib import Path

import pytest

from knowledge_hub.migration import (
    MigrationError,
    load_migrations,
    validate_schema_name,
)


def test_loads_paired_versioned_migrations() -> None:
    migrations = load_migrations()

    assert [migration.version for migration in migrations] == ["001"]
    assert migrations[0].name == "rag_index"
    assert "vector(1024)" in migrations[0].up_sql
    assert "DROP TABLE IF EXISTS" in migrations[0].down_sql


@pytest.mark.parametrize(
    "schema",
    ["knowledge; DROP SCHEMA public", "two words", "dash-name", "1knowledge"],
)
def test_rejects_unsafe_schema_names(schema: str) -> None:
    with pytest.raises(ValueError):
        validate_schema_name(schema)


def test_missing_down_migration_is_reported(tmp_path: Path) -> None:
    (tmp_path / "001.broken.up.sql").write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(MigrationError):
        load_migrations(tmp_path)
