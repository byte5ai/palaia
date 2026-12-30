"""An item without an id of its own is found again after a move (#1339)."""

from __future__ import annotations

from pathlib import Path

import pytest

from palaia_hub.importers import ImportReport, ImportService, LoadResult, SourceItem
from palaia_hub.vault.engine import VaultEngine

pytestmark = pytest.mark.anyio

ENEX = """<?xml version="1.0" encoding="UTF-8"?>
<en-export>
<note><title>{one}</title><content><![CDATA[<en-note><div>{one} text, see
<a href="evernote:///view/1/s1/a/a/">{two}</a></div></en-note>]]></content>
<created>20250203T040506Z</created><tag>trip</tag></note>
<note><title>{two}</title><content><![CDATA[<en-note><div>{two} text, see
<a href="evernote:///view/1/s1/b/b/">{one}</a></div></en-note>]]></content>
<created>20250204T040506Z</created></note>
</en-export>
"""


@pytest.fixture
async def service(tmp_path: Path) -> ImportService:
    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    return ImportService(engine_for)


async def _run(service: ImportService, source: str, files: dict[str, str]) -> ImportReport:
    load = LoadResult(items=[SourceItem(path=p, content=t.encode()) for p, t in files.items()])
    preview = await service.preview(load, source=source, vault="work")
    report = await service.apply(load, source=source, vault="work")
    # The preview promises what the import does.
    assert [i.outcome for i in preview.items] == [i.outcome for i in report.items]
    return report


def _outcomes(report: ImportReport) -> dict[str, str]:
    return {item.source_path: item.outcome for item in report.items}


async def test_moved_notes_that_link_each_other_are_not_imported_again(
    service: ImportService,
) -> None:
    index = "All of it: [[a/Plan]].\n"
    files = {
        "Index.md": index,
        "a/Plan.md": "# Plan\n\nSee [[Costs]].\n",
        "a/Costs.md": "# Costs\n\nBack to [[Plan]].\n",
    }
    await _run(service, "markdown", files)
    moved = {
        "Index.md": index.replace("a/Plan", "b/Plan"),
        "b/Plan.md": files["a/Plan.md"],
        "b/Costs.md": files["a/Costs.md"],
    }
    report = await _run(service, "markdown", moved)
    assert set(_outcomes(report).values()) == {"already-imported"}


async def test_the_same_notebook_under_another_file_name_is_not_imported_again(
    service: ImportService,
) -> None:
    text = ENEX.format(one="Lake", two="Mountain")
    first = await _run(service, "evernote", {"Trips.enex": text})
    assert [item.outcome for item in first.items] == ["created", "created"]
    again = await _run(service, "evernote", {"Trips export 2.enex": text})
    assert [item.outcome for item in again.items] == ["already-imported"] * 2


async def test_two_notes_that_say_the_same_both_come_in(service: ImportService) -> None:
    text = "# Shopping\n\nMilk.\n"
    first = await _run(service, "markdown", {"home/Shopping.md": text})
    assert _outcomes(first) == {"home/Shopping.md": "created"}
    both = {"home/Shopping.md": text, "office/Shopping.md": text}
    assert _outcomes(await _run(service, "markdown", both)) == {
        "home/Shopping.md": "already-imported",
        "office/Shopping.md": "created",
    }
    # Both moved: one note each, and a third one is new.
    moved = {"x/Shopping.md": text, "y/Shopping.md": text, "z/Shopping.md": text}
    assert sorted(_outcomes(await _run(service, "markdown", moved)).values()) == [
        "already-imported",
        "already-imported",
        "created",
    ]


async def test_another_title_or_text_is_another_note(service: ImportService) -> None:
    await _run(service, "markdown", {"a/Plan.md": "# Plan\n\nOne.\n"})
    report = await _run(
        service,
        "markdown",
        {"b/Plan.md": "# Plan\n\nTwo.\n", "b/Idea.md": "# Idea\n\nOne.\n"},
    )
    assert set(_outcomes(report).values()) == {"created"}
