"""What a move leaves intact: links, history, and a run of many notes.

Issues #1382 (links that name a folder), #1369 (the history of a note is its
own), #1348 (one bad file does not end a run) and #1349 (two files with one
address).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.vault import (
    ChangeEvent,
    EventBus,
    NoteDeleted,
    NoteModified,
    NoteMoved,
    VaultEngine,
)

pytestmark = pytest.mark.anyio


async def _vault(root: Path, files: dict[str, str]) -> tuple[VaultEngine, list[ChangeEvent]]:
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    events: list[ChangeEvent] = []
    bus = EventBus()
    bus.subscribe(events.append)
    engine = VaultEngine(root, "work", bus=bus)
    await engine.open(purpose="moves", create=True)
    await engine.commit_external_changes()
    events.clear()
    return engine, events


def _read(engine: VaultEngine, path: str) -> str:
    return (engine.root / path).read_text(encoding="utf-8")


# ------------------------------------------------------------------- links


async def test_links_that_name_the_folder_follow_a_move(tmp_path: Path) -> None:
    engine, events = await _vault(
        tmp_path / "v",
        {
            "Kunden Alt/Meier Notiz.md": "Über Meier. Mehr: [[Kunden Alt/Meier Notiz#Preise]]\n",
            "Start.md": (
                "[[Kunden Alt/Meier Notiz]] und ![[Kunden Alt/Meier Notiz#Kopf|der Kopf]]\n"
                "[[Kunden Alt/Meier Notiz.md]] [[kunden alt/meier notiz]]\n"
                "| a | [[Kunden Alt/Meier Notiz\\|Meier]] |\n"
                "`[[Kunden Alt/Meier Notiz]]` [[Meier Notiz]] [[Kunden Alt/Schulz]]\n"
            ),
            "Kunden Alt/Schulz.md": "Schulz.\n",
        },
    )
    result = await engine.move_note("Kunden Alt/Meier Notiz.md", "Kunden Neu/Meier Notiz.md")
    assert _read(engine, "Start.md") == (
        "[[Kunden Neu/Meier Notiz]] und ![[Kunden Neu/Meier Notiz#Kopf|der Kopf]]\n"
        "[[Kunden Neu/Meier Notiz.md]] [[Kunden Neu/Meier Notiz]]\n"
        "| a | [[Kunden Neu/Meier Notiz\\|Meier]] |\n"
        # Code, a link by title and a link to another note stay as they are.
        "`[[Kunden Alt/Meier Notiz]]` [[Meier Notiz]] [[Kunden Alt/Schulz]]\n"
    )
    # Its own link to itself as well, and the caller gets that text.
    assert "[[Kunden Neu/Meier Notiz#Preise]]" in _read(engine, "Kunden Neu/Meier Notiz.md")
    assert result.note is not None
    assert "[[Kunden Neu/Meier Notiz#Preise]]" in result.note.body

    # One commit holds the move and the links, and the events name both.
    assert engine.git.dirty_paths() == []
    assert (await engine.history("Start.md"))[0].sha == engine.git.head()
    assert [(type(event), event.path) for event in events] == [
        (NoteMoved, "Kunden Neu/Meier Notiz.md"),
        (NoteModified, "Start.md"),
    ]
    assert events[0].checksum == result.note.checksum  # type: ignore[union-attr]
    await engine.close()


async def test_a_link_that_still_leads_there_is_left_alone(tmp_path: Path) -> None:
    text = "[[projekte/dach]] und [[Alt/Notiz]]\n"
    engine, _ = await _vault(
        tmp_path / "v",
        {
            "projekte/dach.md": "---\ntitle: Dach\npermalink: projekte/dach\n---\n\nx\n",
            # The curator's moves keep the old path as an alias.
            "Alt/Notiz.md": "---\ntitle: N\npermalink: n\naliases: [alt/notiz]\n---\n\nx\n",
            "Start.md": text,
        },
    )
    await engine.move_note("projekte/dach", "archiv/dach.md")
    await engine.move_note("n", "Neu/Notiz.md")
    assert _read(engine, "Start.md") == text
    await engine.close()


async def test_moving_many_notes_updates_links_between_them(tmp_path: Path) -> None:
    engine, events = await _vault(
        tmp_path / "v",
        {
            "Alt/A.md": "[[Alt/B]]\n",
            "Alt/B.md": "[[Alt/A]]\n",
            "Start.md": "[[Alt/A]] [[Alt/B]]\n",
        },
    )
    before = len(engine.git.log())
    moved, failed = await engine.move_notes(["Alt/A.md", "Alt/B.md"], "Neu")
    assert (moved, failed) == (["Neu/A.md", "Neu/B.md"], [])
    assert _read(engine, "Neu/A.md") == "[[Neu/B]]\n"
    assert _read(engine, "Neu/B.md") == "[[Neu/A]]\n"
    assert _read(engine, "Start.md") == "[[Neu/A]] [[Neu/B]]\n"
    assert len(engine.git.log()) == before + 1
    assert engine.git.dirty_paths() == []
    assert [event.path for event in events] == ["Neu/A.md", "Neu/B.md", "Start.md"]
    await engine.close()


async def test_build_context_follows_the_link_after_the_move(tmp_path: Path) -> None:
    from palaia_hub.gateway.wiring import EngineVaultService
    from palaia_hub.index import EmbeddingConfig, VaultIndex

    engine, _ = await _vault(
        tmp_path / "v",
        {
            "Kunden Alt/Meier Notiz.md": "Über Meier.\n",
            "Kunden/Meier Notiz.md": "Ein anderer Meier.\n",
            "Start.md": "[[Kunden Alt/Meier Notiz]]\n",
        },
    )
    await engine.assign_missing_permalinks()
    index = VaultIndex(engine, embedding=EmbeddingConfig(enabled=False))
    await index.open(start_worker=False)
    service = EngineVaultService(engine, index)

    async def reached() -> list[str]:
        return [node.permalink for node in (await service.build_context(ref="start")).nodes]

    assert await reached() == ["start", "kunden-alt/meier-notiz"]
    await engine.move_note("kunden-alt/meier-notiz", "Kunden Neu/Meier Notiz.md")
    assert await reached() == ["start", "kunden-alt/meier-notiz"]
    await index.close()
    await engine.close()


# ----------------------------------------------------------------- history


def _template(name: str) -> str:
    return "".join(f"## Punkt {n}\n\nNoch nichts notiert.\n\n" for n in range(9)) + name + "\n"


async def test_the_history_leaves_out_notes_that_look_alike(tmp_path: Path) -> None:
    engine, _ = await _vault(tmp_path / "v", {})
    await engine.write_note("a/teil-1.md", body=_template("eins"), title="Teil eins")
    await engine.write_note("b/teil-3.md", body=_template("drei"), title="Teil drei")
    assert len(await engine.history("b/teil-3")) == 1
    await engine.close()


async def test_the_history_follows_the_notes_own_moves(tmp_path: Path) -> None:
    engine, _ = await _vault(tmp_path / "v", {})
    await engine.write_note("a/x.md", body=_template("x"), title="X")
    await engine.write_note("a/y.md", body=_template("y"), title="Y")
    # Both at once, so one commit removes two files that look alike.
    await engine.move_notes(["a/x", "a/y"], "b")
    note = await engine.read_note("a/x")
    await engine.edit_note("a/x", body="Ganz anders.\n", expected_checksum=note.checksum)
    # Moved and changed outside palaia, back to the first folder.
    os.replace(engine.root / "b/x.md", engine.root / "a/x.md")
    with (engine.root / "a/x.md").open("a", encoding="utf-8") as file:
        file.write("Nachtrag.\n")
    await engine.commit_external_changes()
    subjects = [c.subject.rpartition(": ")[2] for c in await engine.history("a/x")]
    assert len(subjects) == 4
    assert "external" in subjects[0]
    assert subjects[1:] == ["edit a/x", "move 2 note(s)", "write a/x"]
    assert len(await engine.history("a/x", limit=2)) == 2
    await engine.close()


async def test_the_history_of_a_renamed_note_goes_back_to_its_start(tmp_path: Path) -> None:
    engine, _ = await _vault(tmp_path / "v", {})
    await engine.write_note("a/x.md", body="x\n", title="X")
    await engine.rename_entity("a/x", "Neuer Name", rename_file=True)
    assert len(await engine.history("a/neuer-name")) == 2
    await engine.close()


async def test_a_new_note_under_an_old_file_name_starts_its_own_history(tmp_path: Path) -> None:
    engine, _ = await _vault(tmp_path / "v", {})
    await engine.write_note("ideen.md", body="alt\n", title="Ideen", permalink="ideen")
    kept = (engine.root / "ideen.md").read_bytes()
    await engine.delete_note("ideen")
    await engine.write_note("ideen.md", body="neu\n", title="Andere", permalink="andere")
    assert len(await engine.history("andere")) == 1
    # The very same note brought back keeps what it had.
    (engine.root / "ideen.md").write_bytes(kept)
    await engine.commit_external_changes()
    assert len(await engine.history("ideen.md")) == 2
    await engine.close()


# -------------------------------------------------------------- many at once


async def _three(root: Path) -> tuple[VaultEngine, list[ChangeEvent]]:
    return await _vault(
        root,
        {
            f"alt/{name}.md": f"---\ntitle: {name}\npermalink: {name}\n---\n\n{name}\n"
            for name in "abc"
        },
    )


@pytest.mark.parametrize("action", ["move", "delete"])
async def test_a_file_that_is_gone_does_not_end_the_run(tmp_path: Path, action: str) -> None:
    engine, events = await _three(tmp_path / "v")
    (engine.root / "alt/b.md").unlink()
    if action == "move":
        done, failed = await engine.move_notes(["a", "b", "c"], "neu")
        assert [reference for reference, _ in failed] == ["b"]
    else:
        done, failed = await engine.delete_notes(["a", "b", "c"])
        assert failed == []
    assert len(done) == 2
    assert engine.git.dirty_paths() == []
    # The search index hears about all three.
    assert sorted(event.permalink or "" for event in events) == ["a", "b", "c"]
    assert [type(event) for event in events if event.permalink == "b"] == [NoteDeleted]
    await engine.close()


@pytest.mark.parametrize("action", ["move", "delete"])
async def test_a_file_without_access_does_not_end_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    from palaia_hub.vault import engine as engine_module

    engine, events = await _three(tmp_path / "v")
    # As root, or on some file systems, access rights stop nobody.
    function = "atomic_move" if action == "move" else "durable_unlink"
    real: Any = getattr(engine_module, function)

    def refusing(path: Path, *rest: Any) -> Any:
        if path.name == "b.md":
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *rest)

    monkeypatch.setattr(engine_module, function, refusing)
    if action == "move":
        done, failed = await engine.move_notes(["a", "b", "c"], "neu")
    else:
        done, failed = await engine.delete_notes(["a", "b", "c"])
    assert len(done) == 2
    assert [reference for reference, _ in failed] == ["b"]
    assert (engine.root / "alt/b.md").exists()
    assert engine.git.dirty_paths() == []
    assert sorted(event.permalink or "" for event in events) == ["a", "c"]
    await engine.close()


async def test_a_path_names_one_of_two_files_with_one_address(tmp_path: Path) -> None:
    text = "---\ntitle: Plan\npermalink: plan\n---\n\nText\n"
    engine, _ = await _vault(tmp_path / "v", {"plan.md": text, "plan Kopie.md": text})
    removed, failed = await engine.delete_notes(["plan Kopie.md"])
    assert (removed, failed) == (["plan Kopie.md"], [])
    assert (engine.root / "plan.md").exists()
    await engine.close()
