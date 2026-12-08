from threading import BoundedSemaphore
import json
import logging
import time

import psycopg
from fastapi import FastAPI, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware

from .ai import AIProviderError, AliyunAIProvider, OpenAIChatProvider
from .assistant import KnowledgeAssistant
from .config import Settings
from .database import DatabaseUnavailable, probe_database
from .history import AuditStore, HistoryNotFound, RevisionStore, TrashNotFound, TrashStore
from .models import (
    AIProbeResult,
    AIModelProbeResult,
    AIModelProviderStatus,
    AIModelsStatus,
    AIRerankProbeResult,
    AIStatus,
    AskRequest,
    AskResponse,
    IndexStatus,
    NoteDocument,
    NoteSummary,
    NoteWrite,
    PatchRequest,
    PatchResponse,
    SearchRequest,
    SearchResponse,
    RevisionDocument,
    RevisionSummary,
    TrashSummary,
)
from .repository import IndexRepository, IndexRepositoryError
from .retrieval import HybridRetriever
from .security import MetricsRegistry, SlidingWindowLimiter, actor_digest

LOGGER = logging.getLogger("knowledge_hub.api")


def _configure_application_logging() -> None:
    application_logger = logging.getLogger("knowledge_hub")
    application_logger.setLevel(logging.INFO)
    if application_logger.handlers:
        return

    uvicorn_logger = logging.getLogger("uvicorn")
    if uvicorn_logger.handlers:
        application_logger.handlers.extend(uvicorn_logger.handlers)
        application_logger.propagate = False


def _log_event(event: str, **fields: object) -> None:
    LOGGER.info(json.dumps({"event": event, **fields}, ensure_ascii=False, sort_keys=True))


def _log_warning(event: str, **fields: object) -> None:
    LOGGER.warning(json.dumps({"event": event, **fields}, ensure_ascii=False, sort_keys=True))


from .store import (
    AssetNotFound,
    AssetTooLarge,
    InvalidAssetPath,
    InvalidNotePath,
    MarkdownVault,
    NoteConflict,
    NoteNotFound,
    NoteTooLarge,
    PreconditionRequired,
)


def create_app(
    settings: Settings | None = None,
    vault: MarkdownVault | None = None,
    ai_provider: AliyunAIProvider | None = None,
    chat_provider: OpenAIChatProvider | None = None,
    index_repository: IndexRepository | None = None,
    knowledge_assistant: KnowledgeAssistant | None = None,
) -> FastAPI:
    _configure_application_logging()
    active_settings = settings or Settings()
    active_vault = vault or MarkdownVault(
        active_settings.vault_path,
        active_settings.max_note_bytes,
    )
    revision_store = RevisionStore(active_settings.history_path)
    trash_store = TrashStore(active_settings.trash_path)
    audit_store = AuditStore(active_settings.audit_path)

    active_ai_provider = ai_provider
    if active_ai_provider is None and active_settings.ai_is_configured:
        active_ai_provider = AliyunAIProvider(active_settings)

    active_chat_provider = chat_provider
    if active_chat_provider is None and active_settings.chat_is_configured:
        active_chat_provider = OpenAIChatProvider(active_settings)

    active_index_repository = index_repository
    if active_index_repository is None and active_settings.database_url is not None:
        candidate_repository = IndexRepository(
            active_settings.database_url.get_secret_value(),
            active_settings.database_schema,
        )
        try:
            candidate_repository.ensure_ready()
        except (IndexRepositoryError, psycopg.Error):
            pass
        else:
            active_index_repository = candidate_repository

    active_knowledge_assistant = knowledge_assistant
    if (
        active_knowledge_assistant is None
        and active_index_repository is not None
        and active_ai_provider is not None
        and active_chat_provider is not None
    ):
        try:
            retriever = HybridRetriever(
                active_settings,
                active_index_repository,
                active_ai_provider,
            )
        except ValueError:
            pass
        else:
            active_knowledge_assistant = KnowledgeAssistant(
                active_settings,
                retriever,
                active_chat_provider,
            )

    ai_request_slots = BoundedSemaphore(active_settings.ask_concurrency)
    ai_rate_limiter = SlidingWindowLimiter(
        active_settings.ai_rate_limit_requests,
        active_settings.ai_rate_limit_window_seconds,
    )
    metrics = MetricsRegistry()

    def actor_for(request: Request) -> str | None:
        return request.headers.get(active_settings.trusted_identity_header)

    def request_key(request: Request) -> str:
        return actor_for(request) or (request.client.host if request.client else "unknown")

    def require_write_actor(request: Request) -> str | None:
        actor = actor_for(request)
        if active_settings.require_write_identity and not actor:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authenticated identity is required",
            )
        return actor

    def record_audit(
        action: str,
        *,
        note_path: str | None,
        actor: str | None,
        metadata: dict[str, object] | None = None,
    ) -> None:
        try:
            audit_store.record(
                action,
                note_path=note_path,
                actor_hash=actor_digest(actor),
                metadata=metadata,
            )
        except OSError as error:
            _log_warning("audit_record_failed", action=action, reason=error.__class__.__name__)

    def record_revision(document: NoteDocument) -> None:
        try:
            revision_store.record(document.path, document.content, document.etag)
        except OSError as error:
            _log_warning(
                "revision_record_failed",
                path_chars=len(document.path),
                reason=error.__class__.__name__,
            )

    application = FastAPI(
        title="Markdown Knowledge Hub API",
        version="0.1.0",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["DELETE", "GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Content-Type", "If-Match"],
        expose_headers=["ETag"],
    )

    @application.get("/healthz")
    def health() -> dict[str, str]:
        result = {"status": "ok"}
        if active_settings.database_url is None:
            return result

        try:
            database = probe_database(
                active_settings.database_url.get_secret_value(),
                active_settings.database_schema,
            )
        except DatabaseUnavailable as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database unavailable",
            ) from error

        result.update(
            {
                "database": database.database,
                "database_user": database.user,
                "database_schema": database.schema,
                "pgvector": database.vector_version,
            }
        )
        return result

    @application.get("/metrics", response_class=PlainTextResponse)
    def prometheus_metrics() -> PlainTextResponse:
        return PlainTextResponse(
            metrics.render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @application.get("/api/notes", response_model=list[NoteSummary])
    def list_notes() -> list[NoteSummary]:
        return active_vault.list_notes()

    @application.get(
        "/api/backlinks/{note_path:path}",
        response_model=list[NoteSummary],
        summary="List notes linking to a note",
    )
    def list_backlinks(note_path: str) -> list[NoteSummary]:
        try:
            return active_vault.backlinks(note_path)
        except InvalidNotePath as error:
            raise HTTPException(status_code=400, detail="Invalid note path") from error

    @application.get(
        "/api/assets",
        summary="Read a safe, read-only Vault attachment",
        response_class=FileResponse,
    )
    def read_asset(asset_path: str = Query(alias="path", min_length=1, max_length=1024)) -> FileResponse:
        try:
            path, media_type = active_vault.asset(asset_path)
        except InvalidAssetPath as error:
            raise HTTPException(status_code=400, detail="Invalid asset path") from error
        except AssetNotFound as error:
            raise HTTPException(status_code=404, detail="Asset not found") from error
        except AssetTooLarge as error:
            raise HTTPException(status_code=413, detail="Asset is too large") from error
        response = FileResponse(
            path,
            media_type=media_type,
            content_disposition_type="inline",
            filename=path.name,
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "private, max-age=60"
        return response

    @application.get("/api/notes/{note_path:path}/history", response_model=list[RevisionSummary])
    def list_history(note_path: str) -> list[RevisionSummary]:
        try:
            active_vault.read(note_path)
        except NoteNotFound as error:
            raise HTTPException(status_code=404, detail="Note not found") from error
        except InvalidNotePath as error:
            raise HTTPException(status_code=400, detail="Invalid note path") from error
        return [
            RevisionSummary(
                revision_id=item.revision_id,
                created_at=item.created_at,
                etag=item.etag,
                size=item.size,
            )
            for item in revision_store.list(note_path)
        ]

    @application.get(
        "/api/notes/{note_path:path}/history/{revision_id}",
        response_model=RevisionDocument,
    )
    def read_history(note_path: str, revision_id: str) -> RevisionDocument:
        try:
            revision, content = revision_store.read(note_path, revision_id)
        except HistoryNotFound as error:
            raise HTTPException(status_code=404, detail="Revision not found") from error
        return RevisionDocument(
            revision_id=revision.revision_id,
            created_at=revision.created_at,
            etag=revision.etag,
            size=revision.size,
            path=revision.note_path,
            content=content,
        )

    @application.post(
        "/api/notes/{note_path:path}/history/{revision_id}/restore",
        response_model=NoteDocument,
    )
    def restore_history(
        note_path: str,
        revision_id: str,
        request: Request,
        response: Response,
        if_match: str | None = Header(default=None),
    ) -> NoteDocument:
        actor = require_write_actor(request)
        try:
            _revision, content = revision_store.read(note_path, revision_id)
            current = active_vault.read(note_path)
            restored = active_vault.write(note_path, content, if_match)
        except HistoryNotFound as error:
            raise HTTPException(status_code=404, detail="Revision not found") from error
        except NoteNotFound as error:
            raise HTTPException(status_code=404, detail="Note not found") from error
        except PreconditionRequired as error:
            raise HTTPException(status_code=428, detail="If-Match is required") from error
        except NoteConflict as error:
            raise HTTPException(
                status_code=409,
                detail={"message": "The note changed after it was loaded", "current_etag": error.current_etag},
            ) from error
        record_revision(current)
        response.headers["ETag"] = restored.etag
        metrics.increment("note_restore_total")
        record_audit(
            "note_restore",
            note_path=note_path,
            actor=actor,
            metadata={"revision_id": revision_id},
        )
        _log_event("note_restore", actor_present=actor is not None, actor_hash=actor_digest(actor))
        return restored

    @application.delete("/api/notes/{note_path:path}", status_code=204)
    def delete_note(
        note_path: str,
        request: Request,
        if_match: str | None = Header(default=None),
    ) -> Response:
        actor = require_write_actor(request)
        try:
            current = active_vault.remove(note_path, if_match)
            entry = trash_store.stage(current.path, current.content, current.etag)
            active_vault.remove_file(note_path)
        except NoteNotFound as error:
            raise HTTPException(status_code=404, detail="Note not found") from error
        except InvalidNotePath as error:
            raise HTTPException(status_code=400, detail="Invalid note path") from error
        except PreconditionRequired as error:
            raise HTTPException(status_code=428, detail="If-Match is required") from error
        except NoteConflict as error:
            raise HTTPException(
                status_code=409,
                detail={"message": "The note changed after it was loaded", "current_etag": error.current_etag},
            ) from error
        metrics.increment("note_delete_total")
        record_audit(
            "note_delete",
            note_path=current.path,
            actor=actor,
            metadata={"trash_id": entry.trash_id},
        )
        _log_event(
            "note_delete",
            trash_id=entry.trash_id,
            actor_present=actor is not None,
            actor_hash=actor_digest(actor),
        )
        return Response(status_code=204)

    @application.get("/api/trash", response_model=list[TrashSummary])
    def list_trash() -> list[TrashSummary]:
        return [
            TrashSummary(
                trash_id=item.trash_id,
                path=item.note_path,
                deleted_at=item.deleted_at,
                etag=item.etag,
                size=item.size,
            )
            for item in trash_store.list()
        ]

    @application.post("/api/trash/{trash_id}/restore", response_model=NoteDocument)
    def restore_trash(
        trash_id: str,
        request: Request,
        response: Response,
    ) -> NoteDocument:
        actor = require_write_actor(request)
        try:
            entry, content = trash_store.read(trash_id)
            try:
                active_vault.read(entry.note_path)
            except NoteNotFound:
                pass
            else:
                raise HTTPException(status_code=409, detail="A note already exists at this path")
            restored = active_vault.write(entry.note_path, content, None)
            trash_store.purge(trash_id)
        except TrashNotFound as error:
            raise HTTPException(status_code=404, detail="Trash entry not found") from error
        except InvalidNotePath as error:
            raise HTTPException(status_code=400, detail="Invalid note path") from error
        except NoteTooLarge as error:
            raise HTTPException(status_code=413, detail="Note is too large") from error
        response.headers["ETag"] = restored.etag
        metrics.increment("trash_restore_total")
        record_audit(
            "trash_restore",
            note_path=restored.path,
            actor=actor,
            metadata={"trash_id": trash_id},
        )
        _log_event("trash_restore", actor_present=actor is not None, actor_hash=actor_digest(actor))
        return restored

    @application.get("/api/notes/{note_path:path}", response_model=NoteDocument)
    def read_note(note_path: str, response: Response) -> NoteDocument:
        try:
            document = active_vault.read(note_path)
        except NoteNotFound as error:
            raise HTTPException(status_code=404, detail="Note not found") from error
        except InvalidNotePath as error:
            raise HTTPException(status_code=400, detail="Invalid note path") from error
        except NoteTooLarge as error:
            raise HTTPException(status_code=413, detail="Note is too large") from error
        response.headers["ETag"] = document.etag
        return document

    @application.put("/api/notes/{note_path:path}", response_model=NoteDocument)
    def write_note(
        note_path: str,
        payload: NoteWrite,
        response: Response,
        request: Request,
        if_match: str | None = Header(default=None),
    ) -> NoteDocument:
        actor = require_write_actor(request)
        try:
            try:
                current = active_vault.read(note_path)
            except NoteNotFound:
                current = None
            document = active_vault.write(note_path, payload.content, if_match)
        except InvalidNotePath as error:
            raise HTTPException(status_code=400, detail="Invalid note path") from error
        except NoteTooLarge as error:
            raise HTTPException(status_code=413, detail="Note is too large") from error
        except PreconditionRequired as error:
            raise HTTPException(
                status_code=status.HTTP_428_PRECONDITION_REQUIRED,
                detail="If-Match is required when updating an existing note",
            ) from error
        except NoteConflict as error:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "The note changed after it was loaded",
                    "current_etag": error.current_etag,
                },
            ) from error
        if current is not None:
            record_revision(current)
        response.headers["ETag"] = document.etag
        metrics.increment("note_write_total")
        record_audit(
            "note_write",
            note_path=document.path,
            actor=actor,
            metadata={"content_chars": len(payload.content)},
        )
        _log_event(
            "note_write",
            path_chars=len(note_path),
            content_chars=len(payload.content),
            actor_present=actor is not None,
            actor_hash=actor_digest(actor),
        )
        return document

    def require_ready_index() -> None:
        if active_index_repository is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge index is unavailable",
            )
        try:
            current_status = active_index_repository.status()
        except (IndexRepositoryError, psycopg.Error) as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge index is unavailable",
            ) from error
        if not current_status.ready:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge index is not ready",
            )

    @application.get(
        "/api/index/status",
        response_model=IndexStatus,
        summary="Read knowledge index status",
    )
    def index_status() -> IndexStatus:
        if active_index_repository is None:
            _log_warning("index_status", ready=False, reason="unavailable")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge index is unavailable",
            )
        try:
            result = active_index_repository.status()
        except (IndexRepositoryError, psycopg.Error) as error:
            _log_warning("index_status", ready=False, reason="unavailable")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge index is unavailable",
            ) from error
        _log_event(
            "index_status",
            ready=result.ready,
            documents=result.documents,
            chunks=result.chunks,
            failed_documents=result.failed_documents,
        )
        return result

    @application.post(
        "/api/search",
        response_model=SearchResponse,
        summary="Search indexed Markdown notes",
        description=(
            "Returns hybrid keyword and semantic results from the indexed private "
            "Markdown vault. Results may report a degraded retrieval path."
        ),
    )
    def search_knowledge(payload: SearchRequest, request: Request) -> SearchResponse:
        started = time.perf_counter()
        metrics.increment("search_request_total")
        require_ready_index()
        if active_knowledge_assistant is None:
            _log_warning("search", query_chars=len(payload.query), reason="unavailable")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge search is unavailable",
            )
        if not ai_rate_limiter.allow(request_key(request)):
            metrics.increment("ai_rate_limited_total")
            _log_warning("search", query_chars=len(payload.query), reason="rate_limited")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="AI request rate limit exceeded",
            )
        if not ai_request_slots.acquire(blocking=False):
            _log_warning("search", query_chars=len(payload.query), reason="busy")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many AI requests",
            )
        try:
            if payload.scope_kind == "all":
                result = active_knowledge_assistant.search(payload.query, payload.limit)
            else:
                result = active_knowledge_assistant.search(
                    payload.query,
                    payload.limit,
                    payload.scope_kind,
                    payload.scope_path,
                )
            _log_event(
                "search",
                query_chars=len(payload.query),
                scope_kind=payload.scope_kind,
                scope_path_chars=len(payload.scope_path or ""),
                result_count=len(result.results),
                degraded=result.degraded,
                degraded_reasons=[reason.value for reason in result.degraded_reasons],
                embedding_model=result.embedding_model,
                rerank_model=result.rerank_model,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                actor_present=actor_for(request) is not None,
            )
            return result
        except ValueError as error:
            _log_warning("search", query_chars=len(payload.query), reason="validation")
            raise HTTPException(status_code=400, detail=str(error)) from error
        except AIProviderError as error:
            _log_warning("search", query_chars=len(payload.query), reason="provider")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="AI provider request failed",
            ) from error
        except (IndexRepositoryError, psycopg.Error) as error:
            _log_warning("search", query_chars=len(payload.query), reason="index")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge index is unavailable",
            ) from error
        finally:
            ai_request_slots.release()

    @application.post(
        "/api/ai/ask",
        response_model=AskResponse,
        summary="Answer from indexed Markdown notes",
        description=(
            "Answers only from retrieved note chunks. Citation identifiers are "
            "validated and mapped to server-side paths and line ranges."
        ),
    )
    def ask_knowledge(payload: AskRequest, request: Request) -> AskResponse:
        started = time.perf_counter()
        metrics.increment("ask_request_total")
        require_ready_index()
        if active_knowledge_assistant is None:
            _log_warning("ask", question_chars=len(payload.question), reason="unavailable")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge assistant is unavailable",
            )
        if not ai_rate_limiter.allow(request_key(request)):
            metrics.increment("ai_rate_limited_total")
            _log_warning("ask", question_chars=len(payload.question), reason="rate_limited")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="AI request rate limit exceeded",
            )
        if not ai_request_slots.acquire(blocking=False):
            _log_warning("ask", question_chars=len(payload.question), reason="busy")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many AI requests",
            )
        try:
            if payload.scope_kind == "all":
                result = active_knowledge_assistant.ask(payload.question)
            else:
                result = active_knowledge_assistant.ask(
                    payload.question,
                    payload.scope_kind,
                    payload.scope_path,
                )
            _log_event(
                "ask",
                question_chars=len(payload.question),
                scope_kind=payload.scope_kind,
                scope_path_chars=len(payload.scope_path or ""),
                answer_chars=len(result.answer),
                citation_count=len(result.citations),
                citation_valid=result.citation_valid,
                embedding_model=result.models.embedding,
                rerank_model=result.models.rerank,
                chat_model=result.models.chat,
                degraded=result.degraded,
                degraded_reasons=[reason.value for reason in result.degraded_reasons],
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                actor_present=actor_for(request) is not None,
            )
            return result
        except ValueError as error:
            _log_warning("ask", question_chars=len(payload.question), reason="validation")
            raise HTTPException(status_code=400, detail=str(error)) from error
        except AIProviderError as error:
            _log_warning("ask", question_chars=len(payload.question), reason="provider")
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="AI provider request failed",
            ) from error
        except (IndexRepositoryError, psycopg.Error) as error:
            _log_warning("ask", question_chars=len(payload.question), reason="index")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge index is unavailable",
            ) from error
        finally:
            ai_request_slots.release()

    @application.post(
        "/api/ai/patch",
        response_model=PatchResponse,
        summary="Generate a reviewable Markdown patch",
    )
    def generate_patch(payload: PatchRequest, request: Request) -> PatchResponse:
        started = time.perf_counter()
        metrics.increment("patch_request_total")
        if active_knowledge_assistant is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Knowledge patch assistant is unavailable",
            )
        if not ai_rate_limiter.allow(request_key(request)):
            metrics.increment("ai_rate_limited_total")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="AI request rate limit exceeded",
            )
        if not ai_request_slots.acquire(blocking=False):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many AI requests",
            )
        try:
            try:
                note = active_vault.read(payload.path)
            except NoteNotFound as error:
                raise HTTPException(status_code=404, detail="Note not found") from error
            except InvalidNotePath as error:
                raise HTTPException(status_code=400, detail="Invalid note path") from error
            result = active_knowledge_assistant.generate_patch(
                path=note.path,
                original_content=note.content,
                instruction=payload.instruction,
                base_etag=note.etag,
            )
            _log_event(
                "patch_generate",
                path_chars=len(note.path),
                instruction_chars=len(payload.instruction),
                proposed_chars=len(result.proposed_content),
                model=result.model,
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                actor_present=actor_for(request) is not None,
            )
            return result
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        except AIProviderError as error:
            _log_warning("patch_generate", reason=error.error_type)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="AI provider request failed",
            ) from error
        finally:
            ai_request_slots.release()

    def _probe_model_name(provider: str) -> str | None:
        if provider == "chat":
            return active_chat_provider.chat_model if active_chat_provider else None
        if provider == "rerank":
            return active_ai_provider.rerank_model if active_ai_provider else None
        return active_ai_provider.embedding_model if active_ai_provider else None

    def _unconfigured_probe_result(provider: str) -> AIModelProbeResult:
        if provider not in {"embedding", "rerank", "chat"}:
            raise HTTPException(status_code=404, detail="AI provider not found")
        return AIModelProbeResult(
            provider=provider,  # type: ignore[arg-type]
            configured=False,
            healthy=False,
            status="unconfigured",
            error_type="not_configured",
        )

    @application.get("/api/ai/status", response_model=AIStatus)
    def ai_status() -> AIStatus:
        embedding_configured = active_ai_provider is not None
        chat_configured = active_chat_provider is not None
        return AIStatus(
            configured=embedding_configured and chat_configured,
            embedding_configured=embedding_configured,
            embedding_model=(
                active_ai_provider.embedding_model if active_ai_provider else None
            ),
            embedding_dimensions=(
                active_ai_provider.embedding_dimensions if active_ai_provider else None
            ),
            rerank_configured=embedding_configured,
            rerank_model=(active_ai_provider.rerank_model if active_ai_provider else None),
            chat_configured=chat_configured,
            chat_model=(active_chat_provider.chat_model if active_chat_provider else None),
            chat_reasoning_effort=(
                active_chat_provider.reasoning_effort
                if active_chat_provider
                else None
            ),
        )

    @application.get("/api/ai/models/status", response_model=AIModelsStatus)
    def ai_models_status() -> AIModelsStatus:
        embedding_configured = active_ai_provider is not None
        chat_configured = active_chat_provider is not None
        return AIModelsStatus(
            configured=embedding_configured and chat_configured,
            providers=[
                AIModelProviderStatus(
                    provider="embedding",
                    configured=embedding_configured,
                    model=(
                        active_ai_provider.embedding_model
                        if active_ai_provider
                        else None
                    ),
                    dimensions=(
                        active_ai_provider.embedding_dimensions
                        if active_ai_provider
                        else None
                    ),
                ),
                AIModelProviderStatus(
                    provider="rerank",
                    configured=embedding_configured,
                    model=(
                        active_ai_provider.rerank_model
                        if active_ai_provider
                        else None
                    ),
                ),
                AIModelProviderStatus(
                    provider="chat",
                    configured=chat_configured,
                    model=(
                        active_chat_provider.chat_model
                        if active_chat_provider
                        else None
                    ),
                    reasoning_effort=(
                        active_chat_provider.reasoning_effort
                        if active_chat_provider
                        else None
                    ),
                ),
            ],
        )

    @application.post(
        "/api/ai/probe/{provider}",
        response_model=AIModelProbeResult,
    )
    def probe_ai_provider(provider: str) -> AIModelProbeResult:
        if provider not in {"embedding", "rerank", "chat"}:
            raise HTTPException(status_code=404, detail="AI provider not found")

        started = time.perf_counter()
        try:
            if provider == "embedding":
                if active_ai_provider is None:
                    return _unconfigured_probe_result("embedding")
                result = active_ai_provider.embed(
                    ["个人知识库可以帮助整理、检索和复用长期积累的笔记。"]
                )
                return AIModelProbeResult(
                    provider="embedding",
                    configured=True,
                    healthy=True,
                    status="ok",
                    model=result.model,
                    dimensions=active_ai_provider.embedding_dimensions,
                    total_tokens=result.total_tokens,
                    latency_ms=round((time.perf_counter() - started) * 1000, 2),
                )

            if provider == "rerank":
                if active_ai_provider is None:
                    return _unconfigured_probe_result("rerank")
                result = active_ai_provider.rerank(
                    query="个人知识库有什么作用？",
                    documents=[
                        "个人知识库可以集中保存笔记，并通过检索重新发现已有知识。",
                        "今天北京的天气晴朗，适合户外活动。",
                        "数据库备份应定期验证恢复流程。",
                    ],
                    top_n=2,
                )
                return AIModelProbeResult(
                    provider="rerank",
                    configured=True,
                    healthy=True,
                    status="ok",
                    model=result.model,
                    total_tokens=result.total_tokens,
                    latency_ms=round((time.perf_counter() - started) * 1000, 2),
                )

            if active_chat_provider is None:
                return _unconfigured_probe_result("chat")
            result = active_chat_provider.complete(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "你是知识库问答助手。只根据给出的事实回答，"
                            "不要添加未提供的信息。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            "事实：个人知识库可以集中保存笔记，并帮助重新发现"
                            "已有知识。问题：个人知识库有什么作用？"
                        ),
                    },
                ],
            )
            return AIModelProbeResult(
                provider="chat",
                configured=True,
                healthy=True,
                status="ok",
                model=result.model,
                reasoning_effort=active_chat_provider.reasoning_effort,
                total_tokens=result.total_tokens,
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
            )
        except AIProviderError as error:
            return AIModelProbeResult(
                provider=provider,  # type: ignore[arg-type]
                configured=True,
                healthy=False,
                status="failed",
                model=_probe_model_name(provider),
                dimensions=(
                    active_ai_provider.embedding_dimensions
                    if provider == "embedding" and active_ai_provider
                    else None
                ),
                reasoning_effort=(
                    active_chat_provider.reasoning_effort
                    if provider == "chat" and active_chat_provider
                    else None
                ),
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
                error_type=error.error_type,
            )

    @application.post("/api/ai/probe", response_model=AIProbeResult)
    def probe_ai() -> AIProbeResult:
        if active_ai_provider is None or active_chat_provider is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI providers are not fully configured",
            )

        try:
            embedding = active_ai_provider.embed(
                ["个人知识库可以帮助整理、检索和复用长期积累的笔记。"]
            )
            rerank = active_ai_provider.rerank(
                query="个人知识库有什么作用？",
                documents=[
                    "个人知识库可以集中保存笔记，并通过检索重新发现已有知识。",
                    "今天北京的天气晴朗，适合户外活动。",
                    "数据库备份应定期验证恢复流程。",
                ],
                top_n=2,
            )
            chat = active_chat_provider.complete(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "你是知识库问答助手。只根据给出的事实回答，"
                            "不要添加未提供的信息。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            "事实：个人知识库可以集中保存笔记，并帮助重新发现"
                            "已有知识。问题：个人知识库有什么作用？"
                        ),
                    },
                ],
                max_completion_tokens=128,
            )
        except (AIProviderError, ValueError) as error:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(error),
            ) from error

        return AIProbeResult(
            status="ok",
            embedding_model=embedding.model,
            embedding_dimensions=len(embedding.vectors[0]),
            embedding_total_tokens=embedding.total_tokens,
            rerank_model=rerank.model,
            rerank_results=[
                AIRerankProbeResult(
                    index=result.index,
                    relevance_score=result.relevance_score,
                )
                for result in rerank.results
            ],
            rerank_total_tokens=rerank.total_tokens,
            chat_model=chat.model,
            chat_response=chat.content,
            chat_total_tokens=chat.total_tokens,
        )

    return application


app = create_app()
