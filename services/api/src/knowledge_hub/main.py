from fastapi import FastAPI, Header, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware

from .config import Settings
from .models import NoteDocument, NoteSummary, NoteWrite
from .store import (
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
) -> FastAPI:
    active_settings = settings or Settings()
    active_vault = vault or MarkdownVault(
        active_settings.vault_path,
        active_settings.max_note_bytes,
    )

    application = FastAPI(
        title="Markdown Knowledge Hub API",
        version="0.1.0",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "PUT", "OPTIONS"],
        allow_headers=["Content-Type", "If-Match"],
        expose_headers=["ETag"],
    )

    @application.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/api/notes", response_model=list[NoteSummary])
    def list_notes() -> list[NoteSummary]:
        return active_vault.list_notes()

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
        if_match: str | None = Header(default=None),
    ) -> NoteDocument:
        try:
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
        response.headers["ETag"] = document.etag
        return document

    return application


app = create_app()
