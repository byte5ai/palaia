"""OpenClaw import: workspaces, wiki and Knowledge vaults, LanceDB memory, standing intents (#742).

``fixtures/import-openclaw-home/`` is a ``~/.openclaw`` made with OpenClaw
2026.12.8 itself and ``fixtures/import-openclaw-lancedb/`` the output of its
``openclaw ltm list`` (see those folders' READMEs). The cases here cover
what the fixtures cannot hold or show only once: ``AGENTS.md`` files (in
the repository an AI tool would read them as instructions), the CLI's error
output, a renamed Knowledge record, and detection against the neighbours.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from palaia_hub.importers import (
    ImportOptions,
    ImportService,
    LoadResult,
    MappedNote,
    SkippedItem,
    SourceItem,
    detect_source,
    get_source,
    items_from_directory,
    sources,
)
from palaia_hub.importers.openclaw_intents_source import EMPTY_REASON as INTENTS_EMPTY_REASON
from palaia_hub.importers.openclaw_intents_source import (
    GATEWAY_ERROR_REASON,
)
from palaia_hub.importers.openclaw_intents_source import (
    NOT_AN_EXPORT_REASON as INTENTS_NOT_AN_EXPORT_REASON,
)
from palaia_hub.importers.openclaw_lancedb_source import (
    CLI_ERROR_REASON,
    EMPTY_REASON,
    NOT_AN_EXPORT_REASON,
)
from palaia_hub.importers.openclaw_source import (
    NOT_MEMORY_REASON,
    USER_TEMPLATE_REASON,
    WIKI_BRIDGE_REASON,
    WIKI_EMPTY_INBOX_REASON,
    WIKI_INBOX_SCAFFOLD,
    WIKI_INDEX_REASON,
    WIKI_REPORT_REASON,
    WIKI_SKIP_REASONS,
)
from palaia_hub.vault.engine import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
HOME = FIXTURES / "import-openclaw-home" / "source"
LTM = FIXTURES / "import-openclaw-lancedb" / "source"

WIKI_MD = (HOME / "wiki" / "ops" / "WIKI.md").read_text(encoding="utf-8")


def _items(files: dict[str, str]) -> LoadResult:
    return LoadResult(
        items=[
            SourceItem(path=path, content=text.encode(), mtime=None) for path, text in files.items()
        ]
    )


def _map(name: str, files: dict[str, str], **extra: str) -> dict[str, MappedNote | SkippedItem]:
    source = get_source(name)
    items = [item for item in _items(files).items if source.wants(item.path)]
    options = ImportOptions(extra=extra)
    return {entry.source_path: entry for entry in source.map(items, options)}


def _row(memory_id: str, text: str, **fields: object) -> dict[str, object]:
    return {
        "id": memory_id,
        "text": text,
        "importance": 0.7,
        "category": "fact",
        "createdAt": 1797016132037,
        **fields,
    }


async def _service(tmp_path: Path) -> tuple[ImportService, VaultEngine]:
    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    return ImportService(engine_for), engine


# ------------------------------------------------------------ detection


def test_a_whole_openclaw_folder_and_each_vault_alone_are_openclaws() -> None:
    home = items_from_directory(HOME).items
    wiki = [item for item in home if item.path.startswith("wiki/")]
    knowledge = [item for item in home if item.path.startswith("knowledge/")]
    for items in (home, wiki, knowledge):
        assert detect_source(items).name == "openclaw"


def test_ltm_listings_are_detected_and_claimed_by_no_neighbour() -> None:
    items = items_from_directory(LTM).items
    assert detect_source(items).name == "openclaw-lancedb"
    others = [s.detect(items) for key, s in sources().items() if key != "openclaw-lancedb"]
    assert max(others) == 0
    lancedb = get_source("openclaw-lancedb")
    for fixture in sorted(FIXTURES.glob("import-*")):
        if fixture.name == "import-openclaw-lancedb" or not (fixture / "source").is_dir():
            continue
        assert lancedb.detect(items_from_directory(fixture / "source").items) == 0, fixture.name


def test_a_mem0_list_is_not_an_ltm_listing() -> None:
    lancedb = get_source("openclaw-lancedb")
    mem0 = [{"id": "m1", "memory": "x", "created_at": "2026-05-04T10:00:00Z"}]
    assert lancedb.detect(_items({"a.json": json.dumps(mem0)}).items) == 0
    # Extra keys are not what ``ltm list`` prints.
    extra = [_row("m1", "x", agentId="main")]
    assert lancedb.detect(_items({"a.json": json.dumps(extra)}).items) == 0


# ------------------------------------------------------------ workspaces


def test_each_agents_workspace_keeps_its_agent() -> None:
    mapped = _map(
        "openclaw",
        {
            "workspace/SOUL.md": "# Soul\n",
            "workspace/MEMORY.md": "- Main fact.\n",
            "workspace-ops/MEMORY.md": "- Ops fact.\n",
            "workspace-ops/memory/2026-12-11.md": "- Ops day.\n",
        },
    )
    main, ops, day = (
        mapped[p]
        for p in (
            "workspace/MEMORY.md",
            "workspace-ops/MEMORY.md",
            "workspace-ops/memory/2026-12-11.md",
        )
    )
    assert (
        isinstance(main, MappedNote) and isinstance(ops, MappedNote) and isinstance(day, MappedNote)
    )
    assert main.frontmatter["import"]["workspace"] == "workspace"
    assert "agent" not in main.frontmatter["import"]
    assert ops.frontmatter["import"]["agent"] == "ops"
    assert day.frontmatter["import"]["agent"] == "ops"
    assert main.permalink.split("/")[2] != ops.permalink.split("/")[2]


def test_an_unfilled_user_template_is_reported_a_filled_one_imported() -> None:
    template = (HOME / "workspace-ops" / "USER.md").read_text(encoding="utf-8")
    filled = template.replace("- Prefer ...", "- Prefer short answers.")
    mapped = _map("openclaw", {"a/USER.md": template, "b/USER.md": filled})
    assert mapped["a/USER.md"] == SkippedItem("a/USER.md", USER_TEMPLATE_REASON)
    assert isinstance(mapped["b/USER.md"], MappedNote)


def test_a_user_file_with_real_content_below_the_untouched_example_is_imported() -> None:
    template = (HOME / "workspace-ops" / "USER.md").read_text(encoding="utf-8")
    added = template + "\n- Prefer short answers in German.\n"
    crlf = template.replace("\n", "\r\n")
    mapped = _map("openclaw", {"a/USER.md": added, "b/USER.md": "\ufeff" + crlf})
    assert isinstance(mapped["a/USER.md"], MappedNote)
    assert "Prefer short answers in German." in mapped["a/USER.md"].body
    assert mapped["b/USER.md"] == SkippedItem("b/USER.md", USER_TEMPLATE_REASON)


def test_a_personal_user_file_is_a_person_note_of_its_profile() -> None:
    path = "workspace/users/0b7f2c8e/USER.md"
    note = _map("openclaw", {path: "- Prefer tables.\n"})[path]
    assert isinstance(note, MappedNote)
    assert note.frontmatter["type"] == "person"
    assert note.frontmatter["import"]["profile"] == "0b7f2c8e"
    assert note.title == "OpenClaw personal user profile 0b7f2c8e (workspace)"


def test_other_workspace_files_are_left_out() -> None:
    openclaw = get_source("openclaw")
    assert not openclaw.wants("workspace/notes/todo.md")
    assert not openclaw.wants("extensions/memory-lancedb/node_modules/x/memory/README.md")
    mapped = _map("openclaw", {"workspace/sources/draft.md": "# Draft\n"})
    assert mapped["workspace/sources/draft.md"] == SkippedItem(
        "workspace/sources/draft.md", NOT_MEMORY_REASON
    )


# ------------------------------------------------------------ memory-wiki


def test_wiki_generated_files_are_reported_and_pages_imported() -> None:
    bridge = (
        "---\npageType: source\nid: source.bridge.main.memory\nsourceType: memory-bridge\n"
        "---\n\n# MEMORY.md\n"
    )
    entity = "---\npageType: entity\ntitle: Priya Nair\nentityType: person\n---\n\n# Priya Nair\n"
    mapped = _map(
        "openclaw",
        {
            "wiki/main/WIKI.md": WIKI_MD,
            "wiki/main/AGENTS.md": "# Memory Wiki Agent Guide\n",
            "wiki/main/index.md": "# Wiki Index\n",
            "wiki/main/inbox.md": WIKI_INBOX_SCAFFOLD,
            "wiki/main/reports/stale-pages.md": "# Stale Pages\n",
            "wiki/main/entities/index.md": "# Entities\n",
            "wiki/main/entities/priya-nair.md": entity,
            "wiki/main/sources/bridge-main-memory.md": bridge,
        },
    )
    assert mapped["wiki/main/AGENTS.md"] == SkippedItem(
        "wiki/main/AGENTS.md", WIKI_SKIP_REASONS["AGENTS.md"]
    )
    assert mapped["wiki/main/WIKI.md"].reason == WIKI_SKIP_REASONS["WIKI.md"]  # type: ignore[union-attr]
    assert mapped["wiki/main/index.md"].reason == WIKI_INDEX_REASON  # type: ignore[union-attr]
    assert mapped["wiki/main/entities/index.md"].reason == WIKI_INDEX_REASON  # type: ignore[union-attr]
    assert mapped["wiki/main/inbox.md"].reason == WIKI_EMPTY_INBOX_REASON  # type: ignore[union-attr]
    assert mapped["wiki/main/reports/stale-pages.md"].reason == WIKI_REPORT_REASON  # type: ignore[union-attr]
    assert mapped["wiki/main/sources/bridge-main-memory.md"].reason == WIKI_BRIDGE_REASON  # type: ignore[union-attr]
    person = mapped["wiki/main/entities/priya-nair.md"]
    assert isinstance(person, MappedNote)
    assert person.frontmatter["type"] == "person"
    assert person.frontmatter["import"]["wiki_vault"] == "wiki/main"


def test_without_the_wiki_overview_a_wiki_folder_is_no_vault() -> None:
    # An ``AGENTS.md`` next to ``MEMORY.md`` is a workspace's, not a wiki's.
    mapped = _map("openclaw", {"ws/AGENTS.md": "# AGENTS\n", "ws/MEMORY.md": "- x\n"})
    assert mapped["ws/AGENTS.md"].reason == "OpenClaw operating instructions, not memory"  # type: ignore[union-attr]


# ------------------------------------------------------------ Knowledge


def _record(record_id: str, lifecycle: str = "active", kind: str = "claim") -> str:
    return (
        "---\nformat: knowledge-record-v1\n"
        f"id: {record_id}\nrevision: 1\nkind: {kind}\ntitle: Pilot first\n"
        "recorded_at: 2026-09-22T12:00:00Z\nupdated_at: 2026-09-23T08:00:00Z\n"
        f"lifecycle: {lifecycle}\nclaim_kind: decision\n---\nStart with a pilot.\n"
    )


def test_a_knowledge_record_keeps_its_identity_when_renamed() -> None:
    base = "knowledge/stores/v1/vault/private/claims"
    before = _map("openclaw", {f"{base}/pilot.md": _record("c1")})[f"{base}/pilot.md"]
    after = _map("openclaw", {f"{base}/pilot-renamed.md": _record("c1")})[
        f"{base}/pilot-renamed.md"
    ]
    assert isinstance(before, MappedNote) and isinstance(after, MappedNote)
    assert before.identity == after.identity
    assert before.permalink.startswith("imported/openclaw/knowledge/v1/private/claims/pilot-")
    assert before.frontmatter["type"] == "decision"
    assert before.created is not None and before.updated is not None
    assert (before.created.value, before.updated.value) == (
        "2026-09-22T12:00:00Z",
        "2026-09-23T08:00:00Z",
    )


def test_only_active_knowledge_records_are_imported() -> None:
    path = "knowledge/stores/v1/vault/private/claims/old.md"
    skipped = _map("openclaw", {path: _record("c2", lifecycle="withdrawn")})[path]
    assert isinstance(skipped, SkippedItem)
    assert "c2 is withdrawn" in skipped.reason


# ------------------------------------------------------------ LanceDB


async def test_the_file_names_the_agent_and_created_at_is_the_creation_time(
    tmp_path: Path,
) -> None:
    service, engine = await _service(tmp_path)
    load = _items({"ltm/ops.json": json.dumps([_row("u1", "Staging restarts on Sunday.")])})
    report = await service.apply(load, source="openclaw-lancedb", vault="work")
    [item] = report.items
    capture = await engine.read_note(item.permalink)
    provenance = capture.frontmatter["import"]
    assert (provenance["agent"], provenance["source_key"]) == ("ops", "u1")
    assert (provenance["importance"], provenance["category"]) == (0.7, "fact")
    assert capture.frontmatter["created"] == "2026-12-11T19:08:52Z"
    assert capture.frontmatter["tags"] == ["inbox", "fact"]


def test_as_notes_each_agent_has_its_folder_and_the_option_names_the_agent() -> None:
    source = get_source("openclaw-lancedb")
    load = _items({"export.json": json.dumps([_row("u1", "A fact.")])})
    options = ImportOptions(destination="note", extra={"agent": "research"})
    [note] = list(source.map(load.items, options))
    assert isinstance(note, MappedNote)
    assert note.permalink.startswith("imported/openclaw-lancedb/agents/research/a-fact-")


def test_cli_errors_empty_listings_and_other_files_are_reported() -> None:
    error = {"ok": False, "error": {"type": "cli_error", "message": "Select an agent explicitly"}}
    mapped = _map(
        "openclaw-lancedb",
        {"a.json": json.dumps(error), "b.json": "[]", "c.json": '{"memories": []}'},
    )
    assert mapped["a.json"].reason == f"{CLI_ERROR_REASON}: Select an agent explicitly"  # type: ignore[union-attr]
    assert mapped["b.json"].reason == EMPTY_REASON  # type: ignore[union-attr]
    assert mapped["c.json"].reason == NOT_AN_EXPORT_REASON  # type: ignore[union-attr]


async def test_a_memory_in_two_listings_is_imported_once(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    row = json.dumps([_row("u1", "One memory.")])
    report = await service.apply(
        _items({"main.json": row, "copy.json": row}), source="openclaw-lancedb", vault="work"
    )
    assert len(report.items) == 1
    again = await service.apply(
        _items({"renamed.json": row}), source="openclaw-lancedb", vault="work"
    )
    assert [item.outcome for item in again.items] == ["already-imported"]


# ------------------------------------------------------------ standing intents

INTENTS = FIXTURES / "import-openclaw-intents" / "source"


def _answer(*intents: dict[str, object]) -> str:
    listing = {"intents": list(intents)}
    return json.dumps(
        {
            "ok": True,
            "result": {
                "content": [{"type": "text", "text": json.dumps(listing)}],
                "details": listing,
            },
        }
    )


def _intent(intent_id: str, status: str = "armed", **fields: object) -> dict[str, object]:
    return {
        "id": intent_id,
        "description": "Remind me to confirm the rollback owner.",
        "triggerKeywords": ["launch checklist"],
        "scope": "channel",
        "channelScope": "telegram",
        "status": status,
        "expiresAt": 1804798165566,
        "maxFires": 3,
        "fireCount": 0,
        "cooldownSeconds": 86400,
        "createdAt": 1797022165566,
        **fields,
    }


def test_intent_listings_are_detected_and_claimed_by_no_neighbour() -> None:
    items = items_from_directory(INTENTS).items
    assert detect_source(items).name == "openclaw-intents"
    others = [s.detect(items) for key, s in sources().items() if key != "openclaw-intents"]
    assert max(others) == 0
    intents = get_source("openclaw-intents")
    for fixture in sorted(FIXTURES.glob("import-*")):
        if fixture.name == "import-openclaw-intents" or not (fixture / "source").is_dir():
            continue
        assert intents.detect(items_from_directory(fixture / "source").items) == 0, fixture.name


def test_only_intents_that_can_still_fire_are_imported() -> None:
    answer = _answer(
        _intent("i1"),
        _intent("i2", "fired"),
        _intent("i3", "pending"),
        _intent("i4", "done"),
        _intent("i5", "cancelled"),
        _intent("i6", "expired"),
    )
    mapped = list(
        get_source("openclaw-intents").map(_items({"main.json": answer}).items, ImportOptions())
    )
    kept = [entry.identity for entry in mapped if isinstance(entry, MappedNote)]
    skipped = [entry.reason for entry in mapped if isinstance(entry, SkippedItem)]
    assert len(kept) == 3
    assert len(skipped) == 3
    assert all("no longer acts" in reason for reason in skipped)


def test_an_intent_note_says_when_where_and_its_limits() -> None:
    source = get_source("openclaw-intents")
    anywhere = _intent(
        "i1",
        scope="anywhere",
        channelScope=None,
        triggerKeywords=["offsite", "lisbon budget"],
        maxFires=1,
        fireCount=1,
        cooldownSeconds=3600,
    )
    options = ImportOptions(destination="note", extra={"agent": "research"})
    [note] = list(source.map(_items({"x.json": _answer(anywhere)}).items, options))
    assert isinstance(note, MappedNote)
    assert note.permalink.startswith(
        "imported/openclaw-intents/agents/research/remind-me-to-confirm-"
    )
    assert 'When: "offsite"; or "lisbon budget" comes up' in note.body
    assert "Where: anywhere" in note.body
    assert "Limits: fires at most 1 times, 1 so far, cooldown 1 h, expires 2027-03-11" in note.body
    provenance = note.frontmatter["import"]
    assert provenance["triggers"] == ["offsite", "lisbon budget"]
    assert (provenance["agent"], provenance["status"], provenance["scope"]) == (
        "research",
        "armed",
        "anywhere",
    )
    assert note.created is not None and note.created.value == "2026-12-11T20:49:25Z"


def test_the_listing_is_read_from_the_tool_text_when_details_are_missing() -> None:
    listing = json.dumps({"intents": [_intent("i1")]})
    text_only = json.dumps({"ok": True, "result": {"content": [{"type": "text", "text": listing}]}})
    [entry] = list(
        get_source("openclaw-intents").map(_items({"a.json": text_only}).items, ImportOptions())
    )
    assert isinstance(entry, MappedNote)


def test_gateway_errors_and_empty_listings_are_reported() -> None:
    # The Gateway's own answers for an unknown agent and a missing token.
    unknown = (
        '{"ok":false,"error":{"type":"invalid_request","message":"Unknown agent id \\"nobody\\""}}'
    )
    refused = '{"error":{"message":"Unauthorized","type":"unauthorized"}}'
    mapped = _map(
        "openclaw-intents",
        {"a.json": unknown, "b.json": refused, "c.json": _answer(), "d.json": "[]"},
    )
    assert mapped["a.json"].reason == f'{GATEWAY_ERROR_REASON}: Unknown agent id "nobody"'  # type: ignore[union-attr]
    assert mapped["b.json"].reason == f"{GATEWAY_ERROR_REASON}: Unauthorized"  # type: ignore[union-attr]
    assert mapped["c.json"].reason == INTENTS_EMPTY_REASON  # type: ignore[union-attr]
    assert mapped["d.json"].reason == INTENTS_NOT_AN_EXPORT_REASON  # type: ignore[union-attr]


async def test_an_intent_is_imported_once_across_files_and_runs(tmp_path: Path) -> None:
    service, _ = await _service(tmp_path)
    answer = _answer(_intent("i1"))
    report = await service.apply(
        _items({"main.json": answer, "copy.json": answer}), source="openclaw-intents", vault="work"
    )
    assert len(report.items) == 1
    again = await service.apply(
        _items({"renamed.json": answer}), source="openclaw-intents", vault="work"
    )
    assert [item.outcome for item in again.items] == ["already-imported"]


@pytest.mark.parametrize("destination", ["capture", "note"])
def test_an_intent_limited_to_one_sender_keeps_that_limit(destination: str) -> None:
    """rc16 review (#905): an intent that answers only sender 500100 was
    imported as if anyone could set it off."""
    record = _intent("i1", senderScope="500100")
    options = ImportOptions(destination=destination)  # type: ignore[arg-type]
    [note] = list(
        get_source("openclaw-intents").map(_items({"ops.json": _answer(record)}).items, options)
    )
    assert isinstance(note, MappedNote)
    assert "Who: only when sender 500100 writes" in note.body
    assert note.frontmatter["import"]["sender"] == "500100"
    [plain] = list(
        get_source("openclaw-intents").map(
            _items({"ops.json": _answer(_intent("i2"))}).items, options
        )
    )
    assert isinstance(plain, MappedNote) and "Who:" not in plain.body
