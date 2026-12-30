"""The wizard's ``/api/vaults`` create/list surface and the memory
explorer's list/read/search/history/graph endpoints (SPEC-110).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from palaia_hub.app import create_app
from palaia_hub.config import HubConfig
from palaia_hub.vault import VaultRegistry


def _client(tmp_path: Path) -> TestClient:
    registry = VaultRegistry(tmp_path / "home")
    app = create_app(HubConfig(), vault_registry=registry)
    return TestClient(app)


def _note_by_title(notes: list[dict], title: str) -> dict:
    for note in notes:
        if note["title"] == title:
            return note
    raise AssertionError(f"no note titled {title!r} in {notes!r}")


def test_router_absent_without_vault_registry() -> None:
    app = create_app(HubConfig())
    client = TestClient(app)

    response = client.get("/api/vaults")

    assert response.status_code == 404


def test_create_vault_then_list_shows_it(tmp_path: Path) -> None:
    client = _client(tmp_path)

    created = client.post("/api/vaults", json={"key": "work", "purpose": "Team knowledge."})
    assert created.status_code == 200
    body = created.json()
    assert body["key"] == "work"
    assert body["purpose"] == "Team knowledge."
    assert body["writable"] is True
    # 0: the vault's own meta/vault.md manifest is a catalog entry (format
    # spec §1.2) but not a note a person sees, so the count leaves it out
    # and agrees with the empty note list.
    assert body["note_count"] == 0
    assert client.get("/api/vaults/work/notes").json() == []

    listed = client.get("/api/vaults")
    assert listed.status_code == 200
    assert [v["key"] for v in listed.json()] == ["work"]


def test_create_vault_default_folder_with_relative_palaia_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Issue #1178: `PALAIA_HOME=./data` and an empty folder field built the
    # default folder from the relative home and refused it (HTTP 400).
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PALAIA_HOME", "./data")
    client = TestClient(create_app(HubConfig(), vault_registry=VaultRegistry()))

    created = client.post("/api/vaults", json={"key": "work", "purpose": "Team knowledge."})

    assert created.status_code == 200, created.text
    assert (tmp_path / "data" / "vaults" / "work").is_dir()


def test_create_vault_honors_explicit_path(tmp_path: Path) -> None:
    client = _client(tmp_path)
    custom = tmp_path / "elsewhere"

    response = client.post("/api/vaults", json={"key": "work", "path": str(custom)})

    assert response.status_code == 200
    assert response.json()["path"] == str(custom)
    assert (custom / "meta" / "vault.md").exists()


def test_list_says_which_vaults_a_backup_leaves_out(tmp_path: Path) -> None:
    """A vault created with its own folder outside the hub home is not in a
    backup; the Backups page reads this to say so instead of promising every
    memory."""
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work"})
    created = client.post("/api/vaults", json={"key": "notes", "path": str(tmp_path / "elsewhere")})
    assert created.json()["in_backup"] is False

    listed = {v["key"]: v["in_backup"] for v in client.get("/api/vaults").json()}

    assert listed == {"work": True, "notes": False}


def test_create_duplicate_name_is_400(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work"})

    response = client.post("/api/vaults", json={"key": "work"})

    assert response.status_code == 400


def test_create_with_template_seeds_two_notes(tmp_path: Path) -> None:
    client = _client(tmp_path)

    created = client.post("/api/vaults", json={"key": "work", "template": True})
    assert created.json()["note_count"] == 2  # the 2 template notes, not the manifest

    notes = client.get("/api/vaults/work/notes").json()
    titles = {note["title"] for note in notes}
    assert titles == {"Welcome to this memory", "Example project"}


def test_list_notes_unknown_vault_is_404(tmp_path: Path) -> None:
    client = _client(tmp_path)

    response = client.get("/api/vaults/nope/notes")

    assert response.status_code == 404


def test_read_note_roundtrip(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work", "template": True})
    notes = client.get("/api/vaults/work/notes").json()
    welcome = _note_by_title(notes, "Welcome to this memory")

    response = client.get(f"/api/vaults/work/notes/{welcome['permalink']}")

    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Welcome to this memory"
    assert "starter note" in body["body"]


def test_read_note_unknown_permalink_is_404(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work"})

    response = client.get("/api/vaults/work/notes/does-not-exist")

    assert response.status_code == 404


def test_search_finds_matching_note(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work", "template": True})

    response = client.get("/api/vaults/work/search", params={"q": "starter note"})

    assert response.status_code == 200
    hits = response.json()
    assert any(hit["title"] == "Welcome to this memory" for hit in hits)


def test_search_empty_query_returns_no_hits(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work", "template": True})

    response = client.get("/api/vaults/work/search", params={"q": ""})

    assert response.status_code == 200
    assert response.json() == []


def test_note_history_reports_the_creating_commit(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work", "template": True})
    notes = client.get("/api/vaults/work/notes").json()
    welcome = _note_by_title(notes, "Welcome to this memory")

    response = client.get(f"/api/vaults/work/notes/{welcome['permalink']}/history")

    assert response.status_code == 200
    commits = response.json()
    assert len(commits) >= 1
    assert all({"sha", "subject", "author_name", "committed_at"} <= c.keys() for c in commits)


def test_note_history_unknown_permalink_is_404(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work"})

    response = client.get("/api/vaults/work/notes/does-not-exist/history")

    assert response.status_code == 404


def test_note_graph_links_the_template_notes_both_ways(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work", "template": True})
    notes = client.get("/api/vaults/work/notes").json()
    welcome = _note_by_title(notes, "Welcome to this memory")
    example = _note_by_title(notes, "Example project")

    example_graph = client.get(f"/api/vaults/work/notes/{example['permalink']}/graph").json()
    assert any(node["title"] == "Welcome to this memory" for node in example_graph["outbound"])
    assert example_graph["inbound"] == []

    welcome_graph = client.get(f"/api/vaults/work/notes/{welcome['permalink']}/graph").json()
    assert any(node["title"] == "Example project" for node in welcome_graph["inbound"])
    assert welcome_graph["outbound"] == []


def test_note_graph_names_each_written_link_target_that_leads_to_a_note(tmp_path: Path) -> None:
    """Issue 683: the reader turns ``[[target]]`` into a link, so the hub says
    which targets, as written, lead where: by title, with a display text, by
    permalink. A link to nothing, to the note itself or inside code is none."""
    import asyncio

    registry = VaultRegistry(tmp_path / "home")
    client = TestClient(create_app(HubConfig(), vault_registry=registry))
    client.post("/api/vaults", json={"key": "work"})

    async def save() -> None:
        engine = await registry.get("work")
        await engine.write_note("infra/staging.md", body="Runs the RC.", title="Staging server")
        await engine.write_note(
            "release.md",
            title="Release process",
            body=(
                "See [[Staging server]] and [[Staging server|the test box]], "
                "also [[infra/staging-server]].\n"
                "Not yet written: [[Rollback plan]]. Itself: [[Release process]].\n"
                "`[[Staging server#Deploys]]` is how a link is typed."
            ),
        )

    asyncio.run(save())

    graph = client.get("/api/vaults/work/notes/release-process/graph").json()

    staging = {"permalink": "infra/staging-server", "title": "Staging server"}
    assert graph["resolved"] == [
        {"target": "Staging server", **staging},
        {"target": "infra/staging-server", **staging},
    ]
    assert graph["outbound"] == [staging]


def test_note_graph_unknown_permalink_is_404(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work"})

    response = client.get("/api/vaults/work/notes/does-not-exist/graph")

    assert response.status_code == 404


def test_inbox_status_falls_back_to_registry_backed_vault(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work"})

    response = client.get("/api/vaults/work/inbox_status")

    assert response.status_code == 200
    assert response.json()["count"] == 0


def test_recent_activity_lists_changed_notes_across_vaults_newest_first(
    tmp_path: Path,
) -> None:
    """Home's activity feed is live-only; on a fresh load it was empty however
    much had just happened. This route fills it on load."""
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work", "template": True})
    client.post("/api/vaults", json={"key": "family", "template": True})

    changes = client.get("/api/vaults/recent-activity").json()

    assert {change["vault"] for change in changes} == {"work", "family"}
    assert {change["title"] for change in changes} == {
        "Welcome to this memory",
        "Example project",
    }
    stamps = [change["modified"] for change in changes]
    assert stamps == sorted(stamps, reverse=True)
    assert all(change["permalink"] for change in changes)


def test_recent_activity_says_who_made_each_notes_last_change(tmp_path: Path) -> None:
    """The feed names the AI app that saved a note; palaia's own writes
    (here: the template notes) name nobody."""
    import asyncio

    from palaia_hub.vault import Attribution

    registry = VaultRegistry(tmp_path / "home")
    client = TestClient(create_app(HubConfig(), vault_registry=registry))
    client.post("/api/vaults", json={"key": "work", "template": True})

    async def save_as_an_app() -> None:
        engine = await registry.get("work")
        await engine.write_note(
            "billing-service.md",
            body="Owns invoices.",
            title="Billing service",
            attribution=Attribution(client="Claude Code CLI"),
        )

    asyncio.run(save_as_an_app())

    actors = {
        change["title"]: change["actor"]
        for change in client.get("/api/vaults/recent-activity").json()
    }
    assert actors["Billing service"] == "Claude Code CLI"
    assert actors["Welcome to this memory"] == ""


def test_recent_activity_honours_the_limit(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work", "template": True})

    assert len(client.get("/api/vaults/recent-activity?limit=1").json()) == 1
    assert client.get("/api/vaults/recent-activity?limit=0").status_code == 422


def test_recent_activity_on_a_hub_without_vaults_is_empty(tmp_path: Path) -> None:
    assert _client(tmp_path).get("/api/vaults/recent-activity").json() == []


def test_notes_are_deleted_and_moved_in_one_commit(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work", "template": True})
    permalinks = [note["permalink"] for note in client.get("/api/vaults/work/notes").json()]

    moved = client.post(
        "/api/vaults/work/notes/move", json={"permalinks": permalinks, "folder": "old/2025"}
    )
    assert moved.json() == {"moved": 2, "not_moved": []}
    after = client.get("/api/vaults/work/notes").json()
    assert {note["folder"] for note in after} == {"old/2025"}
    assert [note["permalink"] for note in after] == permalinks
    commits = {
        client.get(f"/api/vaults/work/notes/{permalink}/history").json()[0]["sha"]
        for permalink in permalinks
    }
    assert len(commits) == 1

    deleted = client.post(
        "/api/vaults/work/notes/delete", json={"permalinks": [*permalinks, "gone"]}
    )
    assert deleted.json() == {"deleted": 2, "not_deleted": []}
    assert client.get("/api/vaults/work/notes").json() == []


def test_a_note_is_not_moved_over_another_or_out_of_the_memory(tmp_path: Path) -> None:
    client = _client(tmp_path)
    client.post("/api/vaults", json={"key": "work"})
    root = Path(client.get("/api/vaults").json()[0]["path"])
    for folder in ("a", "b"):
        (root / folder).mkdir()
        (root / folder / "same.md").write_text(
            f"---\ntitle: Same {folder}\npermalink: {folder}/same\n---\n\nx\n", encoding="utf-8"
        )
    fresh = _client(tmp_path)

    refused = fresh.post(
        "/api/vaults/work/notes/move", json={"permalinks": ["a/same"], "folder": "b"}
    )
    assert refused.json() == {"moved": 0, "not_moved": ["a/same"]}
    outside = fresh.post(
        "/api/vaults/work/notes/move", json={"permalinks": ["a/same"], "folder": "../out"}
    )
    assert outside.status_code == 400
    assert (root / "a" / "same.md").exists()
