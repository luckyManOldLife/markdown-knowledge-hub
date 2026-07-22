from datetime import datetime

from pydantic import BaseModel, Field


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
