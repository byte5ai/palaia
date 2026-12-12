"""Issue #769: an item imported before is recognised by its stable key.

A source names each item by a key that survives renaming and moving it (a
Notion page's id, a Mem0 memory's id, a file's path); the digest of that
key ends every import permalink. A re-import must find the earlier note
by it, not only by the full permalink, which also holds the item's name:

- a renamed or moved item is reported as already imported, and links to
  it point at the note it already has;
- an item whose text changed is reported as changed, never imported as a
  second note or capture, also after its capture was curated;
- a different file under a path imported before is reported, not passed
  off as the same file again.

The exports are built here in the documented shapes of the tools (Notion
"Markdown & CSV" names, the Mem0 CLI envelope); none holds personal data.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from palaia_hub.importers import (
    ImportOptions,
    ImportReport,
    ImportService,
    LoadResult,
    SourceItem,
)
from palaia_hub.importers.compose import content_digest, permalink_identity
from palaia_hub.vault.engine import VaultEngine
from palaia_hub.vault.links import iter_links

pytestmark = pytest.mark.anyio

A = "a" * 32
B = "b" * 32
C = "c" * 32
D = "d" * 32
PINNED = datetime(2026, 1, 1, tzinfo=UTC)


async def _engine(tmp_path: Path) -> VaultEngine:
    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()
    return engine


async def _apply(
    engine: VaultEngine, files: dict[str, str], source: str, **options: str
) -> ImportReport:
    async def engine_for(_name: str) -> VaultEngine:
        return engine

    load = LoadResult(
        items=[
            SourceItem(path=path, content=text.encode(), mtime=PINNED)
            for path, text in sorted(files.items())
        ]
    )
    destination = options.pop("destination", None)
    return await ImportService(engine_for).apply(
        load,
        source=source,
        vault="work",
        options=ImportOptions(destination=destination, extra=options),  # type: ignore[arg-type]
    )


def _outcomes(report: ImportReport) -> dict[str, tuple[str, str]]:
    return {item.source_path: (item.outcome, item.detail) for item in report.items}


def _note_files(engine: VaultEngine, folder: str) -> list[str]:
    return sorted(path for path in engine.catalog if path.startswith(f"{folder}/"))


# ------------------------------------------------------------------ Notion


async def test_a_notion_page_renamed_or_moved_is_not_imported_again(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    first = await _apply(
        engine,
        {
            f"Team Wiki {A}.md": "# Team Wiki\n\nHow we work together.\n",
            f"Roadmap {B}.md": "# Roadmap\n\nWhat ships next quarter.\n",
        },
        "notion",
    )
    wiki = next(item.permalink for item in first.items if item.source_path.startswith("Team"))
    assert first.created_count == 2

    # Exported again: one page renamed, one moved under another page, and a
    # new page that links to the renamed one by its new name.
    again = await _apply(
        engine,
        {
            f"Handbook {A}.md": "# Handbook\n\nHow we work together.\n",
            f"Archive {C}.md": "# Archive\n\nOld things.\n",
            f"Archive/Roadmap {B}.md": "# Roadmap\n\nWhat ships next quarter.\n",
            f"Onboarding {D}.md": f"# Onboarding\n\nRead the [Handbook](Handbook%20{A}.md).\n",
        },
        "notion",
    )

    outcomes = _outcomes(again)
    assert outcomes[f"Handbook {A}.md"][0] == "already-imported"
    assert f"imported before as {wiki!r}" in outcomes[f"Handbook {A}.md"][1]
    assert outcomes[f"Archive/Roadmap {B}.md"][0] == "already-imported"
    assert again.created_count == 2  # Archive and Onboarding only
    assert len(_note_files(engine, "imported/notion")) == 4
    onboarding = next(
        item.permalink for item in again.items if item.source_path.startswith("Onboarding")
    )
    path = engine.path_for_permalink(onboarding)
    assert path is not None
    assert f"[[{wiki}|" in engine.read_note_at(path).body


async def test_the_same_notion_page_twice_in_one_export_is_kept_once(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    report = await _apply(
        engine,
        {
            f"Team Wiki {A}.md": "# Team Wiki\n\nHow we work.\n",
            f"Copies/Team Wiki {A}.md": "# Team Wiki\n\nHow we work.\n",
        },
        "notion",
    )
    assert report.created_count == 1
    [kept, dropped] = report.items
    assert dropped.outcome == "skipped"
    assert f"same source item as {kept.source_path!r}" in dropped.detail


async def test_a_link_to_a_copy_left_out_points_at_the_copy_kept(tmp_path: Path) -> None:
    """The rc16 review: links to the copy that is not written dangled."""
    engine = await _engine(tmp_path)
    report = await _apply(
        engine,
        {
            f"Copies/Team Wiki {A}.md": "# Team Wiki\n\nHow we work.\n",
            f"Team Wiki {A}.md": "# Team Wiki\n\nHow we work.\n",
            f"Onboarding {D}.md": (
                f"# Onboarding\n\nRead the [wiki](Team%20Wiki%20{A}.md) "
                f"or its [copy](Copies/Team%20Wiki%20{A}.md).\n"
            ),
        },
        "notion",
    )

    [kept] = [
        item
        for item in report.items
        if "Team Wiki" in item.source_path and item.outcome == "created"
    ]
    assert report.created_count == 2
    assert _link_targets(engine, report) == {kept.permalink}


async def test_a_link_to_a_copy_of_a_page_imported_before_points_at_the_earlier_note(
    tmp_path: Path,
) -> None:
    engine = await _engine(tmp_path)
    first = await _apply(engine, {f"Team Wiki {A}.md": "# Team Wiki\n\nHow we work.\n"}, "notion")
    [wiki] = first.items

    again = await _apply(
        engine,
        {
            f"Copies/Handbook {A}.md": "# Handbook\n\nHow we work.\n",
            f"Handbook {A}.md": "# Handbook\n\nHow we work.\n",
            f"Onboarding {D}.md": (
                f"# Onboarding\n\nRead the [wiki](Handbook%20{A}.md) "
                f"or its [copy](Copies/Handbook%20{A}.md).\n"
            ),
        },
        "notion",
    )

    assert again.created_count == 1  # Onboarding only
    assert _link_targets(engine, again) == {wiki.permalink}


def _link_targets(engine: VaultEngine, report: ImportReport) -> set[str]:
    """Every link target in the notes ``report`` wrote; each must be a note."""
    targets: set[str] = set()
    for item in report.items:
        if item.outcome != "created":
            continue
        path = engine.path_for_permalink(item.permalink)
        assert path is not None
        targets.update(link.target for link in iter_links(engine.read_note_at(path).body))
    assert all(engine.path_for_permalink(target) for target in targets), targets
    return targets


# -------------------------------------------------------------------- Mem0


def _mem0(memory: str) -> str:
    """``mem0 list --output json`` (the CLI's agent envelope) with one memory."""
    record = {"id": "m1", "memory": memory, "created_at": "2026-05-04T10:00:00Z"}
    return json.dumps(
        {"status": "success", "command": "list", "scope": {"user_id": "alex"}, "data": [record]}
    )


async def test_a_mem0_memory_edited_under_its_id_is_reported_not_captured_again(
    tmp_path: Path,
) -> None:
    engine = await _engine(tmp_path)
    first = await _apply(engine, {"alex.json": _mem0("Prefers tea in the morning")}, "mem0")
    [capture] = first.items
    assert capture.outcome == "created"

    edited = await _apply(engine, {"alex.json": _mem0("Prefers green tea at noon")}, "mem0")

    [item] = edited.items
    assert item.outcome == "skipped"
    assert f"imported before as {capture.permalink!r}" in item.detail
    assert "changed since" in item.detail
    assert _note_files(engine, "inbox") == [f"{capture.permalink}.md"]

    # The curator files the capture and deletes it; the edited memory is
    # still known, under its new wording too.
    await engine.delete_note(capture.permalink)
    after = await _apply(engine, {"alex.json": _mem0("Prefers green tea at noon")}, "mem0")
    [item] = after.items
    assert (item.outcome, after.created_count) == ("already-imported", 0)
    assert "curated or removed" in item.detail
    assert _note_files(engine, "inbox") == []


# ---------------------------------------------------------------- Markdown


async def test_a_markdown_capture_with_a_new_title_is_not_captured_again(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    note = "---\ntitle: {title}\n---\n\nShip the importer before the release.\n"
    first = await _apply(
        engine, {"ideas/plan.md": note.format(title="Alpha")}, "markdown", destination="capture"
    )
    assert first.created_count == 1

    renamed = await _apply(
        engine, {"ideas/plan.md": note.format(title="Beta")}, "markdown", destination="capture"
    )

    [item] = renamed.items
    assert item.outcome == "already-imported"
    assert f"imported before as {first.items[0].permalink!r}" in item.detail
    assert len(_note_files(engine, "inbox")) == 1


async def test_another_file_under_a_known_path_is_reported_not_passed_as_imported(
    tmp_path: Path,
) -> None:
    """The comment on #769: two ``CLAUDE.md`` from different projects, sent
    under the same path, used to pass as "already imported"."""
    engine = await _engine(tmp_path)
    await _apply(engine, {"app/CLAUDE.md": "Run the tests first.\n"}, "claude-code")

    same = await _apply(engine, {"app/CLAUDE.md": "Run the tests first.\n"}, "claude-code")
    other = await _apply(engine, {"app/CLAUDE.md": "Deploy on Tuesdays.\n"}, "claude-code")

    assert [item.outcome for item in same.items] == ["already-imported"]
    [item] = other.items
    assert item.outcome == "skipped"
    assert "another file under the same path" in item.detail
    assert "update" in item.detail


async def test_a_note_imported_before_digests_were_kept_still_counts_as_imported(
    tmp_path: Path,
) -> None:
    """Imports from 3.0.0-rc14 and rc15 carry no content digest: their notes
    stay "already imported", whatever the file says now."""
    engine = await _engine(tmp_path)
    first = await _apply(engine, {"notes/a.md": "First wording.\n"}, "markdown")
    path = engine.path_for_permalink(first.items[0].permalink)
    assert path is not None
    file = tmp_path / "vault" / path
    lines = file.read_text(encoding="utf-8").split("\n")
    file.write_text(
        "\n".join(line.replace(", content_digest: ", ", x: ") for line in lines), encoding="utf-8"
    )
    await engine.refresh()

    again = await _apply(engine, {"notes/a.md": "Second wording.\n"}, "markdown")

    assert [item.outcome for item in again.items] == ["already-imported"]


# ------------------------------------------------------------- the digests


def test_a_link_to_an_imported_item_counts_by_its_identity() -> None:
    old = "See [[imported/notion/team-wiki-abcdefghij|Team Wiki]] and [[Other]].\n"
    renamed = "See [[imported/notion/handbook-abcdefghij|Handbook]] and [[Other]].\r\n"
    assert content_digest(old) == content_digest(renamed)
    assert content_digest(old) != content_digest(old.replace("See", "Read"))
    assert content_digest(old) != content_digest(old.replace("[[Other]]", "[[Else]]"))
    assert permalink_identity("imported/notion/handbook-abcdefghij") == "abcdefghij"
    assert permalink_identity("inbox/mem0-prefers-tea-abcdefghij") == "abcdefghij"
    assert permalink_identity("projects/handbook-abcdefghij") is None
    assert permalink_identity("imported/basic-memory/notes/plain") is None
