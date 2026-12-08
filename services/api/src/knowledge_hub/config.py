from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INDEX_EMBEDDING_DIMENSIONS = 1024

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MKH_",
        env_file=".env",
        extra="ignore",
    )

    vault_path: Path = Path("./data/vault")
    history_path: Path = Path("./runtime/history")
    trash_path: Path = Path("./runtime/trash")
    audit_path: Path = Path("./runtime/audit/events.jsonl")
    max_note_bytes: int = 2 * 1024 * 1024
    cors_origins: str = "http://127.0.0.1:8095,http://localhost:8095"
    database_url: SecretStr | None = None
    database_schema: str = "knowledge"

    index_scan_interval_seconds: float = Field(default=10.0, ge=1.0, le=3600.0)
    index_delete_grace_seconds: float = Field(default=30.0, ge=10.0, le=86400.0)
    indexer_health_path: Path = Path("/tmp/knowledge-hub-indexer-health")
    index_excluded_directories: str = "_templates"
    chunk_target_chars: int = Field(default=1200, ge=200, le=8000)
    chunk_max_chars: int = Field(default=2000, ge=400, le=12000)
    chunk_overlap_chars: int = Field(default=160, ge=0, le=2000)
    embedding_batch_size: int = Field(default=8, ge=1, le=64)
    lexical_retrieval_limit: int = Field(default=40, ge=1, le=200)
    dense_retrieval_limit: int = Field(default=40, ge=1, le=200)
    fusion_retrieval_limit: int = Field(default=40, ge=1, le=200)
    rerank_limit: int = Field(default=10, ge=1, le=50)
    rrf_k: int = Field(default=60, ge=1, le=1000)
    context_max_chars: int = Field(default=12000, ge=1000, le=100000)
    query_max_chars: int = Field(default=1000, ge=32, le=10000)
    answer_max_chars: int = Field(default=12000, ge=500, le=50000)
    citation_excerpt_chars: int = Field(default=600, ge=80, le=4000)
    ask_concurrency: int = Field(default=2, ge=1, le=16)
    ai_rate_limit_requests: int = Field(default=20, ge=1, le=1000)
    ai_rate_limit_window_seconds: float = Field(default=60.0, ge=1.0, le=3600.0)
    trusted_identity_header: str = Field(default="X-Forwarded-User", min_length=1, max_length=128)
    require_write_identity: bool = False
    provider_retry_attempts: int = Field(default=3, ge=1, le=8)
    provider_retry_base_seconds: float = Field(default=0.5, ge=0.1, le=10.0)
    provider_retry_max_seconds: float = Field(default=8.0, ge=0.1, le=60.0)

    dashscope_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="DASHSCOPE_API_KEY",
    )
    embedding_base_url: str | None = Field(
        default=None,
        validation_alias="EMBEDDING_BASE_URL",
    )
    embedding_model: str | None = Field(
        default=None,
        validation_alias="EMBEDDING_MODEL",
    )
    embedding_dimensions: int = Field(
        default=1024,
        validation_alias="EMBEDDING_DIMENSIONS",
        ge=64,
        le=2000,
    )
    rerank_url: str | None = Field(
        default=None,
        validation_alias="RERANK_URL",
    )
    rerank_model: str | None = Field(
        default=None,
        validation_alias="RERANK_MODEL",
    )

    openai_base_url: str | None = Field(
        default=None,
        validation_alias="OPENAI_BASE_URL",
    )
    openai_api_key: SecretStr | None = Field(
        default=None,
        validation_alias="OPENAI_API_KEY",
    )
    chat_model: str | None = Field(
        default=None,
        validation_alias="CHAT_MODEL",
    )
    chat_reasoning_effort: Literal[
        "none",
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    ] = Field(
        default="low",
        validation_alias="CHAT_REASONING_EFFORT",
    )
    chat_max_completion_tokens: int = Field(
        default=2048,
        validation_alias="CHAT_MAX_COMPLETION_TOKENS",
        ge=64,
        le=32768,
    )
    ai_request_timeout_seconds: float = Field(
        default=60.0,
        validation_alias="AI_REQUEST_TIMEOUT_SECONDS",
        gt=0,
        le=180,
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]

    @property
    def index_excluded_directory_set(self) -> set[str]:
        return {
            directory.strip()
            for directory in self.index_excluded_directories.split(",")
            if directory.strip()
        }

    @model_validator(mode="after")
    def validate_retrieval_settings(self) -> "Settings":
        if self.chunk_target_chars > self.chunk_max_chars:
            raise ValueError("chunk_target_chars must not exceed chunk_max_chars")
        if self.chunk_overlap_chars >= self.chunk_target_chars:
            raise ValueError("chunk_overlap_chars must be smaller than chunk_target_chars")
        if self.rerank_limit > self.fusion_retrieval_limit:
            raise ValueError("rerank_limit must not exceed fusion_retrieval_limit")
        if self.provider_retry_base_seconds > self.provider_retry_max_seconds:
            raise ValueError(
                "provider_retry_base_seconds must not exceed provider_retry_max_seconds"
            )
        return self

    def require_index_embedding_dimensions(self) -> None:
        if self.embedding_dimensions != INDEX_EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"embedding_dimensions must be {INDEX_EMBEDDING_DIMENSIONS} "
                "for the current pgvector schema"
            )

    @property
    def ai_is_configured(self) -> bool:
        return all(
            (
                self.dashscope_api_key,
                self.embedding_base_url,
                self.embedding_model,
                self.rerank_url,
                self.rerank_model,
            )
        )

    @property
    def chat_is_configured(self) -> bool:
        return all(
            (
                self.openai_base_url,
                self.openai_api_key,
                self.chat_model,
            )
        )

    @property
    def all_ai_is_configured(self) -> bool:
        return self.ai_is_configured and self.chat_is_configured
