from pathlib import PurePosixPath

from knowledge_hub.parser import CHUNKER_VERSION, MarkdownChunker


def test_frontmatter_headings_and_source_lines() -> None:
    content = """---
title: 手机同步
tags: [obsidian, sync]
aliases:
  - LiveSync 手机
---

# 配置

使用 Setup URI 导入设置。

## 排错

确认远端数据库与密码一致。
"""
    parsed = MarkdownChunker(target_chars=200, max_chars=400, overlap_chars=20).parse(
        "同步/手机.md",
        content,
    )

    assert parsed.title == "手机同步"
    assert parsed.tags == ("obsidian", "sync")
    assert parsed.aliases == ("LiveSync 手机",)
    assert [chunk.heading_path for chunk in parsed.chunks] == [
        ("配置",),
        ("配置", "排错"),
    ]
    assert parsed.chunks[0].start_line == 10
    assert parsed.chunks[0].end_line == 10
    assert parsed.chunks[1].start_line == 14
    assert "手机同步" in parsed.chunks[0].embedding_text
    assert "配置" in parsed.chunks[0].embedding_text
    assert len(parsed.content_hash) == 64
    assert CHUNKER_VERSION == "heading-block-v2"


def test_setext_heading_code_fence_and_crlf_are_deterministic() -> None:
    content = (
        "安装\r\n===\r\n\r\n"
        "执行：\r\n\r\n"
        "```bash\r\ndocker compose up\r\n\r\n"
        "docker compose ps\r\n```\r\n"
    )
    chunker = MarkdownChunker(target_chars=80, max_chars=160, overlap_chars=10)

    first = chunker.parse("ops.md", content)
    second = chunker.parse("ops.md", content)

    assert first == second
    assert first.chunks[0].heading_path == ("安装",)
    assert "docker compose up\n\ndocker compose ps" in first.chunks[0].content
    assert first.chunks[0].start_line == 4
    assert first.chunks[0].end_line == 10


def test_oversized_unicode_block_respects_maximum() -> None:
    content = "# 长文\n\n" + ("知识库检索" * 150)
    chunks = MarkdownChunker(
        target_chars=200,
        max_chars=240,
        overlap_chars=20,
    ).parse("long.md", content).chunks

    assert len(chunks) > 1
    assert all(len(chunk.content) <= 240 for chunk in chunks)
    assert all(chunk.start_line == 3 for chunk in chunks)
    assert all(chunk.end_line == 3 for chunk in chunks)


def test_preamble_and_missing_title_fall_back_to_filename() -> None:
    parsed = MarkdownChunker(target_chars=200, max_chars=400).parse(
        "inbox/想法.md",
        "没有标题的正文。\n",
    )

    assert parsed.title == "想法"
    assert parsed.chunks[0].heading_path == ()
    assert parsed.chunks[0].start_line == 1


def test_path_exclusions_match_vault_rules() -> None:
    excluded = {"_templates", "private"}

    assert MarkdownChunker.should_index_path(PurePosixPath("notes/中文.md"), excluded)
    assert not MarkdownChunker.should_index_path(
        PurePosixPath("_templates/daily.md"),
        excluded,
    )
    assert not MarkdownChunker.should_index_path(
        PurePosixPath(".obsidian/config.md"),
        excluded,
    )
    assert not MarkdownChunker.should_index_path(PurePosixPath("image.png"), excluded)


def test_wiki_links_and_embeds_are_searchable_without_dereferencing() -> None:
    parsed = MarkdownChunker(target_chars=200, max_chars=400).parse(
        "notes/links.md",
        "See [[运维/数据库备份]] and ![[图片/架构图.png]]\n",
    )

    assert parsed.chunks[0].content == "See [[运维/数据库备份]] and ![[图片/架构图.png]]"
    assert "运维/数据库备份" in parsed.chunks[0].embedding_text
    assert "图片/架构图.png" in parsed.chunks[0].embedding_text
    assert "[[" not in parsed.chunks[0].embedding_text


def test_lists_quotes_callouts_and_multiline_fences_keep_source_lines() -> None:
    content = """# Operations

- first item
- second item

> [!warning]
> Verify the backup.

```text
line one
line two
line three
```
"""
    parsed = MarkdownChunker(target_chars=40, max_chars=55, overlap_chars=5).parse(
        "ops.md",
        content,
    )

    assert any("- first item" in chunk.content for chunk in parsed.chunks)
    assert any("> [!warning]" in chunk.content for chunk in parsed.chunks)
    fence_chunks = [chunk for chunk in parsed.chunks if "line one" in chunk.content]
    assert fence_chunks
    assert fence_chunks[0].start_line == 7
    assert fence_chunks[0].end_line <= len(content.splitlines())


def test_bad_frontmatter_empty_note_and_emoji_are_deterministic() -> None:
    chunker = MarkdownChunker(target_chars=200, max_chars=400)
    bad = chunker.parse("emoji.md", "---\ntags: [broken\n---\n# 标题 🚀\n\n正文\n")
    empty = chunker.parse("empty.md", "")

    assert bad.title == "标题 🚀"
    assert bad == chunker.parse(
        "emoji.md",
        "---\ntags: [broken\n---\n# 标题 🚀\n\n正文\n",
    )
    assert empty.title == "empty"
    assert empty.chunks == ()


def test_oversized_multiline_block_splits_on_source_lines() -> None:
    content = "# Log\n\n" + "\n".join(f"line-{index}-" + "x" * 35 for index in range(8))
    chunks = MarkdownChunker(target_chars=70, max_chars=90, overlap_chars=10).parse(
        "log.md",
        content,
    ).chunks

    assert len(chunks) >= 4
    assert all(len(chunk.content) <= 90 for chunk in chunks)
    assert all(3 <= chunk.start_line <= chunk.end_line <= 10 for chunk in chunks)
    assert "\n".join(chunk.content for chunk in chunks).count("line-") == 8


def test_every_chunk_excerpt_is_covered_by_its_source_range() -> None:
    content = """---
title: Source map
---
# Section

Paragraph one.

- list one
- list two

```text
fenced line
```

""" + ("long-line-" * 80)
    chunks = MarkdownChunker(target_chars=90, max_chars=120, overlap_chars=16).parse(
        "source-map.md",
        content,
    ).chunks
    lines = content.splitlines()

    assert chunks
    for chunk in chunks:
        source_range = "\n".join(lines[chunk.start_line - 1 : chunk.end_line])
        assert 1 <= chunk.start_line <= chunk.end_line <= len(lines)
        assert chunk.content in source_range
