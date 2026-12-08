from dataclasses import replace
from pathlib import Path

import pytest

from knowledge_hub.config import Settings
from knowledge_hub.evaluation import (
    EvaluationCase,
    evaluation_passes,
    load_cases,
    matches_expected,
    run_evaluation,
)
from knowledge_hub.repository import StoredChunk


def test_public_evaluation_dataset_has_twenty_grounded_cases() -> None:
    root = Path(__file__).parent / "fixtures"
    cases = load_cases(root / "rag-evaluation.json")

    assert len(cases) == 20
    assert all((root / "rag-vault" / case.expected_path).is_file() for case in cases)
    assert len({case.query for case in cases}) == len(cases)


def test_expected_match_requires_path_and_heading() -> None:
    case = EvaluationCase("query", "同步/手机配置.md", "首次同步")
    chunk = StoredChunk(
        id=1,
        path="同步/手机配置.md",
        title="手机配置",
        heading_path=("手机配置", "首次同步"),
        content="text",
        start_line=1,
        end_line=1,
    )

    assert matches_expected(chunk, case)
    assert not matches_expected(replace(chunk, path="其他.md"), case)


def test_evaluation_rejects_too_small_dataset(tmp_path: Path) -> None:
    path = tmp_path / "cases.json"
    path.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="at least 20"):
        load_cases(path)


def test_evaluation_cleanup_does_not_mask_primary_failure(monkeypatch, caplog) -> None:
    monkeypatch.setattr(
        "knowledge_hub.evaluation.AliyunAIProvider",
        lambda _settings: object(),
    )
    monkeypatch.setattr(
        "knowledge_hub.evaluation.apply_migrations",
        lambda *_args: (_ for _ in ()).throw(RuntimeError("primary failure")),
    )
    monkeypatch.setattr(
        "knowledge_hub.evaluation.drop_evaluation_schema",
        lambda *_args: (_ for _ in ()).throw(RuntimeError("cleanup failure")),
    )

    with pytest.raises(RuntimeError, match="primary failure"):
        run_evaluation(
            Settings(_env_file=None, database_url="postgresql://example.invalid/db"),
            Path("."),
            (),
        )

    assert "evaluation cleanup failed" in caplog.text


def test_evaluation_thresholds_require_recall_and_valid_citations() -> None:
    passing = {
        "recall_at_10": {"rerank": 0.9},
        "citation_line_validity": 1.0,
    }

    assert evaluation_passes(passing)
    assert not evaluation_passes(
        {**passing, "recall_at_10": {"rerank": 0.8999}}
    )
    assert not evaluation_passes({**passing, "citation_line_validity": 0.99})
