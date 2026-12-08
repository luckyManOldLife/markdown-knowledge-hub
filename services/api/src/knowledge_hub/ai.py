from dataclasses import dataclass
import logging
import math
from typing import Any

import httpx

from .config import Settings


logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


DEFAULT_RERANK_INSTRUCTION = (
    "Given a user question, retrieve relevant passages that answer the question."
)


class AIProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        error_type: str = "provider_error",
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.error_type = error_type


@dataclass(frozen=True)
class EmbeddingBatch:
    model: str
    vectors: list[list[float]]
    total_tokens: int | None = None


@dataclass(frozen=True)
class RerankItem:
    index: int
    relevance_score: float


@dataclass(frozen=True)
class RerankBatch:
    model: str
    results: list[RerankItem]
    total_tokens: int | None = None


@dataclass(frozen=True)
class ChatCompletion:
    model: str
    content: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


def _post_json(
    client: httpx.Client,
    url: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    try:
        response = client.post(url, json=payload)
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as error:
        status_code = error.response.status_code
        raise AIProviderError(
            f"AI provider request failed with HTTP {status_code}",
            retryable=(
                status_code == 429
                or status_code >= 500
            ),
            error_type=_provider_http_error_type(status_code, error.response.text),
        ) from error
    except httpx.HTTPError as error:
        raise AIProviderError(
            "AI provider request failed",
            retryable=True,
            error_type="network",
        ) from error
    except ValueError as error:
        raise AIProviderError(
            "AI provider returned invalid JSON",
            error_type="invalid_response",
        ) from error
    if not isinstance(data, dict):
        raise AIProviderError(
            "AI provider returned a non-object response",
            error_type="invalid_response",
        )
    return data


def _provider_http_error_type(status_code: int, diagnostic: str) -> str:
    normalized = diagnostic.casefold()
    if "arrearage" in normalized or "insufficient" in normalized:
        return "billing"
    if status_code in {401, 403}:
        return "unauthorized"
    if status_code == 429:
        return "rate_limited"
    if status_code == 408:
        return "timeout"
    if status_code >= 500:
        return "upstream"
    return "http_" + str(status_code)


class AliyunAIProvider:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
    ) -> None:
        if not settings.ai_is_configured:
            raise ValueError("Aliyun AI provider configuration is incomplete")

        api_key = settings.dashscope_api_key
        assert api_key is not None
        self._embedding_url = self._join_url(
            settings.embedding_base_url,
            "embeddings",
        )
        self._rerank_url = str(settings.rerank_url)
        self._rerank_uses_compatible_api = "/compatible-api/" in self._rerank_url
        self.embedding_model = str(settings.embedding_model)
        self.embedding_dimensions = settings.embedding_dimensions
        self.rerank_model = str(settings.rerank_model)
        self._client = client or httpx.Client(
            timeout=settings.ai_request_timeout_seconds,
            headers={
                "Authorization": f"Bearer {api_key.get_secret_value()}",
                "Content-Type": "application/json",
            },
        )

    @staticmethod
    def _join_url(base_url: str | None, path: str) -> str:
        if base_url is None:
            raise ValueError("Base URL is required")
        return f"{base_url.rstrip('/')}/{path.lstrip('/')}"

    def embed(self, texts: list[str]) -> EmbeddingBatch:
        if not texts or any(not text.strip() for text in texts):
            raise ValueError("Embedding input must contain non-empty text")

        payload = {
            "model": self.embedding_model,
            "input": texts,
            "dimensions": self.embedding_dimensions,
            "encoding_format": "float",
        }
        data = _post_json(self._client, self._embedding_url, payload)
        raw_items = data.get("data")
        if not isinstance(raw_items, list) or len(raw_items) != len(texts):
            raise AIProviderError("Embedding provider returned an invalid item count")

        indexed_vectors: list[tuple[int, list[float]]] = []
        for position, item in enumerate(raw_items):
            if not isinstance(item, dict):
                raise AIProviderError("Embedding provider returned an invalid item")
            index = item.get("index", position)
            vector = item.get("embedding")
            if not isinstance(index, int) or not isinstance(vector, list):
                raise AIProviderError("Embedding provider returned malformed vector data")
            if len(vector) != self.embedding_dimensions:
                raise AIProviderError("Embedding provider returned an unexpected dimension")
            try:
                normalized_vector = [float(value) for value in vector]
            except (TypeError, ValueError) as error:
                raise AIProviderError("Embedding vector contains a non-number") from error
            if any(not math.isfinite(value) for value in normalized_vector):
                raise AIProviderError("Embedding vector contains a non-finite value")
            indexed_vectors.append((index, normalized_vector))

        indexed_vectors.sort(key=lambda pair: pair[0])
        usage = data.get("usage")
        return EmbeddingBatch(
            model=str(data.get("model", self.embedding_model)),
            vectors=[vector for _, vector in indexed_vectors],
            total_tokens=_usage_token(usage, "total_tokens"),
        )

    def rerank(
        self,
        query: str,
        documents: list[str],
        top_n: int,
        instruction: str = DEFAULT_RERANK_INSTRUCTION,
    ) -> RerankBatch:
        if not query.strip():
            raise ValueError("Rerank query must not be empty")
        if not documents or any(not document.strip() for document in documents):
            raise ValueError("Rerank documents must contain non-empty text")
        if not 1 <= top_n <= len(documents):
            raise ValueError("top_n must be between one and the document count")

        if self._rerank_uses_compatible_api:
            payload = {
                "model": self.rerank_model,
                "query": query,
                "documents": documents,
                "top_n": top_n,
                "instruct": instruction,
            }
        else:
            payload = {
                "model": self.rerank_model,
                "input": {
                    "query": query,
                    "documents": documents,
                },
                "parameters": {
                    "top_n": top_n,
                    "return_documents": False,
                    "instruct": instruction,
                },
            }

        data = _post_json(self._client, self._rerank_url, payload)
        result_container = data
        if not self._rerank_uses_compatible_api:
            output = data.get("output")
            if not isinstance(output, dict):
                raise AIProviderError("Rerank provider returned malformed output")
            result_container = output

        raw_results = result_container.get("results")
        if not isinstance(raw_results, list):
            raise AIProviderError("Rerank provider returned malformed results")

        results: list[RerankItem] = []
        for item in raw_results:
            if not isinstance(item, dict):
                raise AIProviderError("Rerank provider returned an invalid result")
            index = item.get("index")
            score = item.get("relevance_score")
            if not isinstance(index, int) or index < 0 or index >= len(documents):
                raise AIProviderError("Rerank provider returned an invalid document index")
            try:
                normalized_score = float(score)
            except (TypeError, ValueError) as error:
                raise AIProviderError("Rerank provider returned an invalid score") from error
            if not math.isfinite(normalized_score):
                raise AIProviderError("Rerank provider returned a non-finite score")
            results.append(RerankItem(index=index, relevance_score=normalized_score))

        usage = data.get("usage")
        return RerankBatch(
            model=str(data.get("model", self.rerank_model)),
            results=results,
            total_tokens=_usage_token(usage, "total_tokens"),
        )


class OpenAIChatProvider:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client | None = None,
    ) -> None:
        if not settings.chat_is_configured:
            raise ValueError("Chat provider configuration is incomplete")

        api_key = settings.openai_api_key
        assert api_key is not None
        self._completion_url = AliyunAIProvider._join_url(
            settings.openai_base_url,
            "chat/completions",
        )
        self.chat_model = str(settings.chat_model)
        self.reasoning_effort = settings.chat_reasoning_effort
        self.max_completion_tokens = settings.chat_max_completion_tokens
        self._client = client or httpx.Client(
            timeout=settings.ai_request_timeout_seconds,
            headers={
                "Authorization": f"Bearer {api_key.get_secret_value()}",
                "Content-Type": "application/json",
            },
        )

    def complete(
        self,
        messages: list[dict[str, str]],
        max_completion_tokens: int | None = None,
    ) -> ChatCompletion:
        if not messages:
            raise ValueError("Chat messages must not be empty")
        for message in messages:
            if message.get("role") not in {"system", "user", "assistant"}:
                raise ValueError("Chat message has an unsupported role")
            if not str(message.get("content", "")).strip():
                raise ValueError("Chat message content must not be empty")

        payload = {
            "model": self.chat_model,
            "messages": messages,
            "reasoning_effort": self.reasoning_effort,
            "max_completion_tokens": (
                max_completion_tokens or self.max_completion_tokens
            ),
        }
        data = _post_json(self._client, self._completion_url, payload)
        raw_choices = data.get("choices")
        if not isinstance(raw_choices, list) or not raw_choices:
            raise AIProviderError("Chat provider returned no choices")
        first_choice = raw_choices[0]
        if not isinstance(first_choice, dict):
            raise AIProviderError("Chat provider returned an invalid choice")
        message = first_choice.get("message")
        if not isinstance(message, dict):
            raise AIProviderError("Chat provider returned an invalid message")

        content = _chat_content(message.get("content"))
        if not content:
            raise AIProviderError("Chat provider returned empty content")

        usage = data.get("usage")
        return ChatCompletion(
            model=str(data.get("model", self.chat_model)),
            content=content,
            prompt_tokens=_usage_token(usage, "prompt_tokens"),
            completion_tokens=_usage_token(usage, "completion_tokens"),
            total_tokens=_usage_token(usage, "total_tokens"),
        )


def _chat_content(raw_content: Any) -> str:
    if isinstance(raw_content, str):
        return raw_content.strip()
    if not isinstance(raw_content, list):
        return ""

    text_parts: list[str] = []
    for part in raw_content:
        if not isinstance(part, dict):
            continue
        text = part.get("text")
        if isinstance(text, str):
            text_parts.append(text)
    return "\n".join(text_parts).strip()


def _usage_token(usage: Any, field: str) -> int | None:
    if not isinstance(usage, dict):
        return None
    value = usage.get(field)
    return value if isinstance(value, int) else None
