import json
import logging

import httpx
import pytest

from knowledge_hub.ai import (
    AIProviderError,
    AliyunAIProvider,
    OpenAIChatProvider,
)
from knowledge_hub.config import Settings


def settings_for_ai(
    rerank_url: str = (
        "https://example.test/api/v1/services/rerank/text-rerank/text-rerank"
    ),
) -> Settings:
    return Settings(
        _env_file=None,
        DASHSCOPE_API_KEY="test-key",
        EMBEDDING_BASE_URL="https://example.test/compatible-mode/v1",
        EMBEDDING_MODEL="qwen3.7-text-embedding",
        EMBEDDING_DIMENSIONS=64,
        RERANK_URL=rerank_url,
        RERANK_MODEL="qwen3-rerank",
    )


def settings_for_chat() -> Settings:
    return Settings(
        _env_file=None,
        OPENAI_BASE_URL="http://proxy.test:8317/v1",
        OPENAI_API_KEY="proxy-key",
        CHAT_MODEL="gpt-5.6-sol",
        CHAT_REASONING_EFFORT="low",
        CHAT_MAX_COMPLETION_TOKENS=512,
    )


def test_embedding_and_native_rerank_requests() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        payload = json.loads(request.content)
        if request.url.path.endswith("/embeddings"):
            assert payload["dimensions"] == 64
            return httpx.Response(
                200,
                json={
                    "model": "qwen3.7-text-embedding",
                    "data": [
                        {"index": 1, "embedding": [0.2] * 64},
                        {"index": 0, "embedding": [0.1] * 64},
                    ],
                    "usage": {"total_tokens": 12},
                },
            )
        assert payload["input"]["query"] == "query"
        assert payload["parameters"]["instruct"].startswith("Given a user question")
        return httpx.Response(
            200,
            json={
                "output": {
                    "results": [
                        {"index": 1, "relevance_score": 0.91},
                        {"index": 0, "relevance_score": 0.21},
                    ]
                },
                "usage": {"total_tokens": 18},
            },
        )

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        headers={"Authorization": "Bearer test-key"},
    )
    provider = AliyunAIProvider(settings_for_ai(), client=client)

    embedding = provider.embed(["first", "second"])
    rerank = provider.rerank("query", ["first", "second"], top_n=2)

    assert embedding.vectors[0][0] == 0.1
    assert embedding.total_tokens == 12
    assert rerank.results[0].index == 1
    assert rerank.total_tokens == 18
    assert requests[0].url.path == "/compatible-mode/v1/embeddings"
    assert requests[1].url.path.endswith("/services/rerank/text-rerank/text-rerank")


def test_compatible_rerank_request() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/compatible-api/v1/reranks"
        assert payload["query"] == "query"
        assert "input" not in payload
        return httpx.Response(
            200,
            json={
                "model": "qwen3-rerank",
                "results": [{"index": 0, "relevance_score": 0.8}],
            },
        )

    provider = AliyunAIProvider(
        settings_for_ai("https://example.test/compatible-api/v1/reranks"),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    result = provider.rerank("query", ["document"], top_n=1)

    assert result.results[0].relevance_score == 0.8


def test_chat_completion_request() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/v1/chat/completions"
        assert payload["model"] == "gpt-5.6-sol"
        assert payload["reasoning_effort"] == "low"
        assert payload["max_completion_tokens"] == 128
        assert "tools" not in payload
        assert "functions" not in payload
        return httpx.Response(
            200,
            json={
                "model": "gpt-5.6-sol",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "知识库可以帮助保存和重新发现笔记。",
                        }
                    }
                ],
                "usage": {
                    "prompt_tokens": 20,
                    "completion_tokens": 12,
                    "total_tokens": 32,
                },
            },
        )

    provider = OpenAIChatProvider(
        settings_for_chat(),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    completion = provider.complete(
        [{"role": "user", "content": "知识库有什么作用？"}],
        max_completion_tokens=128,
    )

    assert completion.model == "gpt-5.6-sol"
    assert completion.content.startswith("知识库")
    assert completion.total_tokens == 32


def test_provider_rejects_unexpected_embedding_dimension() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "data": [{"index": 0, "embedding": [0.1] * 63}],
                },
            )
        )
    )
    provider = AliyunAIProvider(settings_for_ai(), client=client)

    with pytest.raises(AIProviderError, match="unexpected dimension"):
        provider.embed(["text"])


def test_provider_sanitizes_http_errors() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                401,
                json={"message": "secret provider diagnostic"},
            )
        )
    )
    provider = AliyunAIProvider(settings_for_ai(), client=client)

    with pytest.raises(AIProviderError) as captured:
        provider.embed(["text"])

    assert str(captured.value) == "AI provider request failed with HTTP 401"
    assert captured.value.retryable is False


@pytest.mark.parametrize("status_code", [429, 500, 503])
def test_provider_marks_transient_http_errors_retryable(status_code: int) -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status_code, json={"message": "temporary"})
        )
    )
    provider = AliyunAIProvider(settings_for_ai(), client=client)

    with pytest.raises(AIProviderError) as captured:
        provider.embed(["text"])

    assert captured.value.retryable is True


def test_provider_rejects_non_finite_embedding_and_rerank_values() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/embeddings"):
                return httpx.Response(
                    200,
                    json={"data": [{"index": 0, "embedding": ["nan"] * 64}]},
                )
        return httpx.Response(
            200,
            json={"output": {"results": [{"index": 0, "relevance_score": "inf"}]}},
        )

    provider = AliyunAIProvider(
        settings_for_ai(),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )

    with pytest.raises(AIProviderError, match="non-finite"):
        provider.embed(["text"])
    with pytest.raises(AIProviderError, match="non-finite"):
        provider.rerank("query", ["text"], top_n=1)


def test_provider_request_loggers_do_not_expose_urls_at_info_level() -> None:
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
