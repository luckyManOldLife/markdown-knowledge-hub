from pathlib import Path
import pytest
from pydantic import ValidationError

from knowledge_hub.config import INDEX_EMBEDDING_DIMENSIONS, Settings
from knowledge_hub.models import AskRequest, Citation, SearchRequest
from knowledge_hub.repository import _scope_filter


def test_retrieval_defaults_are_server_sized() -> None:
    settings = Settings(_env_file=None)

    assert settings.index_scan_interval_seconds == 10
    assert settings.index_delete_grace_seconds == 30
    assert settings.chunk_target_chars == 1200
    assert settings.chunk_max_chars == 2000
    assert settings.chunk_overlap_chars == 160
    assert settings.embedding_dimensions == INDEX_EMBEDDING_DIMENSIONS
    assert settings.rerank_limit <= settings.fusion_retrieval_limit
    assert "_templates" in settings.index_excluded_directory_set


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("chunk_target_chars", 2100),
        ("chunk_overlap_chars", 1200),
        ("rerank_limit", 41),
        ("provider_retry_base_seconds", 9),
    ],
)
def test_retrieval_settings_reject_incompatible_values(
    field: str,
    value: int,
) -> None:
    overrides = {
        "chunk_target_chars": 1200,
        "chunk_max_chars": 2000,
        "chunk_overlap_chars": 160,
        "fusion_retrieval_limit": 40,
        "rerank_limit": 10,
        "provider_retry_max_seconds": 8,
        field: value,
    }
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **overrides)


def test_index_startup_rejects_incompatible_embedding_dimensions() -> None:
    settings = Settings(
        _env_file=None,
        EMBEDDING_DIMENSIONS=768,
    )
    with pytest.raises(ValueError, match="must be 1024"):
        settings.require_index_embedding_dimensions()


def test_env_example_has_non_sensitive_defaults() -> None:
    example = (Path(__file__).parents[3] / ".env.example").read_text(encoding="utf-8")

    assert "MKH_INDEX_EXCLUDED_DIRECTORIES=_templates" in example
    assert "EMBEDDING_DIMENSIONS=1024" in example
    assert "DASHSCOPE_API_KEY=" in example
    assert "OPENAI_API_KEY=" in example
    assert "sk-" not in example


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (SearchRequest, {"query": "", "limit": 10}),
        (SearchRequest, {"query": "query", "limit": 51}),
        (AskRequest, {"question": ""}),
        (
            Citation,
            {
                "id": 0,
                "chunk_id": 1,
                "path": "note.md",
                "title": "Note",
                "start_line": 2,
                "end_line": 1,
                "excerpt": "text",
            },
        ),
    ],
)
def test_request_and_citation_models_reject_invalid_boundaries(
    model: type,
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(payload)


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (AskRequest, {"question": "hello", "scope_kind": "folder"}),
        (AskRequest, {"question": "hello", "scope_kind": "note", "scope_path": "../private.md"}),
        (AskRequest, {"question": "hello", "scope_kind": "note", "scope_path": "folder/readme.txt"}),
        (AskRequest, {"question": "hello", "scope_kind": "folder", "scope_path": "folder//name"}),
        (SearchRequest, {"query": "hello", "scope_kind": "all", "scope_path": "notes"}),
    ],
)
def test_retrieval_scope_models_reject_invalid_scope(
    model: type,
    payload: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(payload)


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (AskRequest, {"question": "hello", "scope_kind": "folder", "scope_path": "projectes/v1.0"}),
        (AskRequest, {"question": "hello", "scope_kind": "note", "scope_path": "notes/readme.md"}),
        (SearchRequest, {"query": "hello", "scope_kind": "all"}),
    ],
)
def test_retrieval_scope_models_accept_valid_scope(
    model: type,
    payload: dict[str, object],
) -> None:
    model.model_validate(payload)


def test_folder_scope_filter_uses_literal_prefix_without_like_wildcards() -> None:
    clause, params = _scope_filter("folder", "spec_100%")

    assert clause == "AND left(document.path, char_length(%s)) = %s"
    assert params == ("spec_100%/", "spec_100%/")


def test_note_scope_filter_matches_exact_path() -> None:
    clause, params = _scope_filter("note", "notes/readme.md")

    assert clause == "AND document.path = %s"
    assert params == ("notes/readme.md",)
