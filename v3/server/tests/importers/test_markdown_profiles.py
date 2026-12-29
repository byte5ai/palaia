"""Markdown source profiles (#740): detection, links, entries, destinations.

The golden fixtures (``test_golden.py``) pin every profile's full output.
These tests pin what one fixture per profile cannot show on its own:

- auto-detection picks the right profile for each fixture, also when a folder
  looks like two tools (a basic-memory vault opened in Obsidian, a Logseq
  graph with ``.obsidian/``, an OpenClaw workspace next to a ``CLAUDE.md``),
  and asks instead of picking when two tools match equally;
- links between imported notes resolve in the vault after the import;
- each dialect's edge cases (Hermes entry delimiter, Foam link definitions,
  code that looks like a link, notes of the same name in two folders);
- ``--as`` decides where items land, also against a profile's default;
- the folder and the zip transport (CLI and hub upload) give the same notes.
"""

from __future__ import annotations

import dataclasses
import io
import re
import unicodedata
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

from palaia_hub.cli import main
from palaia_hub.importers import (
    CLI_LIMITS,
    AmbiguousSourceError,
    ImportOptions,
    ImportReport,
    ImportService,
    LoadResult,
    SourceItem,
    get_source,
    items_from_batch,
    items_from_directory,
    items_from_zip,
)
from palaia_hub.importers.compose import content_digest, identity_digest
from palaia_hub.importers.foam_source import strip_link_definitions
from palaia_hub.importers.hermes_source import split_entries
from palaia_hub.importers.items import make_item
from palaia_hub.importers.markdown import MALFORMED_REASON, LinkIndex, rewrite_links
from palaia_hub.importers.models import Destination, MappedNote, SkippedItem
from palaia_hub.importers.reasons import reason_kind
from palaia_hub.importers.registry import HIDDEN_FOLDER_REASON, LEFT_OUT_REASON, detect_source
from palaia_hub.vault.engine import VaultEngine
from palaia_hub.vault.errors import NoteNotFoundError

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
PROFILES = (
    "claude-code",
    "codex",
    "gemini-cli",
    "cline",
    "cursor",
    "openclaw",
    "hermes",
    "letta",
    "mempalace-export",
    "obsidian",
    "logseq",
    "foam",
    "dendron",
    "joplin",
    "markdown",
)
PINNED = datetime(2026, 1, 1, tzinfo=UTC)


def _items(files: dict[str, str]) -> list[SourceItem]:
    items = [
        make_item(path, text.encode(), PINNED, limits=CLI_LIMITS) for path, text in files.items()
    ]
    assert all(isinstance(item, SourceItem) for item in items)
    return [item for item in items if isinstance(item, SourceItem)]


def _fixture_files(name: str) -> dict[str, str]:
    root = FIXTURES / f"import-{name}" / "source"
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.suffix != ".png"
    }


# ------------------------------------------------------------- detection


@pytest.mark.parametrize("name", PROFILES)
def test_auto_detection_picks_the_profile_of_each_fixture(name: str) -> None:
    load = items_from_directory(FIXTURES / f"import-{name}" / "source")
    assert detect_source(load.items).name == name


OBSIDIAN_CONFIG = {".obsidian/app.json": "{}\n"}
NOTES = {"notes/a.md": "# A\n", "notes/b.md": "B\n"}
#: basic-memory writes a permalink into every note it creates.
BM_NOTES = {
    "notes/a.md": "---\ntitle: A\npermalink: notes/a\n---\nA\n",
    "notes/b.md": "---\ntitle: B\npermalink: notes/b\n---\nB\n",
    "notes/c.md": "---\ntitle: C\npermalink: notes/c\n---\nC\n",
}


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        # A basic-memory vault is often opened in Obsidian: its permalinks win.
        pytest.param(
            {**_fixture_files("basic-memory"), **OBSIDIAN_CONFIG},
            "basic-memory",
            id="basic-memory-vault-in-obsidian",
        ),
        pytest.param(
            {
                **OBSIDIAN_CONFIG,
                "a.md": "---\npermalink: a\n---\nA\n",
                "b.md": "B\n",
                "c.md": "C\n",
            },
            "obsidian",
            id="obsidian-vault-with-a-few-permalinks",
        ),
        pytest.param(
            {
                **OBSIDIAN_CONFIG,
                "logseq/config.edn": "{:meta/version 1}\n",
                "pages/a.md": "- a\n",
            },
            "logseq",
            id="logseq-graph-in-obsidian",
        ),
        pytest.param(
            {**OBSIDIAN_CONFIG, ".foam/templates/new.md": "# x\n", "a.md": "a\n"},
            "foam",
            id="foam-workspace-in-obsidian",
        ),
        pytest.param(
            {**OBSIDIAN_CONFIG, "dendron.yml": "version: 5\n", "vault/a.b.md": "a\n"},
            "dendron",
            id="dendron-vault-in-obsidian",
        ),
        pytest.param(
            {**OBSIDIAN_CONFIG, **_fixture_files("joplin")},
            "obsidian",
            id="joplin-export-in-obsidian",
        ),
        pytest.param(
            {**OBSIDIAN_CONFIG, **_fixture_files("notion")},
            "notion",
            id="notion-export-in-obsidian",
        ),
        pytest.param(
            {**_fixture_files("openclaw"), "CLAUDE.md": "# Instructions\n"},
            "openclaw",
            id="openclaw-workspace-with-claude-md",
        ),
        pytest.param(
            {"memories/MEMORY.md": "One fact.\n", "memories/USER.md": "The user.\n"},
            "hermes",
            id="hermes-memories-without-a-delimiter",
        ),
        pytest.param(
            {
                "memory/MEMORY.md": "- [Role](role.md)\n",
                "memory/role.md": (
                    "---\nname: Role\ndescription: d\nmetadata:\n  type: user\n---\nx\n"
                ),
            },
            "claude-code",
            id="claude-memory-with-name-and-description",
        ),
        pytest.param(
            {
                "MEMORY.md": "# Memory\n",
                "human.md": "---\nname: human\ndescription: d\n---\nx\n",
            },
            "letta",
            id="letta-memory-next-to-claude-shape",
        ),
        pytest.param({"notes/a.md": "# A\n", "notes/b.md": "b\n"}, "markdown", id="plain-folder"),
        pytest.param(
            {
                "MEMORY.md": "- [Role](role.md)\n",
                "role.md": "---\nname: Role\ndescription: d\nmetadata:\n  type: user\n---\nx\n",
            },
            "claude-code",
            id="claude-memory-folder-as-the-import-root",
        ),
        # Note apps type their notes too (`type: project`, `reference`):
        # without Claude's MEMORY.md index next to it, a typed note is the
        # vault's, and the vault imports whole.
        pytest.param(
            {**OBSIDIAN_CONFIG, **NOTES, "Orion.md": "---\ntype: project\n---\nOrion\n"},
            "obsidian",
            id="obsidian-vault-with-a-project-note",
        ),
        pytest.param(
            {**BM_NOTES, "Orion.md": "---\ntype: project\npermalink: orion\n---\nOrion\n"},
            "basic-memory",
            id="basic-memory-vault-with-a-project-note",
        ),
        pytest.param(
            {**NOTES, "Orion.md": "---\ntype: reference\n---\nOrion\n"},
            "markdown",
            id="plain-folder-with-a-reference-note",
        ),
        pytest.param(
            {**OBSIDIAN_CONFIG, **NOTES, "memory/orion.md": "---\ntype: project\n---\nx\n"},
            "obsidian",
            id="obsidian-vault-with-a-typed-note-in-memory",
        ),
        # A notes vault that also holds an AI tool's project file (Claude
        # Code or Gemini CLI run in the vault, a note named like a Cline
        # core file) is still the vault.
        pytest.param(
            {**OBSIDIAN_CONFIG, **NOTES, "CLAUDE.md": "# Instructions\n"},
            "obsidian",
            id="obsidian-vault-with-claude-md",
        ),
        pytest.param(
            {**BM_NOTES, "CLAUDE.md": "# Instructions\n"},
            "basic-memory",
            id="basic-memory-vault-with-claude-md",
        ),
        pytest.param(
            {**OBSIDIAN_CONFIG, **NOTES, "GEMINI.md": "# Instructions\n"},
            "obsidian",
            id="obsidian-vault-with-gemini-md",
        ),
        pytest.param(
            {**OBSIDIAN_CONFIG, **NOTES, "progress.md": "# Progress\n"},
            "obsidian",
            id="obsidian-vault-with-a-progress-note",
        ),
    ],
)
def test_auto_detection_tells_neighbouring_tools_apart(
    files: dict[str, str], expected: str
) -> None:
    assert detect_source(_items(files)).name == expected


@pytest.mark.parametrize(
    "files",
    [
        pytest.param(
            {"CLAUDE.md": "# Claude\n", "GEMINI.md": "# Gemini\n", "src/app.ts": "x\n"},
            id="claude-md-and-gemini-md",
        ),
        # Claude's projects/<p>/ and Gemini's tmp/<p>/ both hold memory/MEMORY.md.
        pytest.param({"memory/MEMORY.md": "- a fact\n"}, id="a-bare-memory-index"),
    ],
)
def test_files_two_ai_tools_write_ask_which_one(files: dict[str, str]) -> None:
    with pytest.raises(AmbiguousSourceError) as caught:
        detect_source(_items(files))
    assert {source.name for source in caught.value.candidates} == {"claude-code", "gemini-cli"}


TYPED_MEMORY = {
    "MEMORY.md": "- [Orion](Orion.md)\n",
    "Orion.md": "---\ntype: project\n---\nOrion\n",
}
GEMINI_MEMORIES = {
    "GEMINI.md": "# Project\n\n## Gemini Added Memories\n- Deploys run on Fridays.\n",
}


@pytest.mark.parametrize(
    ("files", "tool"),
    [
        # Claude Code's index with a typed memory file, Gemini CLI's saved
        # memories: each scores above Obsidian, but reads only its own files.
        pytest.param(
            {**OBSIDIAN_CONFIG, **TYPED_MEMORY, "notes/a.md": "# A\n"},
            "claude-code",
            id="claude-memory-index-in-an-obsidian-vault",
        ),
        pytest.param(
            {**OBSIDIAN_CONFIG, **NOTES, **GEMINI_MEMORIES},
            "gemini-cli",
            id="gemini-saved-memories-in-an-obsidian-vault",
        ),
    ],
)
def test_a_vault_that_also_holds_an_ai_tools_memory_asks_which_one(
    files: dict[str, str], tool: str
) -> None:
    # Taking the AI tool would leave the vault's other notes out.
    with pytest.raises(AmbiguousSourceError) as caught:
        detect_source(_items(files))
    assert [source.name for source in caught.value.candidates] == [tool, "obsidian"]
    assert "the vault's notes would be left out" in str(caught.value)


def test_a_memory_folder_opened_in_obsidian_is_the_ai_tools() -> None:
    # Every note is a file the AI tool reads: nothing of the vault is left out.
    assert detect_source(_items({**OBSIDIAN_CONFIG, **TYPED_MEMORY})).name == "claude-code"


async def test_files_the_source_does_not_read_are_listed_in_the_report(tmp_path: Path) -> None:
    engine = VaultEngine(tmp_path / "vault", "t")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    load = LoadResult()
    load.items.extend(
        _items(
            {
                **OBSIDIAN_CONFIG,
                ".obsidian/workspace.json": "{}\n",
                **TYPED_MEMORY,
                "notes/a.md": "# A\n",
            }
        )
    )
    report = await ImportService(engine_for, limits=CLI_LIMITS).preview(
        load, source="claude-code", vault="t"
    )
    assert [item.source_path for item in report.items] == ["MEMORY.md", "Orion.md"]
    label = get_source("claude-code").label
    assert report.skipped == [
        SkippedItem(".obsidian/", HIDDEN_FOLDER_REASON.format(count=2, plural="s")),
        SkippedItem("notes/a.md", LEFT_OUT_REASON.format(label=label)),
    ]


async def test_auto_imports_a_vault_with_a_project_note_whole(tmp_path: Path) -> None:
    # A typed note at the top of a vault once made `auto` pick Claude Code,
    # which skipped that note and left out every other one: nothing landed.
    engine = VaultEngine(tmp_path / "vault", "t")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    load = LoadResult()
    load.items.extend(
        _items({**OBSIDIAN_CONFIG, **NOTES, "Orion.md": "---\ntype: project\n---\nOrion\n"})
    )
    report = await ImportService(engine_for, limits=CLI_LIMITS).preview(
        load, source="auto", vault="t"
    )
    assert report.source == "obsidian"
    assert [(item.source_path, item.outcome) for item in report.items] == [
        ("Orion.md", "created"),
        ("notes/a.md", "created"),
        ("notes/b.md", "created"),
    ]


# ------------------------------------------------------- links in the vault

WIKILINK_RE = re.compile(r"!?\[\[([^\]|#]+)[^\]]*\]\]")
UNRESOLVED = {
    "obsidian": {"diagram.png"},  # an attachment; attachments are not imported
    # Pages the graph does not have (a Logseq tag is a page reference too).
    "logseq": {"Alex", "Somewhere Else", "release train"},
}


async def _import(
    name: str, tmp_path: Path, destination: Destination | None = None
) -> tuple[VaultEngine, ImportReport]:
    engine = VaultEngine(tmp_path / "vault", "t")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    load = items_from_directory(
        FIXTURES / f"import-{name}" / "source", wants=get_source(name).wants
    )
    report = await ImportService(engine_for, limits=CLI_LIMITS).apply(
        load,
        source=name,
        vault="t",
        options=ImportOptions(destination=destination),
    )
    await engine.refresh()
    return engine, report


@pytest.mark.parametrize(
    "name", ["obsidian", "logseq", "foam", "dendron", "joplin", "markdown", "letta"]
)
async def test_links_between_imported_notes_resolve_in_the_vault(name: str, tmp_path: Path) -> None:
    engine, _ = await _import(name, tmp_path)
    by_permalink: list[str] = []
    unresolved: set[str] = set()
    for path in sorted((tmp_path / "vault" / "imported").rglob("*.md")):
        for target in WIKILINK_RE.findall(path.read_text(encoding="utf-8")):
            try:
                entry = engine.resolve(target)
            except NoteNotFoundError:
                unresolved.add(target)
                continue
            # By permalink, not by a title another note may share later.
            assert entry.permalink == target
            by_permalink.append(target)
    assert unresolved == UNRESOLVED.get(name, set())
    assert by_permalink  # every fixture links its notes to each other


def test_a_name_two_notes_share_links_to_the_one_next_to_the_link() -> None:
    # Two notes titled "Plan" (Obsidian aliases, Joplin notes in two
    # notebooks): the one in the linking note's folder wins, a path picks
    # exactly.
    index = LinkIndex()
    index.add("home/a.md", "imported/x/home/a", ["Plan"])
    index.add("work/b.md", "imported/x/work/b", ["Plan"])
    body = "See [[Plan]] and [[home/a|the home plan]].\n"
    assert rewrite_links(
        body,
        wiki=lambda target: index.wiki(target, "work/diary.md"),
        markdown=None,
    ) == ("See [[imported/x/work/b|Plan]] and [[imported/x/home/a|the home plan]].\n")


@pytest.mark.parametrize("first", ["a.markdown", "a.md"])
def test_a_link_with_an_extension_reaches_that_file_next_to_a_namesake(first: str) -> None:
    # `a.md` and `a.markdown` in one folder: the extension decides; without
    # one the file indexed first answers, as before.
    permalinks = {"a.markdown": "imported/x/a-markdown", "a.md": "imported/x/a-md"}
    index = LinkIndex()
    for path in sorted(permalinks, key=lambda path: path != first):
        index.add(path, permalinks[path])
    index.add("index.md", "imported/x/index")
    body = "[Ziel](a.markdown) [[a.markdown]] [Other](a.md) [[a.md]] [[a]]\n"
    assert rewrite_links(
        body,
        wiki=lambda target: index.wiki(target, "index.md"),
        markdown=lambda href: index.markdown(href, "index.md"),
    ) == (
        "[[imported/x/a-markdown|Ziel]] [[imported/x/a-markdown|a.markdown]] "
        "[[imported/x/a-md|Other]] [[imported/x/a-md|a.md]] "
        f"[[{permalinks[first]}|a]]\n"
    )


def test_links_in_code_and_unknown_targets_stay_as_written() -> None:
    index = LinkIndex()
    index.add("Orion.md", "imported/x/orion-a", ["Orion"])
    body = (
        "Inline `[[Orion]]` stays.\n"
        "```\n[[Orion]] and [Orion](Orion.md)\n```\n"
        "[[Nowhere]] stays, [[Orion]] moves.\n"
        "| [[Orion|shown]] | x |\n"
    )
    assert rewrite_links(
        body,
        wiki=lambda target: index.wiki(target, "a.md"),
        markdown=lambda href: index.markdown(href, "a.md"),
    ) == (
        "Inline `[[Orion]]` stays.\n"
        "```\n[[Orion]] and [Orion](Orion.md)\n```\n"
        "[[Nowhere]] stays, [[imported/x/orion-a|Orion]] moves.\n"
        # palaia's link grammar has no `\|`: in a table the display text goes.
        "| [[imported/x/orion-a]] | x |\n"
    )


def _rewritten(body: str) -> str:
    index = LinkIndex()
    index.add("Other.md", "imported/x/other", ["Other"])
    return rewrite_links(body, wiki=lambda target: index.wiki(target, "a.md"), markdown=None)


@pytest.mark.parametrize(
    ("body", "fenced"),
    [
        # Logseq writes every code block as a list item that opens the fence.
        ("- ```python\n  x = [[Other]]\n  ```\n", "  x = [[Other]]"),
        ("- ~~~\n  [[Other]]\n  ~~~\n", "  [[Other]]"),
        ("1. ```\n   [[Other]]\n   ```\n", "   [[Other]]"),
        ("- a\n  - ```\n    [[Other]]\n    ```\n", "    [[Other]]"),
        ("- - ```\n    [[Other]]\n    ```\n", "    [[Other]]"),
        ("- a\n  ```\n  [[Other]]\n  ```\n", "  [[Other]]"),
        # A fence indented under a list item to the deeper content column.
        ("- a\n  - b\n\n      ```\n      [[Other]]\n      ```\n", "      [[Other]]"),
    ],
)
def test_links_inside_a_fence_that_opens_a_list_item_stay_as_written(
    body: str, fenced: str
) -> None:
    after = "- after [[Other]]\n"
    rewritten = _rewritten(f"{body}{after}")
    assert fenced in rewritten  # the link in the code is untouched
    assert rewritten.endswith("- after [[imported/x/other|Other]]\n")  # the fence closed


def test_text_that_only_looks_like_a_fence_is_not_code() -> None:
    # Inline code written with three backticks opens no block: the item
    # after it is rewritten.
    body = "- ```[[Other]]``` inline\n- b [[Other]]\n"
    assert _rewritten(body) == "- ```[[Other]]``` inline\n- b [[imported/x/other|Other]]\n"
    body = "```\nx\n``` more\n[[Other]]\n```\n[[Other]]\n"
    assert _rewritten(body) == (  # the "``` more" line does not close the fence
        "```\nx\n``` more\n[[Other]]\n```\n[[imported/x/other|Other]]\n"
    )
    body = "- ```\n  x\n- [[Other]]\n"
    assert _rewritten(body) == "- ```\n  x\n- [[imported/x/other|Other]]\n"  # item ended


def test_a_fence_that_ends_with_its_list_item_does_not_swallow_the_rest() -> None:
    body = "- a\n  ```\n  x\n- b [[Other]]\n"
    assert _rewritten(body) == "- a\n  ```\n  x\n- b [[imported/x/other|Other]]\n"


# ------------------------------------------------------------ the dialects


def test_hermes_entries_split_on_the_delimiter_line_only() -> None:
    text = (
        "First fact.\n§\nSecond fact,\nover two lines.\n\n§\n\nA § inside text.\n§\nFirst fact.\n"
    )
    assert split_entries(text) == [
        "First fact.",
        "Second fact,\nover two lines.",
        "A § inside text.",
    ]


def test_foam_link_definitions_go_but_a_users_reference_link_stays() -> None:
    body = (
        "Read [[getting-started]] and the [docs][foam].\n\n"
        "[foam]: https://foambubble.github.io/foam\n"
        '[//begin]: # "Autogenerated link references"\n'
        '[getting-started]: getting-started.md "Getting started"\n'
        '[//end]: # "Autogenerated link references"\n'
    )
    assert strip_link_definitions(body) == (
        "Read [[getting-started]] and the [docs][foam].\n\n"
        "[foam]: https://foambubble.github.io/foam\n"
    )


# Files named CLAUDE.md or AGENTS.md cannot be fixture files: Claude Code and
# Codex would load them as instructions for whoever works in this repository.
# These tests build them in memory instead.


def _map(name: str, files: dict[str, str]) -> dict[str, MappedNote | SkippedItem]:
    source = get_source(name)
    items = [item for item in _items(files) if source.wants(item.path)]
    return {entry.source_path: entry for entry in source.map(items, ImportOptions())}


def test_claude_code_instruction_files_become_rules() -> None:
    mapped = _map(
        "claude-code",
        {
            "CLAUDE.md": "# House rules\n\nSee @docs/style.md.\n",
            "CLAUDE.local.md": "Use the staging database.\n",
            ".claude/CLAUDE.md": "Run the tests first.\n",
            "api/CLAUDE.md": "Keep handlers small.\n",
        },
    )
    shown = {
        path: (entry.title, entry.frontmatter.get("type"))
        for path, entry in mapped.items()
        if isinstance(entry, MappedNote)
    }
    assert shown == {
        "CLAUDE.md": ("Claude Code instructions", "rule"),
        "CLAUDE.local.md": ("Claude Code local instructions", "rule"),
        ".claude/CLAUDE.md": ("Claude Code instructions", "rule"),
        "api/CLAUDE.md": ("Claude Code instructions for api", "rule"),
    }
    first = mapped["CLAUDE.md"]
    assert isinstance(first, MappedNote)
    assert first.body == "# House rules\n\nSee @docs/style.md.\n"  # imports stay as written


def test_claude_code_memory_keeps_its_modified_date_after_a_copy() -> None:
    """Issue #764: a memory file states ``metadata.modified`` and no creation
    date, and copying it gave it a later mtime. The copy date must not
    become the note's last change."""
    memory = (
        "---\nname: Deploy window\ndescription: When deploys may run\n"
        "metadata:\n  type: project\n  modified: 2026-11-20T10:15:00Z\n---\n\n"
        "Deploys run Tuesdays only.\n"
    )
    item = SourceItem(
        path=".claude/projects/-code-app/memory/deploy-window.md",
        content=memory.encode(),
        mtime=datetime(2026, 12, 8, 9, 0, tzinfo=UTC),
    )
    source = get_source("claude-code")
    [note] = list(source.map([item], ImportOptions()))
    assert isinstance(note, MappedNote)
    assert note.updated is not None and note.updated.value == "2026-11-20T10:15:00Z"
    assert note.created is not None and note.created.value == "2026-11-20T10:15:00Z"


def test_openclaw_instructions_are_reported_not_imported() -> None:
    mapped = _map(
        "openclaw",
        {
            "AGENTS.md": "# AGENTS.md\n\nRead memory/ every session.\n",
            "SOUL.md": "# Soul\n",
            "MEMORY.md": "# Long-term memory\n\n- A fact.\n",
        },
    )
    assert isinstance(mapped["AGENTS.md"], SkippedItem)
    assert mapped["AGENTS.md"].reason == "OpenClaw operating instructions, not memory"
    assert isinstance(mapped["MEMORY.md"], MappedNote)


def test_a_logseq_block_reference_in_code_stays_as_written() -> None:
    uuid = "6571a3c2-0d1e-4f00-8a3b-2c9d4e5f6a7b"
    page = (
        "- Ship on Friday\n"
        f"  id:: {uuid}\n"
        f"- See (({uuid})) here\n"
        f"- Inline `(({uuid}))` stays\n"
        "- ```\n"
        f"  (({uuid}))\n"
        "  ```\n"
        "\t- Nested:\n"
        "\t  ```text\n"
        f"\t  (({uuid}))\n"
        "\t  ```\n"
        f"- After the code: (({uuid}))\n"
    )
    mapped = _map("logseq", {"logseq/config.edn": "{:meta/version 1}\n", "pages/Plan.md": page})
    note = mapped["pages/Plan.md"]
    assert isinstance(note, MappedNote)
    link = f"[[{note.permalink}#^{uuid.replace('-', '')}|Ship on Friday]]"
    assert note.body == (
        f"- Ship on Friday ^{uuid.replace('-', '')}\n"
        f"- See {link} here\n"
        f"- Inline `(({uuid}))` stays\n"
        "- ```\n"
        f"  (({uuid}))\n"
        "  ```\n"
        "\t- Nested:\n"
        "\t  ```text\n"
        f"\t  (({uuid}))\n"
        "\t  ```\n"
        f"- After the code: {link}\n"
    )


def test_a_logseq_block_reference_after_a_fence_its_item_ended_resolves() -> None:
    """rc16 review (#880): a sibling item ends a fence opened in a list item;
    the link pass knew it, the block-reference pass waited for a closing
    fence and left the reference as written."""
    uuid = "6571a3c2-0d1e-4f00-8a3b-2c9d4e5f6a7b"
    page = (
        f"- Ship on Friday\n  id:: {uuid}\n- ```\n  code\n- actual (({uuid}))\n"
        f"- spans ``a (({uuid})) b`` stay\n"
    )
    mapped = _map("logseq", {"logseq/config.edn": "{:meta/version 1}\n", "pages/Plan.md": page})
    note = mapped["pages/Plan.md"]
    assert isinstance(note, MappedNote)
    link = f"[[{note.permalink}#^{uuid.replace('-', '')}|Ship on Friday]]"
    assert note.body.endswith(f"- actual {link}\n- spans ``a (({uuid})) b`` stay\n")


DENDRON_NOTE = (
    "---\nid: n1\ntitle: Note\n---\n"
    "A [[dendron://vaultB/root]], C [[dendron://vaultC/root]], [[root]].\n"
)


@pytest.mark.parametrize(
    "files",
    [
        pytest.param(
            {
                "dendron.yml": (
                    "version: 5\nworkspace:\n  vaults:\n    - fsPath: vaultA\n"
                    "    - fsPath: vaults/second\n      name: vaultB\n"
                ),
                "vaultA/root.md": "Root A\n",
                "vaultA/note.md": DENDRON_NOTE,
                "vaults/second/root.md": "Root B\n",
            },
            id="vault-named-in-dendron-yml",
        ),
        pytest.param(
            {
                "vaultA/root.md": "Root A\n",
                "vaultA/note.md": DENDRON_NOTE,
                "vaultB/root.md": "Root B\n",
            },
            id="vault-folders-without-dendron-yml",
        ),
    ],
)
def test_a_dendron_cross_vault_link_resolves_in_the_vault_it_names(
    files: dict[str, str],
) -> None:
    mapped = _map("dendron", files)
    note = mapped["vaultA/note.md"]
    root_a = mapped["vaultA/root.md"]
    root_b = next(
        entry for path, entry in mapped.items() if path.endswith("/root.md") and entry is not root_a
    )
    assert isinstance(note, MappedNote)
    assert isinstance(root_a, MappedNote)
    assert isinstance(root_b, MappedNote)
    assert note.body == (
        f"A [[{root_b.permalink}|dendron://vaultB/root]], C [[dendron://vaultC/root]], "
        f"[[{root_a.permalink}|root]].\n"
    )
    if "dendron.yml" in files:
        config = mapped["dendron.yml"]
        assert isinstance(config, SkippedItem)


def test_frontmatter_whose_yaml_aliases_multiply_is_kept_as_text_not_expanded() -> None:
    """rc14 review: the mapping copies every frontmatter value, so YAML aliases
    that share one list multiplied into millions of elements (2**17 here; the
    same file with 32 steps took the hub's memory)."""
    lines = ["a0: &a0 [x]"] + [f"a{n}: &a{n} [*a{n - 1}, *a{n - 1}]" for n in range(1, 18)]
    text = "---\n" + "\n".join(lines) + "\n---\n\nbody\n"

    outcome = _map("obsidian", {"note.md": text})["note.md"]

    # By its keys and size: printing an expanded note on failure would take long.
    assert isinstance(outcome, MappedNote)
    assert sorted(outcome.frontmatter) == ["import", "type"]
    assert len(outcome.body) < 2 * len(text)

    # Claude Code reads such values as plain text; other sources still report it.
    rule = _map("claude-code", {"rules/testing.md": text})["rules/testing.md"]
    assert isinstance(rule, MappedNote)
    assert len(str(rule.frontmatter)) + len(rule.body) < 3 * len(text)
    kept = _map("gemini-cli", {"GEMINI.md": text})["GEMINI.md"]
    assert getattr(kept, "reason", None) == MALFORMED_REASON


def test_a_claude_code_memory_with_an_unquoted_colon_is_imported_whole() -> None:
    place = "projects/-home-a-shop/memory/"
    head = 'name: Rule: use pnpm\ndescription: Never use npm: the "lockfile" breaks\n'
    files = {
        f"{place}MEMORY.md": "- [Use pnpm](f.md)\n",
        f"{place}f.md": f"---\n{head}metadata:\n  type: feedback\n"
        "  modified: 2026-11-21T08:00:00Z\n---\n\nUse pnpm, not npm.\n",
        # Nothing makes this header YAML: it is kept as text.
        f"{place}g.md": "---\n{broken\n---\n\nStill here.\n",
        ".claude/rules/ts.md": "---\npaths: **/*.ts\n---\n\n# TypeScript\n\nNo any.\n",
    }
    mapped = _map("claude-code", files)
    note = mapped[f"{place}f.md"]
    assert isinstance(note, MappedNote)
    assert (note.title, note.body) == ("Rule: use pnpm", "Use pnpm, not npm.\n")
    assert note.frontmatter["description"] == 'Never use npm: the "lockfile" breaks'
    assert (note.frontmatter["type"], note.frontmatter["memory_type"]) == ("rule", "feedback")
    assert note.updated is not None and note.updated.value == "2026-11-21T08:00:00Z"
    kept, rule = mapped[f"{place}g.md"], mapped[".claude/rules/ts.md"]
    assert isinstance(kept, MappedNote) and isinstance(rule, MappedNote)
    assert "Still here." in kept.body and "{broken" in kept.body
    assert (rule.title, rule.frontmatter["paths"]) == ("TypeScript", "**/*.ts")
    del files[f"{place}g.md"], files[".claude/rules/ts.md"]
    assert detect_source(_items(files)).name == "claude-code"


def test_a_codex_thread_with_an_unquoted_colon_is_titled_by_its_description() -> None:
    text = (
        "# Raw Memories\n\n## Thread `t1`\nupdated_at: 2026-11-20T09:30:00+00:00\n\n"
        "---\ndescription: Fix: the login loop\ntask: login\n---\n### Task 1\nDone.\n"
    )
    (note,) = get_source("codex").map(_items({"memories/raw_memories.md": text}), ImportOptions())
    assert isinstance(note, MappedNote)
    assert (note.title, note.body) == ("Fix: the login loop", "### Task 1\nDone.\n")


@pytest.mark.parametrize("name", ["obsidian", "markdown", "foam", "dendron", "joplin"])
def test_a_note_with_unreadable_frontmatter_is_imported_with_its_header(name: str) -> None:
    text = "---\ntitle: Project: Alpha\ndate: {{date}}\n---\n\nWhat we said. ```x```\n"
    note = _map(name, {"a.md": text})["a.md"]
    assert isinstance(note, MappedNote)
    assert note.title == "Project: Alpha"
    assert note.body == (
        "What we said. ```x```\n\n```yaml\ntitle: Project: Alpha\ndate: {{date}}\n```\n"
    )


def test_unreadable_frontmatter_never_leaves_its_code_block_or_names_a_template() -> None:
    fenced = _map("obsidian", {"a.md": "---\ntitle: {{title}}\n```\n: [\n---\nText\n"})["a.md"]
    assert isinstance(fenced, MappedNote)
    assert fenced.title == "a"
    assert fenced.body.endswith("\n\n````yaml\ntitle: {{title}}\n```\n: [\n````\n")

    # A first line that never closes is a rule in the text, not a header.
    unclosed = _map("obsidian", {"a.md": "---\nJust text\n"})["a.md"]
    assert isinstance(unclosed, MappedNote)
    assert unclosed.body == "---\nJust text\n"


def test_empty_frontmatter_values_are_no_values() -> None:
    text = "---\ntitle:\ntags:\n  -\n  - x\naliases:\n  -\n---\nText\n"
    note = _map("obsidian", {"Plan.md": text})["Plan.md"]
    assert isinstance(note, MappedNote)
    assert note.title == "Plan"
    assert note.frontmatter["tags"] == ["x"]
    assert "aliases" not in note.frontmatter


def test_an_obsidian_vault_with_notes_from_joplin_is_obsidians() -> None:
    files = {
        ".obsidian/app.json": "{}",
        "a.md": "---\ncreated: 2024-01-01 10:00:00Z\n---\n![x](../_resources/a.png) #idea\n",
    }
    assert detect_source(_items(files)).name == "obsidian"


def test_a_link_reaches_a_note_whose_file_name_a_mac_decomposed() -> None:
    name = unicodedata.normalize("NFD", "Größe Übung")
    notes = _map("obsidian", {f"{name}.md": "a\n", "b.md": "[[Größe Übung]]\n"})
    target, linking = notes[f"{name}.md"], notes["b.md"]
    assert isinstance(target, MappedNote) and isinstance(linking, MappedNote)
    assert target.title == "Größe Übung"
    assert target.permalink.startswith("imported/obsidian/groesse-uebung-")
    assert linking.body == f"[[{target.permalink}|Größe Übung]]\n"


async def test_a_note_imported_under_its_former_address_is_recognised(tmp_path: Path) -> None:
    """3.1.0-rc4 filed a daily note as ``entry-<digest>``, a month's folder in
    its parent, and named the digest after the path as the file system spells
    it: a re-import finds all three, and links to them."""
    decomposed = unicodedata.normalize("NFD", "Übung.md")
    files = {"2026-11/2026-11-20.md": "Day\n", decomposed: "Text\n"}
    former = {
        path: f"imported/obsidian/{slug}-{identity_digest('obsidian', path)}"
        for path, slug in zip(files, ("entry", "ubung"), strict=True)
    }
    engine = VaultEngine(tmp_path / "vault", "t")
    await engine.open()
    for path, permalink in former.items():
        await engine.write_note(
            permalink,
            body=files[path],
            title=f"Imported {permalink[-10:]}",
            permalink=permalink,
            frontmatter={
                "import": {"source": "obsidian", "content_digest": content_digest(files[path])}
            },
        )

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    load = LoadResult(items=_items({**files, "new.md": "[[2026-11-20]] [[Übung]]\n"}), skipped=[])
    report = await ImportService(engine_for, limits=CLI_LIMITS).apply(
        load, source="obsidian", vault="t"
    )
    outcomes = {item.source_path: item.outcome for item in report.items}
    assert outcomes == {
        **dict.fromkeys(files, "already-imported"),
        "new.md": "created",
    }
    written = next((tmp_path / "vault" / "imported" / "obsidian").glob("new-*.md"))
    links = WIKILINK_RE.findall(written.read_text(encoding="utf-8"))
    assert links == list(former.values())


def test_each_logseq_graph_below_one_folder_is_read_on_its_own() -> None:
    lowbar = "{:meta/version 1\n :file/name-format :triple-lowbar}\n"
    notes = _map(
        "logseq",
        {
            "one/logseq/config.edn": lowbar,
            "one/logseq/bak/pages/Plan/old.md": "- old\n",
            "one/pages/A___Plan.md": "- one\n",
            "one/pages/Todo.md": "- one\n",
            "two/logseq/config.edn": lowbar,
            "two/journals/2026_11_20.md": "- [[Todo]] [[A/Plan]]\n",
            "two/pages/Todo.md": "- two\n",
        },
    )
    plan, journal = notes["one/pages/A___Plan.md"], notes["two/journals/2026_11_20.md"]
    todo = notes["two/pages/Todo.md"]
    assert isinstance(plan, MappedNote) and plan.title == "A/Plan"
    assert isinstance(journal, MappedNote) and journal.title == "Nov 20th, 2026"
    assert isinstance(todo, MappedNote)
    assert journal.body == f"- [[{todo.permalink}|Todo]] [[A/Plan]]\n"
    assert isinstance(notes["one/logseq/bak/pages/Plan/old.md"], SkippedItem)


def test_a_logseq_page_of_empty_bullets_is_skipped_as_empty() -> None:
    config = {"logseq/config.edn": "{}\n"}
    pages = {"journals/2026_11_20.md": "-\n\t- \n", "pages/kept.md": "type:: book\n\n-\n"}
    notes = _map("logseq", {**config, **pages})
    blank = notes["journals/2026_11_20.md"]
    assert isinstance(blank, SkippedItem)
    assert reason_kind(blank.reason) == "empty"
    assert isinstance(notes["pages/kept.md"], MappedNote)


# ------------------------------------------------------------ destinations


async def test_as_capture_lands_a_note_profile_in_the_inbox(tmp_path: Path) -> None:
    _, report = await _import("markdown", tmp_path, destination="capture")
    created = [item for item in report.items if item.outcome == "created"]
    assert created and {item.destination for item in created} == {"capture"}
    assert all(item.permalink.startswith("inbox/markdown-") for item in created)


async def test_as_note_overrides_the_mempalace_capture_default(tmp_path: Path) -> None:
    _, report = await _import("mempalace-export", tmp_path, destination="note")
    created = [item for item in report.items if item.outcome == "created"]
    assert created and {item.destination for item in created} == {"note"}
    assert all(item.permalink.startswith("imported/mempalace-export/") for item in created)


# ---------------------------------------------------------------- transports


def _pinned(load: LoadResult) -> LoadResult:
    return LoadResult(
        items=[dataclasses.replace(item, mtime=PINNED) for item in load.items],
        skipped=list(load.skipped),
    )


def _mapped(name: str, load: LoadResult) -> list[tuple[str, str, str]]:
    source = get_source(name)
    wanted = [item for item in load.items if source.wants(item.path)]
    return [
        (entry.permalink, entry.title, entry.body)
        for entry in source.map(wanted, ImportOptions())
        if isinstance(entry, MappedNote)
    ]


@pytest.mark.parametrize("name", PROFILES)
def test_a_zip_upload_maps_like_the_folder(name: str) -> None:
    root = FIXTURES / f"import-{name}" / "source"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                archive.write(path, f"export/{path.relative_to(root).as_posix()}")
    from_zip = _pinned(items_from_zip(buffer.getvalue(), limits=CLI_LIMITS))
    from_folder = _pinned(items_from_directory(root))
    assert _mapped(name, from_zip) == _mapped(name, from_folder)
    assert _mapped(name, from_folder)


def test_ai_tool_files_keep_their_paths_from_the_home_folder_in_every_transport(
    tmp_path: Path,
) -> None:
    # The guide sends Claude Code's files with paths from the home folder, so
    # the user's folder and each project never share one (two CLAUDE.md). An
    # agent's batch, the CLI on a folder holding them under those paths and a
    # zip of that folder must all keep them, and give the same notes.
    files = {
        ".claude/CLAUDE.md": "# User\n",
        ".claude/projects/-home-u-code-app/memory/MEMORY.md": "- [Role](role.md)\n",
        ".claude/projects/-home-u-code-app/memory/role.md": (
            "---\nname: Role\ndescription: d\nmetadata:\n  type: user\n---\nx\n"
        ),
        "code/app/CLAUDE.md": "# App\n",
        "code/app/.claude/rules/style.md": "# Style\n",
    }
    folder = tmp_path / "palaia-export"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for path, text in files.items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_text(text, encoding="utf-8")
            archive.write(folder / path, f"palaia-export/{path}")
    loads = [
        items_from_batch([(path, text.encode(), PINNED) for path, text in files.items()]),
        items_from_directory(folder),
        items_from_zip(buffer.getvalue(), limits=CLI_LIMITS),
    ]
    batch, from_folder, from_zip = (_mapped("claude-code", _pinned(load)) for load in loads)
    assert batch == from_folder == from_zip
    assert len({permalink for permalink, _, _ in batch}) == len(files)


def test_gemini_cli_global_file_from_the_home_folder_is_the_users() -> None:
    items = _items({".gemini/GEMINI.md": "# Mine\n\n## Gemini Added Memories\n- A fact\n"})
    titles = [
        entry.title
        for entry in get_source("gemini-cli").map(items, ImportOptions())
        if isinstance(entry, MappedNote)
    ]
    assert titles == ["Gemini CLI instructions", "Gemini added memories"]


def test_gemini_cli_keeps_a_saved_memory_over_several_lines_and_the_rest() -> None:
    text = (
        "# Mine\n\n"
        "## Gemini Added Memories\n"
        "- Use the staging cluster\n"
        "  for all production services.\n"
        "- The standup is at 09:30\n"
        "Berlin time.\n"
        "- Third fact.\n\n"
        "Written by hand below the facts.\n"
    )
    notes = [
        entry
        for entry in get_source("gemini-cli").map(_items({"GEMINI.md": text}), ImportOptions())
        if isinstance(entry, MappedNote)
    ]
    assert [note.title for note in notes] == ["Gemini CLI instructions", "Gemini added memories"]
    assert notes[0].body == "# Mine\n\nWritten by hand below the facts.\n"
    assert notes[1].body == (
        "- [memory] Use the staging cluster for all production services.\n"
        "- [memory] The standup is at 09:30 Berlin time.\n"
        "- [memory] Third fact.\n"
    )


def test_cli_imports_a_profile_by_name_and_by_detection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    fixture = FIXTURES / "import-obsidian" / "source"
    vault = tmp_path / "vault"
    main(["import", "obsidian", str(fixture), "--vault", str(vault), "--dry-run", "--json"])
    dry = json.loads(capsys.readouterr().out)
    assert (dry["source"], dry["created"], dry["unmappable"]) == ("obsidian", 4, 4)
    # The settings folder the profile does not read is listed, as one line.
    assert {
        "source_path": ".obsidian/",
        "reason": HIDDEN_FOLDER_REASON.format(count=1, plural=""),
    } in dry["skipped"]

    main(["import", "auto", str(fixture), "--vault", str(vault), "--json"])
    applied = json.loads(capsys.readouterr().out)
    assert (applied["source"], applied["detected"], applied["created"]) == ("obsidian", True, 4)

    main(["import", "obsidian", str(fixture), "--vault", str(vault), "--json"])
    again = json.loads(capsys.readouterr().out)
    assert (again["created"], again["already_imported"]) == (0, 4)
