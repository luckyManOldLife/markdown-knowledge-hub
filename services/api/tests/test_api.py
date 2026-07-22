from pathlib import Path

from fastapi.testclient import TestClient

from knowledge_hub.main import create_app
from knowledge_hub.store import MarkdownVault


def client_for(tmp_path: Path) -> TestClient:
    return TestClient(create_app(vault=MarkdownVault(tmp_path)))


def test_health_and_note_round_trip(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    assert client.get("/healthz").json() == {"status": "ok"}

    created = client.put(
        "/api/notes/inbox/new.md",
        json={"content": "# New note\n"},
    )
    assert created.status_code == 200
    etag = created.headers["etag"]

    loaded = client.get("/api/notes/inbox/new.md")
    assert loaded.status_code == 200
    assert loaded.json()["title"] == "New note"
    assert loaded.headers["etag"] == etag

    updated = client.put(
        "/api/notes/inbox/new.md",
        headers={"If-Match": etag},
        json={"content": "# Updated note\n"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated note"


def test_api_rejects_blind_and_stale_updates(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    created = client.put("/api/notes/note.md", json={"content": "# One\n"})
    etag = created.headers["etag"]

    blind = client.put("/api/notes/note.md", json={"content": "# Blind\n"})
    assert blind.status_code == 428

    first_update = client.put(
        "/api/notes/note.md",
        headers={"If-Match": etag},
        json={"content": "# Two\n"},
    )
    assert first_update.status_code == 200

    stale = client.put(
        "/api/notes/note.md",
        headers={"If-Match": etag},
        json={"content": "# Three\n"},
    )
    assert stale.status_code == 409
