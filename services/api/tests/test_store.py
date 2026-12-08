from pathlib import Path

import pytest

from knowledge_hub.store import (
    AssetNotFound,
    InvalidAssetPath,
    InvalidNotePath,
    MarkdownVault,
    NoteConflict,
    PreconditionRequired,
)


def test_lists_markdown_and_reads_frontmatter(tmp_path: Path) -> None:
    note = tmp_path / "notes" / "retrieval.md"
    note.parent.mkdir()
    note.write_text(
        "---\ntitle: Hybrid retrieval\ntags:\n  - rag\n---\n\n# Ignored heading\n",
        encoding="utf-8",
    )
    (tmp_path / "ignored.txt").write_text("not a note", encoding="utf-8")

    vault = MarkdownVault(tmp_path)
    notes = vault.list_notes()

    assert len(notes) == 1
    assert notes[0].path == "notes/retrieval.md"
    assert notes[0].title == "Hybrid retrieval"
    assert notes[0].tags == ["rag"]


def test_ignores_templates_directory(tmp_path: Path) -> None:
    template = tmp_path / "_templates" / "daily.md"
    template.parent.mkdir()
    template.write_text(
        "---\ncreated: {{date:YYYY-MM-DD}}\n---\n\n# Daily template\n",
        encoding="utf-8",
    )
    (tmp_path / "note.md").write_text("# Visible note\n", encoding="utf-8")

    vault = MarkdownVault(tmp_path)

    assert [note.path for note in vault.list_notes()] == ["note.md"]
    with pytest.raises(InvalidNotePath):
        vault.read("_templates/daily.md")


def test_invalid_frontmatter_falls_back_to_markdown_heading(tmp_path: Path) -> None:
    note = tmp_path / "invalid-frontmatter.md"
    note.write_text(
        "---\ncreated: {{date:YYYY-MM-DD}}\n---\n\n# Still readable\n",
        encoding="utf-8",
    )

    document = MarkdownVault(tmp_path).read("invalid-frontmatter.md")

    assert document.title == "Still readable"
    assert document.tags == []


def test_existing_note_requires_matching_etag(tmp_path: Path) -> None:
    note = tmp_path / "note.md"
    note.write_text("# First\n", encoding="utf-8")
    vault = MarkdownVault(tmp_path)
    existing = vault.read("note.md")

    with pytest.raises(PreconditionRequired):
        vault.write("note.md", "# Blind overwrite\n", None)

    updated = vault.write("note.md", "# Updated\n", existing.etag)
    assert updated.content == "# Updated\n"

    with pytest.raises(NoteConflict):
        vault.write("note.md", "# Stale\n", existing.etag)


@pytest.mark.parametrize(
    "path",
    [
        "../secret.md",
        "/absolute.md",
        "note.txt",
        "folder/../../secret.md",
        "",
        ".private/secret.md",
        "_templates/template.md",
    ],
)
def test_rejects_invalid_paths(tmp_path: Path, path: str) -> None:
    vault = MarkdownVault(tmp_path)
    with pytest.raises(InvalidNotePath):
        vault.read(path)


def test_rejects_symlink_escape(tmp_path: Path) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside-note.md"
    outside.write_text("secret", encoding="utf-8")
    link = tmp_path / "linked.md"
    link.symlink_to(outside)
    vault = MarkdownVault(tmp_path)

    with pytest.raises(InvalidNotePath):
        vault.read("linked.md")


def test_finds_backlinks_by_relative_path_heading_and_alias(tmp_path: Path) -> None:
    (tmp_path / "target.md").write_text("# Root target\n", encoding="utf-8")
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder/target.md").write_text("# Folder target\n", encoding="utf-8")
    (tmp_path / "folder/source.md").write_text(
        "Links: [[target]] and [[target.md#Heading|read this]].\n",
        encoding="utf-8",
    )
    (tmp_path / "unrelated.md").write_text("No link.\n", encoding="utf-8")

    vault = MarkdownVault(tmp_path)

    assert [note.path for note in vault.backlinks("folder/target.md")] == [
        "folder/source.md"
    ]
    assert vault.backlinks("target.md") == []


def test_finds_backlink_by_frontmatter_alias(tmp_path: Path) -> None:
    (tmp_path / "sync.md").write_text(
        "---\naliases: [LiveSync 手机]\n---\n# 同步\n",
        encoding="utf-8",
    )
    (tmp_path / "source.md").write_text("参见 [[LiveSync 手机]]。\n", encoding="utf-8")

    backlinks = MarkdownVault(tmp_path).backlinks("sync.md")

    assert [note.path for note in backlinks] == ["source.md"]


def test_reads_safe_assets_without_following_symlinks(tmp_path: Path) -> None:
    (tmp_path / "image.png").write_bytes(b"png")
    (tmp_path / "page.html").write_text("<script>bad()</script>", encoding="utf-8")
    outside = tmp_path.parent / f"{tmp_path.name}-asset.txt"
    outside.write_text("secret", encoding="utf-8")
    (tmp_path / "linked.png").symlink_to(outside)
    vault = MarkdownVault(tmp_path)

    path, media_type = vault.asset("image.png")
    assert path.name == "image.png"
    assert media_type == "image/png"
    with pytest.raises(InvalidAssetPath):
        vault.asset("page.html")
    with pytest.raises(InvalidAssetPath):
        vault.asset("linked.png")
    with pytest.raises(AssetNotFound):
        vault.asset("missing.png")
