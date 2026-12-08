from pathlib import Path

import json

from knowledge_hub.history import AuditStore, RevisionStore, TrashStore


def test_revision_store_round_trip_and_order(tmp_path: Path) -> None:
    store = RevisionStore(tmp_path / "history")
    first = store.record("note.md", "# First\n", '"first"')
    second = store.record("note.md", "# Second\n", '"second"')

    assert [item.revision_id for item in store.list("note.md")] == [
        second.revision_id,
        first.revision_id,
    ]
    revision, content = store.read("note.md", first.revision_id)
    assert revision.etag == '"first"'
    assert content == "# First\n"


def test_trash_store_round_trip_and_purge(tmp_path: Path) -> None:
    store = TrashStore(tmp_path / "trash")
    entry = store.stage("deleted.md", "# Deleted\n", '"etag"')

    listed = store.list()
    assert listed[0].trash_id == entry.trash_id
    restored, content = store.read(entry.trash_id)
    assert restored.note_path == "deleted.md"
    assert content == "# Deleted\n"

    store.purge(entry.trash_id)
    assert store.list() == []


def test_audit_store_appends_jsonl_without_raw_actor(tmp_path: Path) -> None:
    store = AuditStore(tmp_path / "audit" / "events.jsonl")

    entry = store.record(
        "note_write",
        note_path="note.md",
        actor_hash="abc123",
        metadata={"revision_id": "rev-1"},
    )

    payload = json.loads((tmp_path / "audit" / "events.jsonl").read_text(encoding="utf-8"))
    assert payload["event_id"] == entry.event_id
    assert payload["action"] == "note_write"
    assert payload["note_path"] == "note.md"
    assert payload["actor_hash"] == "abc123"
    assert payload["metadata"] == {"revision_id": "rev-1"}
