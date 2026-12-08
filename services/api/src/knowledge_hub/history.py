from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class HistoryNotFound(Exception):
    pass


class TrashNotFound(Exception):
    pass


@dataclass(frozen=True)
class Revision:
    revision_id: str
    note_path: str
    created_at: datetime
    etag: str
    size: int


@dataclass(frozen=True)
class TrashEntry:
    trash_id: str
    note_path: str
    deleted_at: datetime
    etag: str
    size: int


@dataclass(frozen=True)
class AuditEntry:
    event_id: str
    action: str
    created_at: datetime
    note_path: str | None
    actor_hash: str | None
    metadata: dict[str, Any]


def _path_key(note_path: str) -> str:
    return hashlib.sha256(note_path.encode("utf-8")).hexdigest()


def _atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".mkh-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            json.dump(payload, handle, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
            temporary = handle.name
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=".mkh-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
            temporary = handle.name
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


class RevisionStore:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()
        self._lock = threading.Lock()

    def record(self, note_path: str, content: str, etag: str) -> Revision:
        created_at = datetime.now(UTC)
        revision_id = f"{created_at.strftime('%Y%m%dT%H%M%S%fZ')}-{secrets.token_hex(4)}"
        directory = self.root / _path_key(note_path)
        metadata_path = directory / f"{revision_id}.json"
        content_path = directory / f"{revision_id}.md"
        revision = Revision(
            revision_id=revision_id,
            note_path=note_path,
            created_at=created_at,
            etag=etag,
            size=len(content.encode("utf-8")),
        )
        with self._lock:
            _atomic_text(content_path, content)
            _atomic_json(
                metadata_path,
                {
                    "revision_id": revision.revision_id,
                    "note_path": revision.note_path,
                    "created_at": revision.created_at.isoformat(),
                    "etag": revision.etag,
                    "size": revision.size,
                },
            )
        return revision

    def list(self, note_path: str) -> list[Revision]:
        directory = self.root / _path_key(note_path)
        revisions: list[Revision] = []
        for metadata_path in directory.glob("*.json"):
            try:
                payload = json.loads(metadata_path.read_text(encoding="utf-8"))
                if payload.get("note_path") != note_path:
                    continue
                revisions.append(self._revision(payload))
            except (OSError, ValueError, KeyError):
                continue
        return sorted(revisions, key=lambda item: item.created_at, reverse=True)

    def read(self, note_path: str, revision_id: str) -> tuple[Revision, str]:
        directory = self.root / _path_key(note_path)
        metadata_path = directory / f"{revision_id}.json"
        content_path = directory / f"{revision_id}.md"
        try:
            payload = json.loads(metadata_path.read_text(encoding="utf-8"))
            revision = self._revision(payload)
            if revision.note_path != note_path:
                raise HistoryNotFound(revision_id)
            return revision, content_path.read_text(encoding="utf-8")
        except (OSError, ValueError, KeyError):
            raise HistoryNotFound(revision_id) from None

    @staticmethod
    def _revision(payload: dict[str, Any]) -> Revision:
        return Revision(
            revision_id=str(payload["revision_id"]),
            note_path=str(payload["note_path"]),
            created_at=datetime.fromisoformat(str(payload["created_at"])),
            etag=str(payload["etag"]),
            size=int(payload["size"]),
        )


class TrashStore:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()
        self._lock = threading.Lock()

    def stage(self, note_path: str, content: str, etag: str) -> TrashEntry:
        deleted_at = datetime.now(UTC)
        trash_id = f"{deleted_at.strftime('%Y%m%dT%H%M%S%fZ')}-{secrets.token_hex(4)}"
        directory = self.root / trash_id
        entry = TrashEntry(
            trash_id=trash_id,
            note_path=note_path,
            deleted_at=deleted_at,
            etag=etag,
            size=len(content.encode("utf-8")),
        )
        with self._lock:
            _atomic_text(directory / "content.md", content)
            _atomic_json(
                directory / "metadata.json",
                {
                    "trash_id": entry.trash_id,
                    "note_path": entry.note_path,
                    "deleted_at": entry.deleted_at.isoformat(),
                    "etag": entry.etag,
                    "size": entry.size,
                },
            )
        return entry

    def list(self) -> list[TrashEntry]:
        entries: list[TrashEntry] = []
        for metadata_path in self.root.glob("*/metadata.json"):
            try:
                entries.append(
                    self._entry(json.loads(metadata_path.read_text(encoding="utf-8")))
                )
            except (OSError, ValueError, KeyError):
                continue
        return sorted(entries, key=lambda item: item.deleted_at, reverse=True)

    def read(self, trash_id: str) -> tuple[TrashEntry, str]:
        directory = self.root / trash_id
        try:
            entry = self._entry(
                json.loads((directory / "metadata.json").read_text(encoding="utf-8"))
            )
            return entry, (directory / "content.md").read_text(encoding="utf-8")
        except (OSError, ValueError, KeyError):
            raise TrashNotFound(trash_id) from None

    def purge(self, trash_id: str) -> None:
        directory = self.root / trash_id
        if not directory.is_dir() or directory.is_symlink():
            raise TrashNotFound(trash_id)
        for child in directory.iterdir():
            child.unlink()
        directory.rmdir()

    @staticmethod
    def _entry(payload: dict[str, Any]) -> TrashEntry:
        return TrashEntry(
            trash_id=str(payload["trash_id"]),
            note_path=str(payload["note_path"]),
            deleted_at=datetime.fromisoformat(str(payload["deleted_at"])),
            etag=str(payload["etag"]),
            size=int(payload["size"]),
        )


class AuditStore:
    """Append-only JSONL audit log for user-visible write operations."""

    def __init__(self, path: Path) -> None:
        self.path = path.expanduser().resolve()
        self._lock = threading.Lock()

    def record(
        self,
        action: str,
        *,
        note_path: str | None,
        actor_hash: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> AuditEntry:
        created_at = datetime.now(UTC)
        entry = AuditEntry(
            event_id=f"{created_at.strftime('%Y%m%dT%H%M%S%fZ')}-{secrets.token_hex(4)}",
            action=action,
            created_at=created_at,
            note_path=note_path,
            actor_hash=actor_hash,
            metadata=metadata or {},
        )
        payload = {
            "event_id": entry.event_id,
            "action": entry.action,
            "created_at": entry.created_at.isoformat(),
            "note_path": entry.note_path,
            "actor_hash": entry.actor_hash,
            "metadata": entry.metadata,
        }
        line = json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
        return entry
