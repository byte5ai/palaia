"""The name ``write`` gives a note (#1381), and attachments in notes (#1383)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from palaia_hub.gateway.vault_protocol import VaultServiceError
from palaia_hub.gateway.wiring import EngineVaultService
from palaia_hub.recall.embeds import SourceNote, resolve_references
from palaia_hub.vault import VaultDoctor, VaultEngine

pytestmark = pytest.mark.anyio


async def _engine(root: Path) -> VaultEngine:
    engine = VaultEngine(root, "work")
    await engine.open(create=True)
    return engine


async def test_titles_that_share_a_file_name_each_get_a_note(tmp_path: Path) -> None:
    engine = await _engine(tmp_path / "work")
    service = EngineVaultService(engine)
    titles = ["C++", "C#", "会議メモ", "Заметка"]
    notes = [await service.write(title, f"About {title}.", folder="notes") for title in titles]

    assert len({note.permalink for note in notes}) == 4
    for title, note in zip(titles, notes, strict=True):
        assert (await service.read(note.permalink)).title == title
    assert {path for path in engine.catalog if path.startswith("notes/")} == {
        "notes/c.md",
        "notes/c-2.md",
        "notes/note.md",
        "notes/note-2.md",
    }


async def test_a_note_of_the_same_title_is_still_the_one_to_edit(tmp_path: Path) -> None:
    service = EngineVaultService(await _engine(tmp_path / "work"))
    for title in ("C++", "C#"):
        await service.write(title, "Text.")
    with pytest.raises(VaultServiceError, match=r"'c-2\.md' already exists"):
        await service.write("c#", "Again.")


async def test_notes_written_at_the_same_time_each_get_a_name(tmp_path: Path) -> None:
    """Issue #1424: the name is chosen before the write has its turn."""
    service = EngineVaultService(await _engine(tmp_path / "work"))
    titles = ["D#", "D++", "D", "d"]
    results = await asyncio.gather(
        *(service.write(title, f"About {title}.") for title in titles), return_exceptions=True
    )

    notes = [result for result in results if not isinstance(result, BaseException)]
    assert [note.title for note in notes] == ["D#", "D++", "D"]
    assert len({note.permalink for note in notes}) == 3
    for note in notes:
        assert (await service.read(note.permalink)).body.strip() == f"About {note.title}."
    # "d" is the title of a note that is there now: the one to edit.
    assert isinstance(results[3], VaultServiceError)
    assert "already exists" in str(results[3])


async def test_captures_saved_at_the_same_time_are_all_kept(tmp_path: Path) -> None:
    service = EngineVaultService(await _engine(tmp_path / "work"))
    contents = ["One.", "Two.", "Three.", "Four.", "Four."]
    results = await asyncio.gather(
        *(
            service.capture(what_it_concerns="Deploy", why_keep="Needed.", content=content)
            for content in contents
        )
    )

    assert [result.title for result in results] == ["Deploy"] * 5
    assert len({result.permalink for result in results}) == 4
    # The same capture twice is one, whichever of the two came first.
    assert [result.duplicate for result in results].count(True) == 1
    for result, content in zip(results, contents, strict=True):
        assert content in (await service.read(result.permalink)).body


@pytest.mark.skipif(os.geteuid() == 0, reason="access rights do not stop root")
@pytest.mark.parametrize("closed", ["plan.md", "closed"])
async def test_a_refusal_for_lack_of_access_does_not_name_the_servers_path(
    tmp_path: Path, closed: str
) -> None:
    root = tmp_path / "work"
    engine = await _engine(root)
    service = EngineVaultService(engine)
    await service.write("Known", "Known.")
    (root / "closed").mkdir()
    (root / "plan.md").write_text("Someone's.", encoding="utf-8")
    for name in (closed, "known.md"):
        (root / name).chmod(0)
    try:
        for attempt in (
            service.write("Plan", "Mine.", folder="" if closed == "plan.md" else closed),
            service.read("known"),
        ):
            with pytest.raises(VaultServiceError) as refused:
                await attempt
            assert "palaia has no access to" in str(refused.value)
            assert str(tmp_path) not in str(refused.value)
            assert "Errno" not in str(refused.value)
    finally:
        for name in (closed, "known.md"):
            (root / name).chmod(0o700)
    assert (root / "plan.md").read_text(encoding="utf-8") == "Someone's."


class _NoNotes:
    def resolve(self, target: str) -> SourceNote | None:
        return None


@pytest.mark.parametrize(
    ("embed", "shown"),
    [
        ("![[foto.png]]", "[image: foto.png]"),
        ("![[img/Foto.JPG|300]]", "[image: Foto.JPG]"),
        ("![[plan.pdf#page=2]]", "[file: plan.pdf]"),
        ("![[memo.m4a]]", "[audio: memo.m4a]"),
        ("![[Release 2.0]]", "⟦missing: Release 2.0⟧"),
    ],
)
def test_an_attachment_is_no_missing_note(embed: str, shown: str) -> None:
    entry = SourceNote(permalink="trip", title="Trip", body=embed)
    resolved = resolve_references(embed, entry=entry, source=_NoNotes())
    assert resolved.text == shown
    assert bool(resolved.warnings) == shown.startswith("⟦")


async def test_the_doctor_reports_only_an_attachment_that_is_not_there(tmp_path: Path) -> None:
    root = tmp_path / "work"
    engine = await _engine(root)
    (root / "img").mkdir()
    (root / "img" / "Foto 1.PNG").write_bytes(b"x")
    links = "![[Foto 1.png]] ![[img/foto 1.png]] ![[../img/Foto 1.PNG]] ![[gone.png]]"
    await engine.write_note("trips/lake", title="Lake", body=links)
    findings = [f for f in await VaultDoctor(engine).verify() if f.code == "dangling-link"]
    assert [f.detail.split("[[")[1].split("]]")[0] for f in findings] == ["gone.png"]
