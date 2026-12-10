"""MemPalace knowledge graph import (issue #742).

The fixtures under ``fixtures/import-mempalace*/`` were produced by
MemPalace 3.12.0 itself (see that folder's README); these tests cover what
the golden round trip does not: detection against the neighbours, an
incomplete export, the two export routes meeting on the same facts, the
identity of a fact across spelling and validity changes, and what is
reported instead of imported.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from palaia_hub.importers import (
    ImportOptions,
    ImportService,
    LoadResult,
    SourceItem,
    detect_source,
    get_source,
    items_from_directory,
    sources,
)
from palaia_hub.importers.mempalace_source import NOT_AN_EXPORT_REASON
from palaia_hub.vault import parse as vparse
from palaia_hub.vault.engine import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
PAGES = FIXTURES / "import-mempalace" / "source"
SESSION = FIXTURES / "import-mempalace-session" / "source"
OWN_FIXTURES = ("import-mempalace", "import-mempalace-notes", "import-mempalace-session")


def _load(folder: Path) -> LoadResult:
    return items_from_directory(folder, wants=get_source("mempalace").wants)


def _page(offset: int, total: int, *facts: dict[str, object], entity: str = "all") -> str:
    payload = {
        "entity": entity,
        "timeline": list(facts),
        "count": len(facts),
        "total": total,
        "offset": offset,
        "limit": 100,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def _fact(
    subject: str,
    predicate: str,
    obj: str,
    valid_from: str | None = None,
    valid_to: str | None = None,
) -> dict[str, object]:
    return {
        "subject": subject,
        "predicate": predicate,
        "object": obj,
        "valid_from": valid_from,
        "valid_to": valid_to,
        "current": valid_to is None,
    }


def _items(*pairs: tuple[str, str]) -> LoadResult:
    return LoadResult(items=[SourceItem(path=path, content=text.encode()) for path, text in pairs])


async def _service(tmp_path: Path) -> tuple[ImportService, VaultEngine]:
    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    return ImportService(engine_for), engine


# ------------------------------------------------------------ detection


def test_own_exports_are_detected_as_mempalace_by_a_clear_margin() -> None:
    for fixture in OWN_FIXTURES:
        items = items_from_directory(FIXTURES / fixture / "source").items
        assert detect_source(items).name == "mempalace", fixture
        others = [s.detect(items) for name, s in sources().items() if name != "mempalace"]
        assert max(others, default=0) < get_source("mempalace").detect(items), fixture


def test_mempalace_claims_no_other_sources_export() -> None:
    mempalace = get_source("mempalace")
    for fixture in sorted(FIXTURES.glob("import-*")):
        if fixture.name in OWN_FIXTURES or not (fixture / "source").is_dir():
            continue
        items = items_from_directory(fixture / "source").items
        assert mempalace.detect(items) == 0, fixture.name


def test_the_markdown_export_and_other_files_are_not_part_of_the_source() -> None:
    mempalace = get_source("mempalace")
    assert mempalace.wants("kg-timeline-000.json")
    assert mempalace.wants("export/KG.JSONL")
    assert not mempalace.wants("wing_code/chromadb-setup.md")
    assert not mempalace.wants("knowledge_graph.sqlite3")


# ------------------------------------------------------------ completeness


async def test_a_missing_page_is_reported_and_the_rest_imported(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    load = _load(PAGES)
    without_middle = LoadResult(
        items=[item for item in load.items if item.path != "kg-timeline-004.json"]
    )

    report = await service.preview(without_middle, source="mempalace", vault="work")

    assert report.created_count == 6
    [gap] = report.skipped
    assert gap.source_path == "kg-timeline-000.json"
    assert "misses 4 of the 10 facts" in gap.reason
    assert "positions 4-7" in gap.reason
    assert "mempalace_kg_timeline" in gap.reason


async def test_notes_wait_until_the_export_holds_every_fact_of_their_subject(
    tmp_path: Path,
) -> None:
    # A note imported once is never completed later, so a note that may lack
    # facts is held back with the reason instead of written incomplete.
    service, _ = await _service(tmp_path)
    notes = ImportOptions(destination="note")
    load = _load(PAGES)
    without_middle = LoadResult(
        items=[item for item in load.items if item.path != "kg-timeline-004.json"]
    )

    gapped = await service.preview(without_middle, source="mempalace", vault="work", options=notes)

    assert gapped.created_count == 0
    assert "misses 4 of the 10 facts" in gapped.skipped[0].reason
    held = [skip.reason for skip in gapped.skipped[1:]]
    assert held and all(reason.startswith("no note about ") for reason in held)

    # One entity's own listing (named in another spelling) is complete for
    # that entity only; a subject listed there in passing waits.
    kai_only = _items(
        (
            "kai.json",
            _page(
                0,
                2,
                _fact("Kai", "works_on", "Vega", "2026-03-02"),
                _fact("Maya", "reports_to", "Kai", "2026-01-10"),
                entity="kai ",
            ),
        )
    )

    partial = await service.preview(kai_only, source="mempalace", vault="work", options=notes)

    assert [item.permalink for item in partial.items] == ["imported/mempalace/kai-noahbiccfh"]
    [maya] = partial.skipped
    assert maya.reason.startswith("no note about Maya: ")
    assert "as captures" in maya.reason


@pytest.mark.parametrize(
    ("missing", "held_back"),
    [
        pytest.param("object", ["Kai"], id="an-entry-without-object"),
        pytest.param("subject", ["Kai", "Vega"], id="an-entry-without-subject"),
    ],
)
async def test_an_unreadable_entry_holds_back_the_notes_it_may_belong_to(
    tmp_path: Path, missing: str, held_back: list[str]
) -> None:
    # The page is complete by its counts (count 3 of total 3), but one entry
    # cannot be read: a note it may belong to would lack that fact for good.
    service, _ = await _service(tmp_path)
    broken = {**_fact("Kai", "works_on", "Vega", "2026-03-02"), missing: None}
    load = _items(
        (
            "kg.json",
            _page(
                0,
                3,
                _fact("Kai", "reports_to", "Maya", "2026-01-10"),
                broken,
                _fact("Vega", "depends_on", "Orion"),
            ),
        )
    )

    report = await service.preview(
        load, source="mempalace", vault="work", options=ImportOptions(destination="note")
    )

    entry, *held = report.skipped
    assert (entry.source_path, entry.reason) == (
        "kg.json#1",
        "a timeline entry without subject, predicate or object; not imported",
    )
    assert [skip.reason.split(":")[0] for skip in held] == [
        f"no note about {name}" for name in held_back
    ]
    written = [item.permalink.rsplit("/", 1)[1].rsplit("-", 1)[0] for item in report.items]
    assert written == ([] if "Vega" in held_back else ["vega"])


async def test_overlapping_pages_import_each_fact_once(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    facts = [_fact("Kai", "works_on", "Vega", "2026-03-02"), _fact("Vega", "depends_on", "Orion")]
    load = _items(
        ("a.json", _page(0, 2, *facts)),
        ("b.json", _page(1, 2, facts[1])),
    )

    report = await service.preview(load, source="mempalace", vault="work")

    assert report.created_count == 2
    assert report.skipped == []
    assert all(item.outcome == "created" for item in report.items)


# ------------------------------------------------------------ identity


async def test_pages_and_the_shell_session_meet_on_the_same_facts(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    first = await service.apply(_load(PAGES), source="mempalace", vault="work")
    second = await service.apply(_load(SESSION), source="mempalace", vault="work")

    assert first.created_count == 10
    assert second.created_count == 0
    assert second.already_imported_count == 10


async def test_a_respelled_name_is_the_same_fact_and_an_ended_fact_a_new_one(
    tmp_path: Path,
) -> None:
    service, engine = await _service(tmp_path)
    before = _items(("kg.json", _page(0, 1, _fact("Kai", "works_on", "Orion", "2025-06-01"))))
    await service.apply(before, source="mempalace", vault="work")

    respelled = _items(("kg.json", _page(0, 1, _fact("KAI ", "works_on", "orion", "2025-06-01"))))
    again = await service.apply(respelled, source="mempalace", vault="work")
    assert again.already_imported_count == 1

    ended = _items(
        ("kg.json", _page(0, 1, _fact("Kai", "works_on", "Orion", "2025-06-01", "2026-03-01")))
    )
    after = await service.apply(ended, source="mempalace", vault="work")
    assert after.created_count == 1
    capture = await engine.read_note(after.items[0].permalink)
    assert "no longer true. History, not a current fact." in capture.body
    assert capture.frontmatter["import"]["current"] is False


# ------------------------------------------------------------ the vault side


async def test_entity_notes_carry_relations_and_keep_ended_facts_as_history(
    tmp_path: Path,
) -> None:
    service, engine = await _service(tmp_path)
    options = ImportOptions(destination="note")
    report = await service.apply(_load(PAGES), source="mempalace", vault="work", options=options)

    notes = {
        (await engine.read_note(item.permalink)).title: await engine.read_note(item.permalink)
        for item in report.items
    }
    assert set(notes) == {"Kai", "Maya", "Orion", "Vega"}
    parsed = {title: vparse.parse_note(note.text, note.path) for title, note in notes.items()}
    assert all(result.warnings == () for result in parsed.values())
    relations = {(r.type, r.target) for r in parsed["Maya"].relations if not r.implicit}
    assert relations == {
        ("assigned_to", "auth migration"),
        ("completed", "auth migration"),
        ("reports-to", "Kai"),
    }
    # An ended fact is history, never a relation; a version-like name never
    # becomes a link target (format spec §4.1).
    orion_targets = {r.target for r in parsed["Orion"].relations}
    assert orion_targets == {"PostgreSQL"}
    assert "- [history] uses_model gpt-4.1 (2026-01-01 to 2026-07-20T09:00:00Z)" in (
        notes["Orion"].body
    )
    assert "- [fact] uses_model gpt-5.6 (since 2026-07-20T09:00:00Z)" in notes["Orion"].body
    assert "works_on [[Orion]]" not in notes["Kai"].body


async def test_every_written_capture_and_note_parses_without_warnings(tmp_path: Path) -> None:
    for destination in ("capture", "note"):
        service, engine = await _service(tmp_path / destination)
        options = ImportOptions(destination=destination)  # type: ignore[arg-type]
        report = await service.apply(
            _load(PAGES), source="mempalace", vault="work", options=options
        )
        for item in report.items:
            note = await engine.read_note(item.permalink)
            assert vparse.parse_note(note.text, note.path).warnings == (), item.permalink


# ------------------------------------------------------------ reported, not imported


async def test_errors_and_foreign_files_are_reported_with_a_reason(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    rpc_error = json.dumps(
        {"jsonrpc": "2.0", "id": 2, "error": {"code": -32602, "message": "Unknown tool"}}
    )
    tool_error = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "result": {"content": [{"type": "text", "text": '{"error": "entity is empty"}'}]},
        }
    )
    broken_fact = _page(0, 2, _fact("Kai", "knows", "Go"), {"subject": "Kai", "predicate": "x"})
    load = _items(
        ("session.jsonl", f"{rpc_error}\n{tool_error}\n"),
        ("kg.json", broken_fact),
        ("package.json", '{"name": "not-a-graph"}'),
    )

    report = await service.preview(load, source="mempalace", vault="work")

    reasons = {skip.source_path: skip.reason for skip in report.skipped}
    assert reasons["kg.json#1"].startswith("a timeline entry without subject")
    assert reasons["package.json"] == NOT_AN_EXPORT_REASON
    session = [skip.reason for skip in report.skipped if skip.source_path == "session.jsonl"]
    assert session == [
        "the MemPalace server answered with an error: Unknown tool",
        "mempalace_kg_timeline returned an error: entity is empty",
    ]
    assert report.created_count == 1
