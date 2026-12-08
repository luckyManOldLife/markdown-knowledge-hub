from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

import frontmatter
from markdown_it import MarkdownIt
from yaml import YAMLError

CHUNKER_VERSION = "heading-block-v2"
_HEADING_LEVEL = re.compile(r"^h([1-6])$")
_WIKI_LINK = re.compile(
    r"!?\[\[(?P<target>[^\]|#]+)(?:#[^\]|]+)?(?:\|(?P<label>[^\]]+))?\]\]"
)


@dataclass(frozen=True)
class SourceBlock:
    text: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class ChunkDraft:
    ordinal: int
    heading_path: tuple[str, ...]
    content: str
    start_line: int
    end_line: int
    content_hash: str
    embedding_text: str


@dataclass(frozen=True)
class ParsedNote:
    path: str
    title: str
    tags: tuple[str, ...]
    aliases: tuple[str, ...]
    content_hash: str
    chunks: tuple[ChunkDraft, ...]


@dataclass(frozen=True)
class _Section:
    heading_path: tuple[str, ...]
    start: int
    end: int


class MarkdownChunker:
    def __init__(
        self,
        target_chars: int = 1200,
        max_chars: int = 2000,
        overlap_chars: int = 160,
    ) -> None:
        if target_chars <= 0 or max_chars < target_chars:
            raise ValueError("Invalid chunk size configuration")
        if overlap_chars < 0 or overlap_chars >= target_chars:
            raise ValueError("Invalid chunk overlap configuration")
        self.target_chars = target_chars
        self.max_chars = max_chars
        self.overlap_chars = overlap_chars
        self._markdown = MarkdownIt("commonmark", {"html": False})

    def parse(self, path: str, content: str) -> ParsedNote:
        normalized_path = PurePosixPath(path).as_posix()
        normalized_content = content.replace("\r\n", "\n").replace("\r", "\n")
        lines = normalized_content.splitlines()
        metadata = self._metadata(normalized_content)
        body_offset = self._frontmatter_end(lines)
        body_lines = lines[body_offset:]
        tokens = self._markdown.parse("\n".join(body_lines))
        headings = self._headings(tokens)
        sections = self._sections(headings, len(body_lines))

        fallback_title = PurePosixPath(normalized_path).stem
        title = metadata["title"] or (
            headings[0][2] if headings else fallback_title
        )
        chunks: list[ChunkDraft] = []
        for section in sections:
            blocks = self._blocks(
                body_lines,
                section.start,
                section.end,
                body_offset,
            )
            for chunk in self._chunk_blocks(blocks):
                chunks.append(
                    ChunkDraft(
                        ordinal=len(chunks),
                        heading_path=section.heading_path,
                        content=chunk.text,
                        start_line=chunk.start_line,
                        end_line=chunk.end_line,
                        content_hash=_sha256(chunk.text),
                        embedding_text=self._embedding_text(
                            title,
                            section.heading_path,
                            chunk.text,
                        ),
                    )
                )

        return ParsedNote(
            path=normalized_path,
            title=title,
            tags=metadata["tags"],
            aliases=metadata["aliases"],
            content_hash=_sha256(normalized_content),
            chunks=tuple(chunks),
        )

    @staticmethod
    def should_index_path(path: PurePosixPath, excluded: set[str]) -> bool:
        return (
            path.suffix.lower() == ".md"
            and not any(part.startswith(".") or part in excluded for part in path.parts)
        )

    @staticmethod
    def _frontmatter_end(lines: list[str]) -> int:
        if not lines or lines[0].strip() != "---":
            return 0
        for index in range(1, len(lines)):
            if lines[index].strip() in {"---", "..."}:
                return index + 1
        return 0

    @staticmethod
    def _metadata(content: str) -> dict[str, Any]:
        title = ""
        tags: tuple[str, ...] = ()
        aliases: tuple[str, ...] = ()
        try:
            document = frontmatter.loads(content)
            raw_title = document.metadata.get("title")
            if raw_title is not None:
                title = str(raw_title).strip()
            tags = _string_tuple(document.metadata.get("tags"))
            aliases = _string_tuple(document.metadata.get("aliases"))
        except (TypeError, ValueError, YAMLError):
            pass
        return {"title": title, "tags": tags, "aliases": aliases}

    @staticmethod
    def _headings(tokens: list[Any]) -> list[tuple[int, int, str, int]]:
        headings: list[tuple[int, int, str, int]] = []
        for index, token in enumerate(tokens):
            if token.type != "heading_open" or token.map is None:
                continue
            match = _HEADING_LEVEL.match(token.tag)
            if match is None:
                continue
            text = ""
            if index + 1 < len(tokens) and tokens[index + 1].type == "inline":
                text = tokens[index + 1].content.strip()
            headings.append((token.map[0], token.map[1], text, int(match.group(1))))
        return headings

    @staticmethod
    def _sections(
        headings: list[tuple[int, int, str, int]],
        line_count: int,
    ) -> list[_Section]:
        sections: list[_Section] = []
        if not headings:
            return [_Section(heading_path=(), start=0, end=line_count)]

        if headings[0][0] > 0:
            sections.append(_Section(heading_path=(), start=0, end=headings[0][0]))

        heading_stack: list[str] = []
        for index, (start, content_start, text, level) in enumerate(headings):
            heading_stack = heading_stack[: level - 1]
            while len(heading_stack) < level - 1:
                heading_stack.append("")
            heading_stack.append(text)
            end = headings[index + 1][0] if index + 1 < len(headings) else line_count
            sections.append(
                _Section(
                    heading_path=tuple(part for part in heading_stack if part),
                    start=content_start,
                    end=end,
                )
            )
        return sections

    def _blocks(
        self,
        lines: list[str],
        start: int,
        end: int,
        line_offset: int,
    ) -> list[SourceBlock]:
        blocks: list[SourceBlock] = []
        index = start
        while index < end:
            if not lines[index].strip():
                index += 1
                continue

            block_start = index
            fence = _fence_marker(lines[index])
            if fence is not None:
                index += 1
                while index < end:
                    if _closes_fence(lines[index], fence):
                        index += 1
                        break
                    index += 1
            else:
                index += 1
                while index < end and lines[index].strip():
                    index += 1

            text = "\n".join(lines[block_start:index]).strip()
            if not text:
                continue
            source = SourceBlock(
                text=text,
                start_line=line_offset + block_start + 1,
                end_line=line_offset + index,
            )
            blocks.extend(self._split_oversized_block(source))
        return blocks

    def _split_oversized_block(self, block: SourceBlock) -> list[SourceBlock]:
        if len(block.text) <= self.max_chars:
            return [block]

        lines = block.text.splitlines()
        if len(lines) > 1:
            pieces: list[SourceBlock] = []
            current: list[str] = []
            current_start = block.start_line
            for line_offset, line in enumerate(lines):
                line_number = block.start_line + line_offset
                candidate = "\n".join((*current, line))
                if current and len(candidate) > self.max_chars:
                    pieces.append(
                        SourceBlock(
                            text="\n".join(current),
                            start_line=current_start,
                            end_line=line_number - 1,
                        )
                    )
                    current = []
                    current_start = line_number
                if len(line) > self.max_chars:
                    if current:
                        pieces.append(
                            SourceBlock(
                                text="\n".join(current),
                                start_line=current_start,
                                end_line=line_number - 1,
                            )
                        )
                        current = []
                    pieces.extend(
                        self._split_single_line(line, line_number)
                    )
                    current_start = line_number + 1
                else:
                    current.append(line)
            if current:
                pieces.append(
                    SourceBlock(
                        text="\n".join(current),
                        start_line=current_start,
                        end_line=block.end_line,
                    )
                )
            return pieces

        return self._split_single_line(block.text, block.start_line)

    def _split_single_line(self, text: str, line_number: int) -> list[SourceBlock]:
        """Split an unavoidable long source line with bounded character overlap."""

        pieces: list[SourceBlock] = []
        step = max(1, self.max_chars - self.overlap_chars)
        start = 0
        while start < len(text):
            end = min(len(text), start + self.max_chars)
            piece = text[start:end].strip()
            if piece:
                pieces.append(
                    SourceBlock(
                        text=piece,
                        start_line=line_number,
                        end_line=line_number,
                    )
                )
            if end >= len(text):
                break
            start += step
        return pieces

    def _chunk_blocks(self, blocks: list[SourceBlock]) -> list[SourceBlock]:
        chunks: list[SourceBlock] = []
        current: list[SourceBlock] = []
        current_is_overlap = False

        for block_index, block in enumerate(blocks):
            candidate = _join_blocks((*current, block))
            if current and len(candidate) > self.max_chars:
                if current_is_overlap:
                    current = []
                else:
                    chunks.append(_merge_blocks(current))
                    current = (
                        []
                        if current[-1].end_line >= block.start_line
                        else self._overlap_seed(current)
                    )
                candidate = _join_blocks((*current, block))
                if len(candidate) > self.max_chars:
                    current = []

            current.append(block)
            current_is_overlap = False
            if len(_join_blocks(tuple(current))) >= self.target_chars:
                chunks.append(_merge_blocks(current))
                if block_index + 1 < len(blocks):
                    next_block = blocks[block_index + 1]
                    current = (
                        []
                        if current[-1].end_line >= next_block.start_line
                        else self._overlap_seed(current)
                    )
                    current_is_overlap = bool(current)
                else:
                    current = []

        if current and not current_is_overlap:
            chunks.append(_merge_blocks(current))
        return chunks

    def _overlap_seed(self, blocks: list[SourceBlock]) -> list[SourceBlock]:
        if not blocks or self.overlap_chars == 0:
            return []
        last = blocks[-1]
        if len(last.text) <= self.overlap_chars:
            return [last]
        tail_offset = len(last.text) - self.overlap_chars
        tail = last.text[tail_offset:].strip()
        if not tail:
            return []
        return [
            SourceBlock(
                text=tail,
                start_line=last.start_line + last.text[:tail_offset].count("\n"),
                end_line=last.end_line,
            )
        ]

    @staticmethod
    def _embedding_text(
        title: str,
        heading_path: tuple[str, ...],
        content: str,
    ) -> str:
        parts = [title]
        for heading in heading_path:
            if heading and heading != parts[-1]:
                parts.append(heading)
        parts.append(_searchable_markdown(content))
        return "\n\n".join(part for part in parts if part).strip()


def _string_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        stripped = value.strip()
        return (stripped,) if stripped else ()
    if isinstance(value, list):
        return tuple(str(item).strip() for item in value if str(item).strip())
    return (str(value).strip(),) if str(value).strip() else ()


def _fence_marker(line: str) -> tuple[str, int] | None:
    stripped = line.lstrip()
    if len(line) - len(stripped) > 3:
        return None
    if stripped.startswith("```"):
        return ("`", len(stripped) - len(stripped.lstrip("`")))
    if stripped.startswith("~~~"):
        return ("~", len(stripped) - len(stripped.lstrip("~")))
    return None


def _closes_fence(line: str, fence: tuple[str, int]) -> bool:
    character, length = fence
    stripped = line.lstrip()
    return stripped.startswith(character * length)


def _join_blocks(blocks: tuple[SourceBlock, ...]) -> str:
    return "\n\n".join(block.text for block in blocks)


def _merge_blocks(blocks: list[SourceBlock]) -> SourceBlock:
    return SourceBlock(
        text=_join_blocks(tuple(blocks)),
        start_line=blocks[0].start_line,
        end_line=blocks[-1].end_line,
    )


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _searchable_markdown(value: str) -> str:
    """Expose Wiki targets to retrieval without dereferencing embeds."""

    def replace_link(match: re.Match[str]) -> str:
        return (match.group("label") or match.group("target")).strip()

    return _WIKI_LINK.sub(replace_link, value)
