from pathlib import Path

import pytest

from knowledge_hub.store import (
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
