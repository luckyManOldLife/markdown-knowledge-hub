from pathlib import Path

from fastapi.testclient import TestClient

from knowledge_hub.ai import (
    AIProviderError,
    ChatCompletion,
    EmbeddingBatch,
    RerankBatch,
    RerankItem,
)
from knowledge_hub.config import Settings
from knowledge_hub.main import create_app
from knowledge_hub.store import MarkdownVault


class FakeAIProvider:
    embedding_model = "qwen3.7-text-embedding"
    embedding_dimensions = 1024
    rerank_model = "qwen3-rerank"

    def embed(self, texts: list[str]) -> EmbeddingBatch:
        return EmbeddingBatch(
            model=self.embedding_model,
            vectors=[[0.0] * self.embedding_dimensions for _ in texts],
            total_tokens=11,
        )

    def rerank(
        self,
        query: str,
        documents: list[str],
        top_n: int,
        instruction: str = "",
    ) -> RerankBatch:
        return RerankBatch(
            model=self.rerank_model,
            results=[
                RerankItem(index=0, relevance_score=0.98),
                RerankItem(index=2, relevance_score=0.31),
            ][:top_n],
            total_tokens=19,
        )


class FakeChatProvider:
    chat_model = "gpt-5.6-sol"
    reasoning_effort = "low"

    def complete(
        self,
        messages: list[dict[str, str]],
        max_completion_tokens: int | None = None,
    ) -> ChatCompletion:
        return ChatCompletion(
            model=self.chat_model,
            content="个人知识库用于保存笔记并重新发现已有知识。",
            total_tokens=31,
        )


class FailingAIProvider(FakeAIProvider):
    def embed(self, texts: list[str]) -> EmbeddingBatch:
        raise AIProviderError("provider billing rejected request", error_type="billing")


def client_for(tmp_path: Path) -> TestClient:
    return TestClient(
        create_app(
            settings=Settings(_env_file=None),
            vault=MarkdownVault(tmp_path),
        )
    )


def test_health_and_note_round_trip(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    assert client.get("/healthz").json() == {"status": "ok"}

    created = client.put(
        "/api/notes/inbox/new.md",
        json={"content": "# New note\n"},
    )
    assert created.status_code == 200
    etag = created.headers["etag"]

    loaded = client.get("/api/notes/inbox/new.md")
    assert loaded.status_code == 200
    assert loaded.json()["title"] == "New note"
    assert loaded.headers["etag"] == etag

    updated = client.put(
        "/api/notes/inbox/new.md",
        headers={"If-Match": etag},
        json={"content": "# Updated note\n"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated note"


def test_api_rejects_blind_and_stale_updates(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    created = client.put("/api/notes/note.md", json={"content": "# One\n"})
    etag = created.headers["etag"]

    blind = client.put("/api/notes/note.md", json={"content": "# Blind\n"})
    assert blind.status_code == 428

    first_update = client.put(
        "/api/notes/note.md",
        headers={"If-Match": etag},
        json={"content": "# Two\n"},
    )
    assert first_update.status_code == 200

    stale = client.put(
        "/api/notes/note.md",
        headers={"If-Match": etag},
        json={"content": "# Three\n"},
    )
    assert stale.status_code == 409


def test_production_write_identity_is_required_and_trusted_header_is_forwarded(
    tmp_path: Path,
) -> None:
    client = TestClient(
        create_app(
            settings=Settings(_env_file=None, require_write_identity=True),
            vault=MarkdownVault(tmp_path),
        )
    )

    rejected = client.put(
        "/api/notes/inbox/auth-check.md",
        json={"content": "# Must not exist\n"},
    )
    assert rejected.status_code == 401
    assert not (tmp_path / "inbox" / "auth-check.md").exists()

    accepted = client.put(
        "/api/notes/inbox/auth-check.md",
        headers={"X-Forwarded-User": "ops-authenticated"},
        json={"content": "# Authenticated write\n"},
    )
    assert accepted.status_code == 200
    assert (tmp_path / "inbox" / "auth-check.md").read_text(encoding="utf-8") == (
        "# Authenticated write\n"
    )


def test_ai_status_and_probe(tmp_path: Path) -> None:
    client = TestClient(
        create_app(
            settings=Settings(_env_file=None),
            vault=MarkdownVault(tmp_path),
            ai_provider=FakeAIProvider(),
            chat_provider=FakeChatProvider(),
        )
    )

    status_response = client.get("/api/ai/status")
    assert status_response.json() == {
        "configured": True,
        "embedding_configured": True,
        "embedding_model": "qwen3.7-text-embedding",
        "embedding_dimensions": 1024,
        "rerank_configured": True,
        "rerank_model": "qwen3-rerank",
        "chat_configured": True,
        "chat_model": "gpt-5.6-sol",
        "chat_reasoning_effort": "low",
    }

    probe_response = client.post("/api/ai/probe")
    assert probe_response.status_code == 200
    payload = probe_response.json()
    assert payload["embedding_dimensions"] == 1024
    assert payload["rerank_results"][0]["index"] == 0
    assert payload["chat_model"] == "gpt-5.6-sol"
    assert "个人知识库" in payload["chat_response"]


def test_ai_models_status_and_split_probes(tmp_path: Path) -> None:
    client = TestClient(
        create_app(
            settings=Settings(_env_file=None),
            vault=MarkdownVault(tmp_path),
            ai_provider=FakeAIProvider(),
            chat_provider=FakeChatProvider(),
        )
    )

    status_response = client.get("/api/ai/models/status")
    assert status_response.status_code == 200
    assert status_response.json() == {
        "configured": True,
        "providers": [
            {
                "provider": "embedding",
                "configured": True,
                "model": "qwen3.7-text-embedding",
                "dimensions": 1024,
                "reasoning_effort": None,
            },
            {
                "provider": "rerank",
                "configured": True,
                "model": "qwen3-rerank",
                "dimensions": None,
                "reasoning_effort": None,
            },
            {
                "provider": "chat",
                "configured": True,
                "model": "gpt-5.6-sol",
                "dimensions": None,
                "reasoning_effort": "low",
            },
        ],
    }

    embedding = client.post("/api/ai/probe/embedding").json()
    assert embedding["status"] == "ok"
    assert embedding["healthy"] is True
    assert embedding["model"] == "qwen3.7-text-embedding"
    assert embedding["dimensions"] == 1024
    assert embedding["total_tokens"] == 11

    rerank = client.post("/api/ai/probe/rerank").json()
    assert rerank["status"] == "ok"
    assert rerank["model"] == "qwen3-rerank"
    assert rerank["total_tokens"] == 19

    chat = client.post("/api/ai/probe/chat").json()
    assert chat["status"] == "ok"
    assert chat["model"] == "gpt-5.6-sol"
    assert chat["reasoning_effort"] == "low"
    assert chat["total_tokens"] == 31


def test_split_ai_probe_returns_unconfigured_state(tmp_path: Path) -> None:
    client = client_for(tmp_path)

    response = client.post("/api/ai/probe/embedding")

    assert response.status_code == 200
    assert response.json() == {
        "provider": "embedding",
        "configured": False,
        "healthy": False,
        "status": "unconfigured",
        "model": None,
        "dimensions": None,
        "reasoning_effort": None,
        "total_tokens": None,
        "latency_ms": None,
        "error_type": "not_configured",
    }


def test_split_ai_probe_classifies_provider_failure(tmp_path: Path) -> None:
    client = TestClient(
        create_app(
            settings=Settings(_env_file=None),
            vault=MarkdownVault(tmp_path),
            ai_provider=FailingAIProvider(),
            chat_provider=FakeChatProvider(),
        )
    )

    response = client.post("/api/ai/probe/embedding")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "failed"
    assert payload["healthy"] is False
    assert payload["model"] == "qwen3.7-text-embedding"
    assert payload["dimensions"] == 1024
    assert payload["error_type"] == "billing"


def test_ai_probe_requires_all_configuration(tmp_path: Path) -> None:
    client = client_for(tmp_path)

    status_payload = client.get("/api/ai/status").json()
    assert status_payload["configured"] is False
    assert status_payload["embedding_configured"] is False
    assert status_payload["chat_configured"] is False

    response = client.post("/api/ai/probe")
    assert response.status_code == 503
    assert response.json()["detail"] == "AI providers are not fully configured"


def test_backlinks_endpoint_returns_note_summaries(tmp_path: Path) -> None:
    (tmp_path / "target.md").write_text("# Target\n", encoding="utf-8")
    (tmp_path / "source.md").write_text("See [[target|the target]].\n", encoding="utf-8")
    client = client_for(tmp_path)

    response = client.get("/api/backlinks/target.md")

    assert response.status_code == 200
    assert [item["path"] for item in response.json()] == ["source.md"]
    assert "content" not in response.json()[0]


def test_asset_endpoint_is_read_only_and_rejects_unsafe_types(tmp_path: Path) -> None:
    (tmp_path / "image.png").write_bytes(b"png")
    (tmp_path / "page.html").write_text("<script>bad()</script>", encoding="utf-8")
    client = client_for(tmp_path)

    image = client.get("/api/assets?path=image.png")
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/png")
    assert image.headers["x-content-type-options"] == "nosniff"

    blocked = client.get("/api/assets?path=page.html")
    assert blocked.status_code == 400
