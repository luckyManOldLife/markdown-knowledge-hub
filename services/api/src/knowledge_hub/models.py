from datetime import datetime
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class NoteSummary(BaseModel):
    path: str
    title: str
    tags: list[str] = Field(default_factory=list)
    updated_at: datetime
    etag: str


class NoteDocument(NoteSummary):
    content: str


class NoteWrite(BaseModel):
    content: str


class RevisionSummary(BaseModel):
    revision_id: str
    created_at: datetime
    etag: str
    size: int = Field(ge=0)


class RevisionDocument(RevisionSummary):
    path: str
    content: str


class TrashSummary(BaseModel):
    trash_id: str
    path: str
    deleted_at: datetime
    etag: str
    size: int = Field(ge=0)


class AIStatus(BaseModel):
    configured: bool
    embedding_configured: bool
    embedding_model: str | None = None
    embedding_dimensions: int | None = None
    rerank_configured: bool
    rerank_model: str | None = None
    chat_configured: bool
    chat_model: str | None = None
    chat_reasoning_effort: str | None = None


class AIRerankProbeResult(BaseModel):
    index: int
    relevance_score: float


class AIProbeResult(BaseModel):
    status: str
    embedding_model: str
    embedding_dimensions: int
    embedding_total_tokens: int | None = None
    rerank_model: str
    rerank_results: list[AIRerankProbeResult]
    rerank_total_tokens: int | None = None
    chat_model: str
    chat_response: str
    chat_total_tokens: int | None = None


class AIModelProviderStatus(BaseModel):
    provider: Literal["embedding", "rerank", "chat"]
    configured: bool
    model: str | None = None
    dimensions: int | None = None
    reasoning_effort: str | None = None


class AIModelsStatus(BaseModel):
    configured: bool
    providers: list[AIModelProviderStatus]


class AIModelProbeResult(BaseModel):
    provider: Literal["embedding", "rerank", "chat"]
    configured: bool
    healthy: bool
    status: Literal["ok", "unconfigured", "failed"]
    model: str | None = None
    dimensions: int | None = None
    reasoning_effort: str | None = None
    total_tokens: int | None = None
    latency_ms: float | None = None
    error_type: str | None = None


class DegradedReason(StrEnum):
    EMBEDDING_UNAVAILABLE = "embedding_unavailable"
    RERANK_UNAVAILABLE = "rerank_unavailable"
    INDEX_NOT_READY = "index_not_ready"


class Citation(BaseModel):
    id: int = Field(ge=1)
    chunk_id: int = Field(ge=1)
    path: str
    title: str
    heading_path: list[str] = Field(default_factory=list)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    excerpt: str

    @model_validator(mode="after")
    def validate_line_range(self) -> "Citation":
        if self.end_line < self.start_line:
            raise ValueError("end_line must not precede start_line")
        return self


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    limit: int = Field(default=10, ge=1, le=50)
    scope_kind: Literal["all", "folder", "note"] = "all"
    scope_path: str | None = Field(default=None, max_length=1024)

    @model_validator(mode="after")
    def validate_scope(self) -> "SearchRequest":
        _validate_retrieval_scope(self.scope_kind, self.scope_path)
        return self


class SearchResult(BaseModel):
    chunk_id: int = Field(ge=1)
    path: str
    title: str
    heading_path: list[str] = Field(default_factory=list)
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    excerpt: str
    lexical_rank: int | None = Field(default=None, ge=1)
    dense_rank: int | None = Field(default=None, ge=1)
    rrf_score: float = Field(ge=0)
    rerank_score: float | None = None

    @model_validator(mode="after")
    def validate_line_range(self) -> "SearchResult":
        if self.end_line < self.start_line:
            raise ValueError("end_line must not precede start_line")
        return self


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResult]
    degraded: bool = False
    degraded_reasons: list[DegradedReason] = Field(default_factory=list)
    embedding_model: str | None = None
    rerank_model: str | None = None


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    scope_kind: Literal["all", "folder", "note"] = "all"
    scope_path: str | None = Field(default=None, max_length=1024)

    @model_validator(mode="after")
    def validate_scope(self) -> "AskRequest":
        _validate_retrieval_scope(self.scope_kind, self.scope_path)
        return self


class PatchRequest(BaseModel):
    path: str = Field(min_length=1, max_length=1024)
    instruction: str = Field(min_length=1, max_length=1000)


class AnswerModels(BaseModel):
    embedding: str | None = None
    rerank: str | None = None
    chat: str | None = None


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    models: AnswerModels
    degraded: bool = False
    degraded_reasons: list[DegradedReason] = Field(default_factory=list)
    citation_valid: bool = True


def _validate_retrieval_scope(
    scope_kind: Literal["all", "folder", "note"],
    scope_path: str | None,
) -> None:
    if scope_kind == "all":
        if scope_path not in (None, ""):
            raise ValueError("scope_path must be empty when scope_kind is all")
        return
    if not scope_path or not scope_path.strip():
        raise ValueError("scope_path is required for folder and note scopes")
    path = scope_path.strip()
    if path != scope_path or "\\" in path:
        raise ValueError("scope_path must use a normalized POSIX path")
    relative = PurePosixPath(path)
    if (
        relative.is_absolute()
        or relative.as_posix() != path
        or any(part in {"", ".", ".."} or part.startswith(".") for part in relative.parts)
    ):
        raise ValueError("scope_path must be a safe relative path")
    if scope_kind == "note" and relative.suffix.lower() != ".md":
        raise ValueError("note scope_path must end with .md")


class PatchResponse(BaseModel):
    path: str
    instruction: str
    base_etag: str
    proposed_content: str
    model: str


class IndexStatus(BaseModel):
    ready: bool
    documents: int = Field(ge=0)
    chunks: int = Field(ge=0)
    failed_documents: int = Field(ge=0)
    last_run_status: str | None = None
    last_run_started_at: datetime | None = None
    last_run_finished_at: datetime | None = None
    last_success_at: datetime | None = None
    embedding_model: str | None = None
    embedding_dimensions: int | None = None
    chunker_version: str | None = None
