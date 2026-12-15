"""OpenViking and Holographic, the last two Hermes memory providers (issue #742).

The golden fixtures (``fixtures/import-openviking``, ``import-holographic``)
pin the output byte for byte; these tests hold what a change could break
without the golden files showing why: an OVPack read as the zip it is (the
zip loader takes its root folder off) and as a whole-user package, a peer's
memories, the fields comment taken off the text, the file URI as identity;
Holographic's ended facts and earlier texts behind their options, the
reported gaps (a cut map, screened facts), contradictions, and the file name
as the owner.
"""

from __future__ import annotations

import copy
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from palaia_hub.importers import (
    ImportOptions,
    ImportService,
    LoadResult,
    MappedNote,
    SourceItem,
    get_source,
    items_from_directory,
    items_from_zip,
)
from palaia_hub.importers.openviking_source import (
    INSTRUCTIONS_REASON,
    NOT_AN_EXPORT_REASON,
    OUTSIDE_REASON,
)
from palaia_hub.vault.engine import VaultEngine
from palaia_hub.vault.links import iter_links

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
OVPACK = FIXTURES / "import-openviking" / "source" / "memories"
MAP = FIXTURES / "import-holographic" / "source" / "alex.json"
EXPORTED = "2026-12-11T19:00:00Z"


def _items(*pairs: tuple[str, str]) -> LoadResult:
    return LoadResult(items=[SourceItem(path=p, content=t.encode(), mtime=None) for p, t in pairs])


async def _service(tmp_path: Path) -> ImportService:
    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    return ImportService(engine_for)


def _mapped(
    name: str, load: LoadResult, options: ImportOptions | None = None
) -> dict[str, MappedNote]:
    """source_key → mapped item, as the source maps ``load``."""
    return {
        out.frontmatter["import"]["source_key"]: out
        for out in get_source(name).map(load.items, options or ImportOptions())
        if isinstance(out, MappedNote)
    }


def _created(report: Any) -> list[str]:
    return [item.permalink for item in report.items if item.outcome == "created"]


def _skipped(report: Any) -> dict[str, str]:
    return {item.source_path: item.reason for item in report.skipped}


# ------------------------------------------------------------- OpenViking


def _manifest(uri: str) -> str:
    return json.dumps({"kind": "openviking.ovpack", "format_version": 3, "root": {"uri": uri}})


def _memory(text: str, **fields: Any) -> str:
    return f"{text}\n\n<!-- MEMORY_FIELDS\n{json.dumps(fields, indent=2)}\n-->\n"


async def test_the_ovpack_zip_imports_as_its_unzipped_folder(tmp_path: Path) -> None:
    ovpack = tmp_path / "alex-memories.ovpack"
    with zipfile.ZipFile(ovpack, "w") as archive:
        for path in sorted(OVPACK.rglob("*")):
            if path.is_file():
                archive.write(path, f"memories/{path.relative_to(OVPACK)}")
    folder = _mapped("openviking", items_from_directory(OVPACK.parent))
    zipped_load = items_from_zip(ovpack)
    assert get_source("openviking").detect(zipped_load.items) == 100
    zipped = _mapped("openviking", zipped_load)
    assert {k: m.permalink for k, m in zipped.items()} == {
        k: m.permalink for k, m in folder.items()
    }
    assert len(zipped) == 5


async def test_a_whole_user_package_brings_only_memories_and_names_peers(tmp_path: Path) -> None:
    load = _items(
        ("_ovpack/manifest.json", _manifest("viking://user/alex")),
        ("files/memories/profile.md", _memory("# alex\n- Lives in Lisbon", version=1)),
        (
            "files/peers/bob/memories/preferences/bob/food.md",
            _memory("Bob is vegetarian.", user="bob", topic="food", memory_type="preferences"),
        ),
        ("files/memories/soul.md", "# Soul\nBe concise."),
        ("files/sessions/s1/messages.md", "user: hello"),
    )
    mapped = _mapped("openviking", load, ImportOptions(destination="note"))
    assert {key: (m.permalink.rsplit("/", 1)[0], m.title) for key, m in mapped.items()} == {
        "viking://user/alex/memories/profile.md": ("imported/openviking/alex", "Profile of alex"),
        "viking://user/alex/peers/bob/memories/preferences/bob/food.md": (
            "imported/openviking/alex/peers/bob/preferences/bob",
            "Preference of bob: food",
        ),
    }
    service = await _service(tmp_path)
    skipped = _skipped(await service.preview(load, source="openviking", vault="work"))
    assert skipped["files/memories/soul.md"] == INSTRUCTIONS_REASON
    assert skipped["files/sessions/s1/messages.md"] == OUTSIDE_REASON


async def test_the_fields_comment_is_no_part_of_the_text(tmp_path: Path) -> None:
    text = _memory("Acme ships on Fridays.", name="Acme", note="a --> b", version=2)
    load = _items(
        ("_ovpack/manifest.json", _manifest("viking://user/alex/memories")),
        ("files/entities/organization/acme.md", text.replace("-->\n", "-->\n", 1)),
    )
    service = await _service(tmp_path)
    report = await service.apply(load, source="openviking", vault="work")
    [permalink] = _created(report)
    note = (tmp_path / "vault" / f"{permalink}.md").read_text(encoding="utf-8")
    assert "MEMORY_FIELDS" not in note
    assert "Acme ships on Fridays." in note
    assert "title: Acme" in note


async def test_a_reexport_with_another_file_name_is_found_again(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    first = await service.apply(
        items_from_directory(OVPACK.parent), source="openviking", vault="work"
    )
    renamed = LoadResult(
        items=[
            SourceItem(
                path=item.path.replace("memories/", "alex-2026-12-12/", 1),
                content=item.content,
                mtime=item.mtime,
            )
            for item in items_from_directory(OVPACK.parent).items
        ]
    )
    again = await service.apply(renamed, source="openviking", vault="work")
    assert len(_created(first)) == 5
    assert [item.outcome for item in again.items] == ["already-imported"] * 5


def _linked_package() -> LoadResult:
    """Memories linking each other as OpenViking writes it: a path relative to
    the linking file, percent-encoded (``%``, ``#``, space, parentheses), or
    the target's ``viking://`` URI when no relative path reaches it."""
    profile = (
        "# alex\n"
        "- Works at [Acme](entities/organization/acme.md)\n"
        "- Moved: [the move](events/2026/03/02/moved_to_lisbon.md#when)\n"
        "- Plans [the big plan](entities/project/big%20plan%20%281%29.md)\n"
        "- Agent: [soul](soul.md), peer [Bob](viking://user/bob/memories/profile.md)\n"
        "- Team: [ops](entities/organization/___.md)\n"
        "- As code: `[Acme](entities/organization/acme.md)`\n"
        "\n"
        "```\n"
        "[Acme](entities/organization/acme.md)\n"
        "```"
    )
    acme = (
        "Acme employs [Alex](../../profile.md); see "
        "[the move](viking://user/alex/memories/events/2026/03/02/moved_to_lisbon.md)."
    )
    move = 'Alex moved and joined [Acme](<../../../../entities/organization/acme.md> "Acme").'
    return _items(
        ("_ovpack/manifest.json", _manifest("viking://user/alex/memories")),
        ("files/profile.md", _memory(profile, memory_type="profile")),
        ("files/entities/organization/acme.md", _memory(acme, name="Acme")),
        ("files/entities/project/big plan (1).md", _memory("The big plan.", name="Big plan")),
        # No name a title can come from but the first line, which holds a link.
        ("files/entities/organization/___.md", _memory("[Acme](acme.md) runs the ops team.")),
        (
            "files/events/2026/03/02/moved_to_lisbon.md",
            _memory(move, event_name="moved_to_lisbon", summary="Alex moved to Lisbon"),
        ),
        ("files/soul.md", "# Soul\nBe concise."),
    )


@pytest.mark.parametrize("destination", ["capture", "note"])
async def test_links_between_memories_point_at_the_imported_items(destination: str) -> None:
    root = "viking://user/alex/memories"
    mapped = _mapped("openviking", _linked_package(), ImportOptions(destination=destination))
    profile, acme, plan, move = (
        mapped[f"{root}/{path}"]
        for path in (
            "profile.md",
            "entities/organization/acme.md",
            "entities/project/big plan (1).md",
            "events/2026/03/02/moved_to_lisbon.md",
        )
    )
    assert f"[[{acme.permalink}|Acme]]" in profile.body
    assert f"[[{move.permalink}#when|the move]]" in profile.body
    assert f"[[{plan.permalink}|the big plan]]" in profile.body
    assert f"[[{profile.permalink}|Alex]]" in acme.body
    assert f"[[{move.permalink}|the move]]" in acme.body
    assert f"[[{acme.permalink}|Acme]]" in move.body
    # Not imported (the agent's instructions, another user): as written.
    assert "[soul](soul.md)" in profile.body
    assert "[Bob](viking://user/bob/memories/profile.md)" in profile.body
    # Code is never touched.
    assert "`[Acme](entities/organization/acme.md)`" in profile.body
    assert "\n[Acme](entities/organization/acme.md)\n" in profile.body.replace("\n  ", "\n")


async def test_links_tell_memories_apart_that_differ_only_in_case() -> None:
    """``entities/ACME.md`` and ``entities/acme.md`` are two memories with
    two permalinks; each link reaches the one it names (#913)."""
    root = "viking://user/alex/memories"
    load = _items(
        ("_ovpack/manifest.json", _manifest(root)),
        ("files/entities/ACME.md", _memory("The ACME brand.", name="ACME")),
        ("files/entities/acme.md", _memory("Acme the company.", name="Acme")),
        (
            "files/profile.md",
            _memory(
                "Works at [Acme](entities/acme.md), likes [ACME](entities/ACME.md), "
                f"knows [the brand]({root}/entities/ACME.md).",
                memory_type="profile",
            ),
        ),
    )
    mapped = _mapped("openviking", load)
    upper, lower, profile = (
        mapped[f"{root}/{path}"] for path in ("entities/ACME.md", "entities/acme.md", "profile.md")
    )
    assert upper.permalink != lower.permalink
    assert f"[[{lower.permalink}|Acme]]" in profile.body
    assert f"[[{upper.permalink}|ACME]]" in profile.body
    assert f"[[{upper.permalink}|the brand]]" in profile.body


async def test_a_link_in_an_indented_code_block_stays_as_written() -> None:
    """OpenViking writes CommonMark: a line indented four spaces after a blank
    line is code, so a link there is an example (#913). The same indent
    continuing a paragraph is text."""
    root = "viking://user/alex/memories"
    text = (
        "Intro\n\n    [Acme](entities/acme.md)\n\n"
        "Text that goes on\n    [Acme](entities/acme.md) here"
    )
    load = _items(
        ("_ovpack/manifest.json", _manifest(root)),
        ("files/entities/acme.md", _memory("Acme the company.", name="Acme")),
        ("files/profile.md", _memory(text, memory_type="profile")),
    )
    mapped = _mapped("openviking", load, ImportOptions(destination="note"))
    acme, profile = (mapped[f"{root}/{path}"] for path in ("entities/acme.md", "profile.md"))
    assert "\n    [Acme](entities/acme.md)\n" in profile.body
    assert f"    [[{acme.permalink}|Acme]] here" in profile.body


async def test_imported_links_resolve_in_the_vault(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    report = await service.apply(_linked_package(), source="openviking", vault="work")
    created = set(_created(report))
    assert len(created) == 5
    targets = {
        link.target
        for permalink in created
        for link in iter_links((tmp_path / "vault" / f"{permalink}.md").read_text("utf-8"))
    }
    assert targets and targets <= created


async def test_files_without_a_manifest_are_no_ovpack() -> None:
    load = _items(("files/profile.md", _memory("# alex", version=1)))
    openviking = get_source("openviking")
    assert openviking.detect(load.items) == 0
    reasons = {
        s.reason for s in openviking.map(load.items, ImportOptions()) if hasattr(s, "reason")
    }
    assert reasons == {NOT_AN_EXPORT_REASON}


# ------------------------------------------------------------ Holographic


def _map() -> dict[str, Any]:
    return dict(json.loads(MAP.read_text(encoding="utf-8")))


def _map_items(document: dict[str, Any], path: str = "alex.json") -> LoadResult:
    return _items((path, json.dumps(document)))


async def test_ended_facts_and_earlier_texts_come_only_when_asked(tmp_path: Path) -> None:
    service = await _service(tmp_path)
    load = items_from_directory(MAP.parent)
    default = await service.preview(
        load, source="holographic", vault="work", options=ImportOptions(exported_at=EXPORTED)
    )
    assert {"alex.json#alex/3", "alex.json#alex/1/v1"} <= _skipped(default).keys()
    asked = _mapped(
        "holographic",
        load,
        ImportOptions(exported_at=EXPORTED, extra={"expired": "include", "superseded": "include"}),
    )
    assert {"alex/3", "alex/1/v1"} <= asked.keys()
    assert len(asked) == len(_created(default)) + 2
    assert "it held until 2026-03-01" in asked["alex/1/v1"].body


async def test_a_fact_that_ends_after_the_export_still_comes() -> None:
    document = _map()
    ended = next(fact for fact in document["FACTS"] if fact["status"] == "ended")
    ended["to"] = "2027-01-01"
    mapped = _mapped("holographic", _map_items(document), ImportOptions(exported_at=EXPORTED))
    assert f"alex/{ended['id']}" in mapped


async def test_a_cut_map_and_screened_facts_are_reported(tmp_path: Path) -> None:
    document = copy.deepcopy(_map())
    document["SNAP"]["limits"]["facts"] = {"max": 1000, "total": 1500, "shown": 1000}
    document["HIDDEN"] = [{"id": 9, "d": "2026-12-10", "why": "credential", "status": "current"}]
    service = await _service(tmp_path)
    skipped = _skipped(
        await service.preview(_map_items(document), source="holographic", vault="work")
    )
    assert "--max-facts 0" in skipped["alex.json#limits"]
    assert "1000 of the store's 1500" in skipped["alex.json#limits"]
    assert "(a credential)" in skipped["alex.json#9"]
    assert "1 forgotten fact" in skipped["alex.json#forgotten"]


async def test_a_contradiction_is_named_on_both_facts() -> None:
    document = _map()
    document["CONFLICTS"] = [{"id": "C1", "a": 1, "b": 2, "score": 0.5}]
    mapped = _mapped("holographic", _map_items(document))
    assert "contradiction with fact #2" in mapped["alex/1"].body
    assert "contradiction with fact #1" in mapped["alex/2"].body


async def test_the_file_name_is_the_owner(tmp_path: Path) -> None:
    """Every profile's store is memory_store.db: the file name keeps them apart."""
    service = await _service(tmp_path)
    text = MAP.read_text(encoding="utf-8")
    both = _items(("alex.json", text), ("work.json", text))
    assert {"alex/1", "work/1"} <= _mapped("holographic", both).keys()
    await service.apply(both, source="holographic", vault="work")
    again = await service.apply(_items(("alex.json", text)), source="holographic", vault="work")
    assert {item.outcome for item in again.items} == {"already-imported"}


async def test_the_map_is_told_apart_from_other_json_exports() -> None:
    holographic = get_source("holographic")
    assert holographic.detect(items_from_directory(MAP.parent).items) == 100
    for other in ("import-mem0", "import-hindsight", "import-zep", "import-supermemory"):
        assert holographic.detect(items_from_directory(FIXTURES / other / "source").items) == 0


async def test_a_map_sent_without_a_date_judges_ended_facts_by_its_own_date() -> None:
    """rc16 review (#906): without --exported-at or a file time, the fact
    that ended on 2026-04-01 came in; the map says it was made in December."""
    mapped = _mapped("holographic", _map_items(_map()))
    assert "alex/3" not in mapped and "alex/1" in mapped


@pytest.mark.parametrize("key", ["SNAP", "TOMBS", "HIDDEN", "ENT", "CONFLICTS"])
async def test_a_damaged_map_is_reported_not_a_crash(key: str) -> None:
    """rc16 review (#906): ``"SNAP": 1`` was detected and then crashed the import."""
    document = _map()
    document[key] = 1
    out = list(get_source("holographic").map(_map_items(document).items, ImportOptions()))
    assert [(o.source_path, type(o).__name__) for o in out] == [("alex.json", "SkippedItem")]
    assert f"whose {key!r} is not" in out[0].reason  # type: ignore[union-attr]


async def test_a_fact_with_damaged_lists_still_comes() -> None:
    document = _map()
    fact = document["FACTS"][0]
    fact.update(ents=5, versions=5, mergedFrom=5)
    assert f"alex/{fact['id']}" in _mapped("holographic", _map_items(document))
