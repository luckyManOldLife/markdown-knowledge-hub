from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import frontmatter
from yaml import YAMLError

from .models import NoteDocument, NoteSummary


class VaultError(Exception):
    """Base class for vault access failures."""


class InvalidNotePath(VaultError):
    pass


class NoteNotFound(VaultError):
    pass


class NoteTooLarge(VaultError):
    pass


class AssetNotFound(VaultError):
    pass


class InvalidAssetPath(VaultError):
    pass


class AssetTooLarge(VaultError):
    pass


class NoteConflict(VaultError):
    def __init__(self, current_etag: str) -> None:
        self.current_etag = current_etag
        super().__init__("The note changed after it was loaded.")


class PreconditionRequired(VaultError):
    pass


@dataclass(frozen=True)
class ParsedMetadata:
    title: str
    tags: list[str]
    aliases: list[str]


class MarkdownVault:
    excluded_directories = {"_templates"}
    max_asset_bytes = 10 * 1024 * 1024
    _asset_types = {
        "image/png",
        "image/jpeg",
        "image/gif",
        "image/webp",
        "image/avif",
        "application/pdf",
        "text/plain",
    }

    def __init__(self, root: Path, max_note_bytes: int = 2 * 1024 * 1024) -> None:
        self.root = root.expanduser().resolve()
        self.max_note_bytes = max_note_bytes
        self.root.mkdir(parents=True, exist_ok=True)

    def list_notes(self) -> list[NoteSummary]:
        notes: list[NoteSummary] = []
        for candidate in self.root.rglob("*.md"):
            if not candidate.is_file() or candidate.is_symlink():
                continue
            relative = candidate.relative_to(self.root)
            if self._is_excluded(relative):
                continue
            try:
                document = self._read_path(candidate, relative.as_posix())
            except (NoteTooLarge, UnicodeDecodeError):
                continue
            notes.append(
                NoteSummary(
                    path=document.path,
                    title=document.title,
                    tags=document.tags,
                    updated_at=document.updated_at,
                    etag=document.etag,
                )
            )
        return sorted(notes, key=lambda note: note.updated_at, reverse=True)

    def backlinks(self, note_path: str) -> list[NoteSummary]:
        """Return notes containing a Wiki link pointing at ``note_path``."""
        target = self._normalise_relative(note_path)
        self._resolve_note_path(target)
        notes = self.list_notes()
        canonical = {
            _without_md(summary.path): summary.path for summary in notes
        }
        basename: dict[str, list[str]] = {}
        aliases: dict[str, list[str]] = {}
        for summary in notes:
            basename.setdefault(PurePosixPath(summary.path).stem.casefold(), []).append(summary.path)
            try:
                metadata = self._metadata(self.read(summary.path).content, PurePosixPath(summary.path).stem)
            except (NoteNotFound, NoteTooLarge, UnicodeDecodeError):
                continue
            for alias in metadata.aliases:
                aliases.setdefault(_without_md(alias).casefold(), []).append(summary.path)

        backlinks: list[NoteSummary] = []
        for summary in notes:
            if summary.path == target:
                continue
            try:
                content = self.read(summary.path).content
            except (NoteNotFound, NoteTooLarge, UnicodeDecodeError):
                continue
            source_parent = PurePosixPath(summary.path).parent
            for match in _WIKI_LINK_RE.finditer(content):
                link_target = _without_md(match.group("target").strip())
                relative_target = _without_md(
                    (source_parent / link_target).as_posix()
                )
                resolved = canonical.get(relative_target) or canonical.get(link_target)
                if resolved is None:
                    candidates = basename.get(PurePosixPath(link_target).name.casefold(), [])
                    if len(candidates) == 1:
                        resolved = candidates[0]
                if resolved is None:
                    candidates = aliases.get(link_target.casefold(), [])
                    if len(candidates) == 1:
                        resolved = candidates[0]
                if resolved == target:
                    backlinks.append(summary)
                    break
        return sorted(backlinks, key=lambda note: note.updated_at, reverse=True)

    def read(self, note_path: str) -> NoteDocument:
        path = self._resolve_note_path(note_path)
        if not path.is_file():
            raise NoteNotFound(note_path)
        return self._read_path(path, self._normalise_relative(note_path))

    def asset(self, asset_path: str) -> tuple[Path, str]:
        """Resolve a read-only, browser-safe attachment inside the vault."""
        relative = PurePosixPath(asset_path)
        if (
            not asset_path
            or relative.is_absolute()
            or any(
                part in {"", ".", ".."}
                or part.startswith(".")
                or part in self.excluded_directories
                for part in relative.parts
            )
        ):
            raise InvalidAssetPath(asset_path)

        unresolved = self.root / Path(*relative.parts)
        if unresolved.is_symlink():
            raise InvalidAssetPath(asset_path)
        candidate = unresolved.resolve()
        if not candidate.is_relative_to(self.root) or not candidate.is_file():
            raise AssetNotFound(asset_path)
        if candidate.stat().st_size > self.max_asset_bytes:
            raise AssetTooLarge(asset_path)

        media_type, _ = mimetypes.guess_type(candidate.name)
        if media_type not in self._asset_types:
            raise InvalidAssetPath(asset_path)
        return candidate, media_type

    def write(
        self,
        note_path: str,
        content: str,
        expected_etag: str | None,
    ) -> NoteDocument:
        encoded = content.encode("utf-8")
        if len(encoded) > self.max_note_bytes:
            raise NoteTooLarge(note_path)

        path = self._resolve_note_path(note_path)
        exists = path.is_file()
        if exists:
            current = self._read_path(path, self._normalise_relative(note_path))
            if expected_etag is None:
                raise PreconditionRequired(note_path)
            if not self._etag_matches(expected_etag, current.etag):
                raise NoteConflict(current.etag)

        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_name: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                newline="\n",
                dir=path.parent,
                prefix=".mkh-",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary.write(content)
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary_name = temporary.name
            os.replace(temporary_name, path)
        finally:
            if temporary_name and os.path.exists(temporary_name):
                os.unlink(temporary_name)

        return self._read_path(path, self._normalise_relative(note_path))

    def remove(self, note_path: str, expected_etag: str | None) -> NoteDocument:
        path = self._resolve_note_path(note_path)
        if not path.is_file():
            raise NoteNotFound(note_path)
        current = self._read_path(path, self._normalise_relative(note_path))
        if expected_etag is None:
            raise PreconditionRequired(note_path)
        if not self._etag_matches(expected_etag, current.etag):
            raise NoteConflict(current.etag)
        return current

    def remove_file(self, note_path: str) -> None:
        path = self._resolve_note_path(note_path)
        if not path.is_file():
            raise NoteNotFound(note_path)
        path.unlink()

    def _resolve_note_path(self, note_path: str) -> Path:
        relative = PurePosixPath(note_path)
        if (
            not note_path
            or relative.is_absolute()
            or relative.suffix.lower() != ".md"
            or any(
                part in {"", ".", ".."}
                or part.startswith(".")
                or part in self.excluded_directories
                for part in relative.parts
            )
        ):
            raise InvalidNotePath(note_path)

        candidate = (self.root / Path(*relative.parts)).resolve()
        if not candidate.is_relative_to(self.root):
            raise InvalidNotePath(note_path)
        return candidate

    @staticmethod
    def _normalise_relative(note_path: str) -> str:
        return PurePosixPath(note_path).as_posix()

    def _is_excluded(self, path: PurePosixPath) -> bool:
        return any(
            part.startswith(".") or part in self.excluded_directories
            for part in path.parts
        )

    def _read_path(self, path: Path, relative_path: str) -> NoteDocument:
        size = path.stat().st_size
        if size > self.max_note_bytes:
            raise NoteTooLarge(relative_path)
        content = path.read_text(encoding="utf-8")
        metadata = self._metadata(content, path.stem)
        modified = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
        return NoteDocument(
            path=relative_path,
            title=metadata.title,
            tags=metadata.tags,
            updated_at=modified,
            etag=self._etag(content),
            content=content,
        )

    @staticmethod
    def _metadata(content: str, fallback_title: str) -> ParsedMetadata:
        title: str | None = None
        tags: list[str] = []
        aliases: list[str] = []
        try:
            document = frontmatter.loads(content)
            raw_title = document.metadata.get("title")
            if raw_title is not None:
                title = str(raw_title).strip()
            raw_tags = document.metadata.get("tags", [])
            if isinstance(raw_tags, str):
                tags = [raw_tags]
            elif isinstance(raw_tags, list):
                tags = [str(tag) for tag in raw_tags]
            aliases = _string_list(document.metadata.get("aliases", []))
        except (TypeError, ValueError, YAMLError):
            pass

        if not title:
            for line in content.splitlines():
                if line.startswith("# "):
                    title = line[2:].strip()
                    break

        return ParsedMetadata(title=title or fallback_title, tags=tags, aliases=aliases)

    @staticmethod
    def _etag(content: str) -> str:
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        return '"' + digest + '"'

    @staticmethod
    def _etag_matches(expected: str, current: str) -> bool:
        candidates = {candidate.strip() for candidate in expected.split(",")}
        return "*" in candidates or current in candidates


_WIKI_LINK_RE = re.compile(
    r"\[\[(?P<target>[^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]"
)


def _without_md(value: str) -> str:
    return re.sub(r"\.md$", "", value, flags=re.IGNORECASE)


def _string_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    return [str(value).strip()] if str(value).strip() else []
