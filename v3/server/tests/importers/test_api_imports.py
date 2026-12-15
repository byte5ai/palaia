"""Memory services and graph databases read through their APIs (issue #742).

Zep, Graphiti, Supermemory, Honcho and Hindsight share one mapping
(``importers/api_export.py``, graphs ``importers/graph_export.py``); Letta
agent files have their own. The golden fixtures (``fixtures/import-zep``,
``import-graphiti``, ``import-graphiti-notes``, ``import-supermemory``,
``import-honcho``, ``import-hindsight``, ``import-letta-af``) pin the output
byte for byte; these tests hold the rules a change could break without the
golden files showing why: what is skipped as superseded or expired and how
the options bring it back, the validity boundary, where an owner comes from,
episodes, a re-export of a Letta agent with new block ids, and files that
are no export.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.importers import (
    ImportOptions,
    ImportService,
    LoadResult,
    SourceItem,
    get_source,
    items_from_directory,
)
from palaia_hub.importers.api_export import load_json
from palaia_hub.vault.engine import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
EXPORTED = "2026-12-11T19:00:00Z"


def _items(*pairs: tuple[str, str], mtime: datetime | None = None) -> LoadResult:
    return LoadResult(
        items=[SourceItem(path=path, content=text.encode(), mtime=mtime) for path, text in pairs]
    )


def _fixture(name: str) -> LoadResult:
    return items_from_directory(FIXTURES / name / "source")


async def _service(tmp_path: Path) -> ImportService:
    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    return ImportService(engine_for)


def _keys(report: Any) -> set[str]:
    return {item.source_path for item in report.items if item.outcome == "created"}


def _skipped(report: Any) -> dict[str, str]:
    return {item.source_path: item.reason for item in report.skipped}


def _zep(*edges: dict[str, Any], **parts: Any) -> str:
    return json.dumps({"zep_export": 1, "user_id": "alex", "edges": list(edges), **parts})


def _edge(uuid: str, fact: str, **fields: Any) -> dict[str, Any]:
    return {"uuid": uuid, "fact": fact, "created_at": "2026-03-02T09:00:12Z", **fields}


# ------------------------------------------------------------ graphs


async def test_a_replaced_or_ended_fact_comes_only_when_asked(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    load = _fixture("import-zep")
    default = await service.preview(
        load, source="zep", vault="work", options=ImportOptions(exported_at=EXPORTED)
    )
    reasons = _skipped(default)
    replaced = "alex.json#e7a1c3d5-0002-4b2a-9c8d-7e6f5a4b3c22"
    ended = "alex.json#e7a1c3d5-0003-4b2a-9c8d-7e6f5a4b3c23"
    assert "superseded=include" in reasons[replaced]
    assert "expired=include" in reasons[ended]

    both = ImportOptions(
        exported_at=EXPORTED, extra={"superseded": "include", "expired": "include"}
    )
    asked = await service.preview(load, source="zep", vault="work", options=both)
    assert replaced not in _skipped(asked)
    assert ended not in _skipped(asked)
    assert len(asked.items) == len(default.items) + 2


async def test_a_fact_still_holds_on_the_day_its_validity_ends(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    load = _items(
        ("alex.json", _zep(_edge("e1", "Alex has a trial.", invalid_at="2026-04-01T00:00:00Z")))
    )
    on_the_day = await service.preview(
        load, source="zep", vault="work", options=ImportOptions(exported_at="2026-04-01")
    )
    day_after = await service.preview(
        load, source="zep", vault="work", options=ImportOptions(exported_at="2026-04-02")
    )
    assert [i.outcome for i in on_the_day.items] == ["created"]
    assert day_after.items == [] and "e1" in next(iter(_skipped(day_after)))


async def test_without_an_export_date_the_files_time_is_the_export_day(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    edge = _edge("e1", "Alex has a trial.", invalid_at="2026-04-01T00:00:00Z")
    early = _items(("a.json", _zep(edge)), mtime=datetime(2026, 3, 20, tzinfo=UTC))
    late = _items(("a.json", _zep(edge)), mtime=datetime(2026, 6, 1, tzinfo=UTC))
    assert len((await service.preview(early, source="zep", vault="work")).items) == 1
    assert (await service.preview(late, source="zep", vault="work")).items == []


async def test_without_any_export_day_a_record_with_an_end_is_not_taken_as_current(
    tmp_path: Path,
) -> None:
    """rc16 review (#905): with no export date and no file time, a fact that
    ended in 2020 was imported as if it still held."""
    service = await _service(tmp_path)
    edge = _edge("e1", "Alex has a trial.", invalid_at="2020-01-01T00:00:00Z")
    load = _items(("a.json", _zep(edge, _edge("e2", "Alex likes tea."))))
    report = await service.preview(load, source="zep", vault="work")
    assert len(report.items) == 1
    reason = _skipped(report)["a.json#e1"]
    assert "the day of the export is unknown" in reason and "--exported-at" in reason
    asked = await service.preview(
        load, source="zep", vault="work", options=ImportOptions(extra={"expired": "include"})
    )
    assert len(asked.items) == 2
    dated = await service.preview(
        load, source="zep", vault="work", options=ImportOptions(exported_at="2019-06-01")
    )
    assert len(dated.items) == 2


async def test_honcho_is_detected_with_a_null_entry_before_its_conclusions() -> None:
    """Issue #929: detection read ``level`` of every entry and crashed on ``null``."""
    path = FIXTURES / "import-honcho" / "source" / "hermes" / "conclusions-001.json"
    document = json.loads(path.read_text())
    document["items"].insert(0, None)
    load = _items(("hermes/conclusions-001.json", json.dumps(document)))
    assert get_source("honcho").detect(load.items) == 100


async def test_an_unknown_option_value_is_reported_and_the_default_kept(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    options = ImportOptions(exported_at=EXPORTED, extra={"superseded": "yes", "episodes": "all"})
    report = await service.preview(
        _fixture("import-zep"), source="zep", vault="work", options=options
    )
    reasons = _skipped(report)
    assert "unknown value 'yes'" in reasons["--option superseded"]
    assert "unknown value 'all'" in reasons["--option episodes"]
    assert "superseded=include" in reasons["alex.json#e7a1c3d5-0002-4b2a-9c8d-7e6f5a4b3c22"]
    assert "episodes=include" in reasons["alex.json#episodes"]


async def test_episodes_come_as_notes_even_when_facts_go_to_the_inbox(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    options = ImportOptions(exported_at=EXPORTED, extra={"episodes": "include"})
    report = await service.apply(
        _fixture("import-graphiti"), source="graphiti", vault="work", options=options
    )
    destinations = {item.permalink.split("/")[0] for item in report.items}
    assert destinations == {"inbox", "imported"}
    episode = next(item for item in report.items if item.permalink.startswith("imported/"))
    assert episode.permalink.startswith("imported/graphiti/alex/episodes/")


async def test_a_graphiti_fact_names_its_ends_from_the_files_nodes(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    options = ImportOptions(exported_at=EXPORTED, destination="note")
    report = await service.apply(
        _fixture("import-graphiti"), source="graphiti", vault="work", options=options
    )
    works = next(item for item in report.items if "works-at-acme" in item.permalink)
    text = (tmp_path / "vault" / f"{works.permalink}.md").read_text(encoding="utf-8")
    assert "Alex → WORKS_AT → Acme" in text
    assert "Holds from 2026-03-01T00:00:00Z on." in text


async def test_a_graph_file_without_the_scripts_marker_is_no_export(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    plain = json.dumps({"edges": [_edge("e1", "Alex works at Acme.")]})
    load = _items(("edges.json", plain))
    assert get_source("zep").detect(load.items) == 0
    assert get_source("graphiti").detect(load.items) == 0
    report = await service.preview(load, source="zep", vault="work")
    assert "not a Zep export" in _skipped(report)["edges.json"]


# ------------------------------------------------------------ Supermemory


async def test_supermemory_older_versions_and_forgotten_memories_need_the_options(
    tmp_path: Path,
) -> None:
    service = await _service(tmp_path)
    load = _fixture("import-supermemory")
    default = await service.preview(load, source="supermemory", vault="work")
    older = "user_alex-001.json#mem_3Fd8sK1mQw5Yb2Nc"
    forgotten = "user_alex-001.json#mem_1Bn6vC3xZq8As4Df"
    assert older in _skipped(default) and forgotten in _skipped(default)

    options = ImportOptions(
        extra={"superseded": "include", "expired": "include"}, destination="note"
    )
    asked = await service.apply(load, source="supermemory", vault="work", options=options)
    assert older not in _skipped(asked) and forgotten not in _skipped(asked)
    folder = tmp_path / "vault" / "imported" / "supermemory" / "user-alex"
    texts = "\n".join(path.read_text(encoding="utf-8") for path in folder.glob("*.md"))
    assert "Supermemory forgot this memory or it expired." in texts
    assert "Supermemory keeps a newer version of this memory" in texts
    assert "Supermemory inferred this memory; it was not stated." in texts


async def test_a_mem0_listing_is_no_supermemory_page() -> None:
    mem0 = items_from_directory(FIXTURES / "import-mem0" / "source").items
    assert get_source("supermemory").detect(mem0) == 0


# ------------------------------------------------------------ Honcho, Hindsight


async def test_honcho_files_conclusions_under_the_observed_peer(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    options = ImportOptions(destination="note")
    report = await service.apply(
        _fixture("import-honcho"), source="honcho", vault="work", options=options
    )
    assert {item.permalink.rsplit("/", 1)[0] for item in report.items} == {
        "imported/honcho/hermes/alex"
    }
    assert len(report.items) == 4


async def test_the_hindsight_bank_comes_from_the_folder(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    page = (FIXTURES / "import-hindsight" / "source" / "hermes" / "memories-0.json").read_text()
    in_folder = await service.preview(
        _items(("work-bank/memories-0.json", page)),
        source="hindsight",
        vault="work",
        options=ImportOptions(destination="note"),
    )
    assert all(i.permalink.startswith("imported/hindsight/work-bank/") for i in in_folder.items)
    loose = await service.preview(
        _items(("memories-0.json", page)), source="hindsight", vault="work"
    )
    assert loose.items  # still imported, the owner just unnamed


async def test_an_invalidated_hindsight_memory_needs_superseded_include(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    load = _fixture("import-hindsight")
    key = "hermes/memories-0.json#6f1d2c3b-0003-4a7e-9b8c-1d2e3f4a5b03"
    default = await service.preview(load, source="hindsight", vault="work")
    assert "contradicted by a newer memory" in _skipped(default)[key]
    asked = await service.preview(
        load,
        source="hindsight",
        vault="work",
        options=ImportOptions(extra={"superseded": "include"}),
    )
    assert key not in _skipped(asked)


# ------------------------------------------------------------ Letta agent files


def _renumbered(text: str) -> str:
    """The agent file as a later export writes it: other block ids."""
    document = load_json(SourceItem(path="a.af", content=text.encode(), mtime=None))
    assert isinstance(document, dict)
    mapping = {block["id"]: f"block-{9 - n}" for n, block in enumerate(document["blocks"])}
    for block in document["blocks"]:
        block["id"] = mapping[block["id"]]
    for agent in document["agents"]:
        agent["block_ids"] = [mapping[i] for i in agent["block_ids"]]
    return json.dumps(document)


async def test_a_reexported_agent_is_found_again_despite_new_block_ids(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    original = (FIXTURES / "import-letta-af" / "source" / "customer_service.af").read_text()
    first = await service.apply(
        _items(("customer_service.af", original)), source="letta-af", vault="work"
    )
    assert [item.outcome for item in first.items] == ["created", "created"]
    again = await service.apply(
        _items(("customer_service.af", _renumbered(original))), source="letta-af", vault="work"
    )
    assert [item.outcome for item in again.items] == ["already-imported", "already-imported"]


async def test_a_twice_serialized_agent_file_is_read_through() -> None:
    raw = (FIXTURES / "import-letta-af" / "source" / "customer_service.af").read_text()
    assert isinstance(json.loads(raw), str), "the fixture is the real, twice-serialized file"
    letta = get_source("letta-af")
    assert letta.detect(_items(("customer_service.af", raw)).items) == 100
    assert letta.detect(_items(("customer_service.json", raw)).items) < 100


async def test_letta_blocks_can_go_to_the_inbox(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    report = await service.preview(
        _fixture("import-letta-af"),
        source="letta-af",
        vault="work",
        options=ImportOptions(destination="capture"),
    )
    assert report.items and all(i.permalink.startswith("inbox/letta-af-") for i in report.items)


# ------------------------------------------------------------ damaged exports


async def test_a_record_that_is_no_record_is_reported_by_its_place(tmp_path: Path) -> None:
    """rc16 review (#905): an edge without uuid, a fact that is no text and a
    Supermemory entry that is no object were dropped without a word."""
    service = await _service(tmp_path)
    graph = _zep(
        _edge("e1", "Alex likes tea."),
        {"fact": "No uuid."},
        _edge("e3", 42),  # type: ignore[arg-type]
        observations=5,
    )
    report = await service.preview(
        _items(("alex.json", graph)),
        source="zep",
        vault="work",
        options=ImportOptions(exported_at=EXPORTED),
    )
    reasons = _skipped(report)
    assert "not a Zep record" in reasons["alex.json#edges/1"]
    assert "not a Zep record" in reasons["alex.json#observations"]
    assert "has no text" in reasons["alex.json#e3"]
    assert len(report.items) == 1

    page = json.loads(
        next((FIXTURES / "import-supermemory" / "source").rglob("*.json")).read_text()
    )
    page["memories"].insert(0, 123)
    report = await service.preview(
        _items(("page.json", json.dumps(page))), source="supermemory", vault="work"
    )
    assert "not a Supermemory memory" in _skipped(report)["page.json#0"]


@pytest.mark.parametrize("source", ["zep", "letta-af", "openclaw-intents", "honcho"])
async def test_json_nested_too_deep_is_reported_not_a_crash(tmp_path: Path, source: str) -> None:
    """rc16 review (#905): a 20 kB array nested 10,000 levels ended the import
    with a RecursionError."""
    service = await _service(tmp_path)
    deep = "[" * 10_000 + "]" * 10_000
    shallow_enough = json.dumps({"x": json.loads("[" * 300 + "]" * 300)})
    report = await service.preview(
        _items(("deep.json", deep), ("deep2.json", shallow_enough)), source=source, vault="work"
    )
    assert set(_skipped(report)) >= {"deep.json", "deep2.json"}


async def test_a_letta_field_of_the_wrong_type_is_read_as_absent() -> None:
    """rc16 review (#905): ``block_ids: 42`` raised a TypeError."""
    raw = json.loads((FIXTURES / "import-letta-af" / "source" / "customer_service.af").read_text())
    raw = json.loads(raw) if isinstance(raw, str) else raw  # written twice serialized
    for agent in raw["agents"]:
        agent.update(block_ids=42, memory_blocks=7, messages=3)
    out = list(get_source("letta-af").map(_items(("a.af", json.dumps(raw))).items, ImportOptions()))
    assert out  # the blocks come as shared blocks; nothing raised
