"""Chat-app memory exports: claude.ai, ChatGPT, Gemini (issue #741).

Acceptance criteria covered here:

- every memory line of a pasted export becomes one inbox capture, its date
  carried when given; category and app land in the provenance;
- nothing is dropped silently: every non-blank line is a memory, part of
  one, structure, or a skipped line with a reason;
- re-importing the same block creates nothing new, also under another name;
- the parser reads the shape the export prompts ask for strictly and what
  chat apps really return besides (remarks, fences, headings, lists, date
  forms, placeholders, duplicates, long lines, German and English);
- detection claims a pasted export, never an ordinary Markdown folder, and
  asks which app when the export does not say;
- the prompts in the docs are the ones the sources serve.

The exports here follow the prompt's format with the deviations chat apps
are known to make; real runs of the prompts in the apps are not recorded
(they need the owner's accounts).
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from palaia_hub.cli import main
from palaia_hub.importers import (
    AmbiguousSourceError,
    ImportOptions,
    ImportService,
    LoadResult,
    SkippedItem,
    SourceItem,
    detect_source,
    get_source,
    item_from_text,
    items_from_directory,
    sources,
)
from palaia_hub.importers.chat_memory import (
    SCORE_LINE_FORMAT,
    ChatMemorySource,
    ParsedExport,
    memory_key,
    normalize_app,
    parse_export,
    read_date,
)
from palaia_hub.importers.registry import ChatGptExportError
from palaia_hub.vault import parse as vparse
from palaia_hub.vault.engine import VaultEngine

pytestmark = pytest.mark.anyio

FIXTURES = Path(__file__).parent.parent / "fixtures"
DOCS = Path(__file__).parents[3] / "docs" / "import-mappings.md"
CHAT_SOURCES = ("claude-ai", "chatgpt", "gemini-app")

STRICT = """\
palaia-export: chatgpt
## Instructions
[2025-02-11] - Always answer in German unless I write in English.
[unknown] - Never use emojis.
## Personal details
[2024-11-03] - Lives in Leipzig.
"""


def _source(name: str) -> ChatMemorySource:
    source = get_source(name)
    assert isinstance(source, ChatMemorySource)
    return source


def _item(text: str, path: str = "pasted.txt") -> SourceItem:
    return SourceItem(path=path, content=text.encode("utf-8"))


def _accounted(export: ParsedExport) -> set[int]:
    lines: set[int] = set(export.structure)
    for memory in export.memories:
        lines.update(range(memory.line, memory.line + memory.raw.count("\n") + 1))
    lines.update(skip.line for skip in export.skipped)
    return lines


def _non_blank(text: str) -> set[int]:
    return {number for number, line in enumerate(text.splitlines(), start=1) if line.strip()}


# ------------------------------------------------------------- the parser


def test_the_prompt_format_is_read_strictly() -> None:
    export = parse_export(STRICT)

    assert (export.app, export.app_line) == ("chatgpt", 1)
    assert [(m.line, m.category, m.date_value, m.text) for m in export.memories] == [
        (3, "Instructions", "2025-02-11", "Always answer in German unless I write in English."),
        (4, "Instructions", None, "Never use emojis."),
        (6, "Personal details", "2024-11-03", "Lives in Leipzig."),
    ]
    assert all(memory.strict for memory in export.memories)
    assert export.skipped == []
    assert export.memories[0].raw == (
        "[2025-02-11] - Always answer in German unless I write in English."
    )


def test_remarks_around_the_code_block_are_skipped_with_a_reason() -> None:
    text = (
        "Here's everything I have saved about you:\n\n"
        "```text\n" + STRICT + "```\n\n"
        "That's the complete set. Let me know if you'd like me to change anything.\n"
        "Also, you mentioned a trip to Lisbon once.\n"
    )
    export = parse_export(text)

    assert [memory.line for memory in export.memories] == [6, 7, 9]
    reasons = {skip.line: skip.reason for skip in export.skipped}
    assert reasons[1] == "the app's own remark, not a memory"
    assert reasons[12] == "the app's own remark, not a memory"
    assert reasons[13].startswith("outside the code block")
    assert _accounted(export) == _non_blank(text)


def test_remarks_count_only_at_the_edges_of_an_unfenced_export() -> None:
    text = (
        "Sure! Here is what I remember:\n"
        "- Prefers short answers\n"
        "Let me know when a dependency is deprecated.\n"
        "- Works in Leipzig\n"
        "Let me know if you want me to add anything.\n"
    )
    export = parse_export(text)

    assert [memory.text for memory in export.memories] == [
        "Prefers short answers",
        "Let me know when a dependency is deprecated.",
        "Works in Leipzig",
    ]
    assert {skip.line for skip in export.skipped} == {1, 5}


def test_lists_headings_and_labels_give_the_category() -> None:
    text = """\
# Memory export
**Facts you asked me to remember**
1. You are vegetarian.
2) Your partner's birthday is on November 3rd.
Instructions:
* Start every answer with a summary.
- [x] Use metric units.
## Learned from chats
- Projects:
  - Routenplaner (route optimisation in Go)
  - A talk for the Go meetup
- Bevorzugt Neovim als Editor.
- [Work] - Uses PostgreSQL at work.
"""
    export = parse_export(text)

    facts = "Memory export / Facts you asked me to remember"
    learned = "Memory export / Learned from chats"
    assert [(memory.text, memory.category) for memory in export.memories] == [
        ("You are vegetarian.", facts),
        ("Your partner's birthday is on November 3rd.", facts),
        ("Start every answer with a summary.", "Memory export / Instructions"),
        ("Use metric units.", "Memory export / Instructions"),
        ("Routenplaner (route optimisation in Go)", f"{learned} / Projects"),
        ("A talk for the Go meetup", f"{learned} / Projects"),
        ("Bevorzugt Neovim als Editor.", learned),
        ("Uses PostgreSQL at work.", f"{learned} / Work"),
    ]
    assert export.skipped == []
    assert _accounted(export) == _non_blank(text)


def test_an_indented_line_continues_the_memory_above() -> None:
    text = "- Use bullet points for long paragraphs\n  and keep each bullet short.\n- Next one\n"
    export = parse_export(text)

    first = export.memories[0]
    assert first.text == "Use bullet points for long paragraphs and keep each bullet short."
    assert first.raw == "- Use bullet points for long paragraphs\nand keep each bullet short."
    assert [memory.line for memory in export.memories] == [1, 3]


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("2025-03-14", ("date", "2025-03-14")),
        ("2025-3-4", ("date", "2025-03-04")),
        ("2025-03-14T09:30:00Z", ("date", "2025-03-14T09:30:00Z")),
        ("14.03.2025", ("date", "2025-03-14")),
        ("14. März 2025", ("date", "2025-03-14")),
        ("March 14, 2025", ("date", "2025-03-14")),
        ("14 March 2025", ("date", "2025-03-14")),
        ("Sept 2, 2025", ("date", "2025-09-02")),
        ("Mar 2025", ("date", "2025-03-01")),
        ("2025-03", ("date", "2025-03-01")),
        ("2025", ("date", "2025-01-01")),
        ("3/14/2025", ("date", "2025-03-14")),
        ("14/3/2025", ("date", "2025-03-14")),
        ("03/04/2025", ("unparsed", "03/04/2025")),
        ("Q3 2025", ("unparsed", "Q3 2025")),
        ("unknown", ("none", None)),
        ("Unbekannt", ("none", None)),
        ("date saved, if available", ("none", None)),
        ("", ("none", None)),
        ("Work", ("label", None)),
    ],
)
def test_date_forms(written: str, expected: tuple[str, str | None]) -> None:
    assert read_date(written) == expected


@pytest.mark.parametrize(
    "line",
    [
        "[14.03.2025] - Mag keine Marketing-Sprache.",
        "(2025-03-14) - Mag keine Marketing-Sprache.",
        "**2025-03-14** - Mag keine Marketing-Sprache.",
        "2025-03-14: Mag keine Marketing-Sprache.",
        "14.03.2025 - Mag keine Marketing-Sprache.",
        "- [2025-03-14] Mag keine Marketing-Sprache.",
    ],
)
def test_date_prefixes_in_every_shape(line: str) -> None:
    (memory,) = parse_export(line).memories
    assert (memory.text, memory.date_value) == ("Mag keine Marketing-Sprache.", "2025-03-14")


def test_text_that_only_looks_like_a_prefix_stays_text() -> None:
    text = "- (see below) - things\n- [[Palaia]] is the memory hub\n"
    assert [memory.text for memory in parse_export(text).memories] == [
        "(see below) - things",
        "[[Palaia]] is the memory hub",
    ]


def test_duplicates_are_imported_once_and_reported() -> None:
    text = "- Prefers Neovim over VS Code.\n- **prefers neovim over  VS code**\n"
    export = parse_export(text)

    assert len(export.memories) == 1
    (skip,) = export.skipped
    assert (skip.line, skip.reason) == (2, "the same memory as line 1; imported once")
    assert memory_key("Prefers Neovim over VS Code.") == memory_key("prefers neovim over VS code")


def test_memories_that_start_alike_are_compared_whole() -> None:
    # Two memories over two lines each, the same first line: both are kept;
    # only the third, which repeats the first whole, is a duplicate.
    text = "- Lives in\n  Leipzig.\n- Lives in\n  Dresden.\n- Lives in\n  Leipzig.\n"
    export = parse_export(text)

    assert [(memory.line, memory.text) for memory in export.memories] == [
        (1, "Lives in Leipzig."),
        (3, "Lives in Dresden."),
    ]
    assert [(skip.line, skip.reason) for skip in export.skipped] == [
        (5, "the same memory as line 1; imported once"),
        (6, "part of the memory on line 5, the same memory as line 1; imported once"),
    ]
    assert _accounted(export) == _non_blank(text)


def test_placeholders_questions_and_introductions_are_skipped() -> None:
    text = """\
## Other
(none)
## Saved info
- Keine
## Empty heading
Here are the remaining entries, grouped by when you told me about them:
Would you like me to add anything?
"""
    export = parse_export(text)

    assert export.memories == []
    reasons = {skip.line: skip.reason for skip in export.skipped}
    assert reasons == {
        2: "a placeholder for an empty category",
        4: "a placeholder for an empty category",
        5: (
            "a heading with no memory under it; if it is a memory itself, write it as a memory line"
        ),
        6: "the app's own remark, not a memory",
        7: "a question, not a memory",
    }
    assert _accounted(export) == _non_blank(text)


def test_a_very_long_line_is_one_memory_with_a_short_title(tmp_path: Path) -> None:
    long_memory = "Explains topics with logistics examples, " * 60
    export = parse_export(f"[2025-01-02] - {long_memory}\n")
    (memory,) = export.memories
    assert memory.text == long_memory.strip()

    (mapped,) = _source("chatgpt").map([_item(f"[2025-01-02] - {long_memory}")], ImportOptions())
    assert not isinstance(mapped, SkippedItem)
    assert len(mapped.title) <= 80
    assert mapped.title.endswith("...")
    assert long_memory.strip() in mapped.body


def test_windows_line_ends_and_a_byte_order_mark() -> None:
    export = parse_export("\ufeff" + STRICT.replace("\n", "\r\n"))
    assert export.app == "chatgpt"
    assert len(export.memories) == 3


@pytest.mark.parametrize("fixture", ["import-claude-ai", "import-chatgpt", "import-gemini-app"])
def test_every_line_of_the_fixture_exports_is_accounted_for(fixture: str) -> None:
    (path,) = (FIXTURES / fixture / "source").iterdir()
    text = path.read_text(encoding="utf-8")
    assert _accounted(parse_export(text)) == _non_blank(text)


# ------------------------------------------------------------ the sources


def test_header_names_the_app() -> None:
    assert normalize_app("ChatGPT") == "chatgpt"
    assert normalize_app("claude.ai") == "claude-ai"
    assert normalize_app("chatgpt-4o") == "chatgpt"
    assert normalize_app("Gemini") == "gemini-app"
    assert normalize_app("perplexity") is None


def test_detection_follows_the_header() -> None:
    items = [_item(STRICT)]
    assert {name: _source(name).detect(items) for name in CHAT_SOURCES} == {
        "claude-ai": 0,
        "chatgpt": 100,
        "gemini-app": 0,
    }
    assert detect_source(items).name == "chatgpt"


def test_an_export_without_header_asks_which_app() -> None:
    items = [_item(STRICT.replace("palaia-export: chatgpt\n", ""))]
    assert {_source(name).detect(items) for name in CHAT_SOURCES} == {40}
    with pytest.raises(AmbiguousSourceError) as caught:
        detect_source(items)
    assert {source.name for source in caught.value.candidates} == set(CHAT_SOURCES)


def test_several_exports_with_headers_are_one_source() -> None:
    items = [_item(STRICT, "one.txt"), _item(STRICT, "two.md")]
    assert _source("chatgpt").detect(items) == 100
    mixed = [*items, _item("- a note\n", "notes.md")]
    assert _source("chatgpt").detect(mixed) == 0


@pytest.mark.parametrize(
    "items",
    [
        pytest.param(
            items_from_directory(FIXTURES / "import-basic-memory" / "source").items,
            id="basic-memory vault",
        ),
        pytest.param(items_from_directory(FIXTURES / "import-v2" / "source").items, id="v2 store"),
        pytest.param(
            [_item("# Groceries\n\n- milk\n- bread\n- [2025-01-02] cheese\n", "list.md")],
            id="one markdown note",
        ),
        pytest.param(
            [_item(STRICT, "notes/a.md"), _item("# Notes\n- a thing\n", "notes/b.md")],
            id="markdown folder with one export inside",
        ),
        pytest.param([_item(STRICT, "export.json")], id="not a text file"),
    ],
)
def test_detection_never_claims_other_sources(items: Sequence[SourceItem]) -> None:
    assert {_source(name).detect(items) for name in CHAT_SOURCES} == {0}


#: Every other source's golden export: the chat sources must claim none.
NEIGHBOUR_EXPORTS = sorted(
    folder
    for folder in FIXTURES.glob("import-*/source")
    if folder.parent.name.removeprefix("import-") not in CHAT_SOURCES
)


@pytest.mark.parametrize("folder", NEIGHBOUR_EXPORTS, ids=lambda folder: folder.parent.name)
def test_neighbours_keep_their_own_exports(folder: Path) -> None:
    items = items_from_directory(folder).items
    assert items
    assert {name: _source(name).detect(items) for name in CHAT_SOURCES} == dict.fromkeys(
        CHAT_SOURCES, 0
    )


def test_neighbours_do_not_claim_a_pasted_answer() -> None:
    pasted = [_item(STRICT, "pasted.md")]
    others = {name: source for name, source in sources().items() if name not in CHAT_SOURCES}
    assert {"v2", "basic-memory", "markdown"} <= set(others)
    scores = {name: source.detect(pasted) for name, source in others.items()}
    # Any Markdown file is a note to the generic Markdown folder import (#740),
    # its fallback score stays below the weakest chat-app score.
    assert 0 < scores.pop("markdown") < SCORE_LINE_FORMAT
    assert scores == dict.fromkeys(scores, 0)
    assert detect_source(pasted).name == "chatgpt"


def test_an_export_from_another_app_is_refused_with_the_fix() -> None:
    (skipped,) = list(_source("claude-ai").map([_item(STRICT)], ImportOptions()))
    assert isinstance(skipped, SkippedItem)
    assert skipped.reason == (
        "line 1: this export is marked 'palaia-export: chatgpt', so it does not come "
        "from claude.ai. Fix: import it with source 'chatgpt'"
    )


def test_text_without_memories_says_what_was_expected() -> None:
    mapped = list(_source("chatgpt").map([_item("Would you like me to help?\n")], ImportOptions()))
    assert [item.reason for item in mapped if isinstance(item, SkippedItem)] == [
        "no memory lines found. Expected the block the export prompt asks for: one memory "
        "per line, '[YYYY-MM-DD] - memory' (docs/import-mappings.md)",
        "line 1: a question, not a memory: 'Would you like me to help?'",
    ]


@pytest.mark.parametrize(
    ("path", "wanted"),
    [
        ("pasted", True),
        ("claude.ai memory", True),
        ("export.txt", True),
        ("export.md", True),
        ("notes/export.markdown", True),
        ("conversations.json", False),
        ("export.zip", False),
    ],
)
def test_wants_text_and_pasted_names(path: str, wanted: bool) -> None:
    assert _source("chatgpt").wants(path) is wanted


# -------------------------------------------------------- end to end


async def _engine(tmp_path: Path) -> VaultEngine:
    engine = VaultEngine(tmp_path / "vault", "work")
    await engine.open()
    return engine


def _service(engine: VaultEngine) -> ImportService:
    async def engine_for(_name: str) -> VaultEngine:
        return engine

    return ImportService(engine_for)


def _pasted(text: str, path: str = "pasted") -> LoadResult:
    item = item_from_text(path, text)
    assert isinstance(item, SourceItem)
    return LoadResult(items=[item])


async def test_pasted_export_lands_as_captures_with_provenance(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    text = STRICT.replace("[2024-11-03]", "[03.11.2024]")
    report = await _service(engine).apply(
        _pasted(text),
        source="auto",
        vault="work",
        options=ImportOptions(exported_at="2026-12-08T10:00:00Z"),
    )

    assert (report.source, report.detected, report.created_count) == ("chatgpt", True, 3)
    assert report.skipped == []
    first, undated, converted = [await engine.read_note(item.permalink) for item in report.items]
    for capture in (first, undated, converted):
        assert capture.path.startswith("inbox/chatgpt-")
        assert capture.frontmatter["type"] == "capture"
        assert capture.frontmatter["status"] == "uncurated"
        assert capture.frontmatter["capture_id"].startswith("cap-")
        assert vparse.parse_note(capture.text, capture.path).warnings == ()
    provenance = first.frontmatter["import"]
    assert provenance["source"] == "chatgpt"
    assert provenance["category"] == "Instructions"
    assert provenance["line"] == 3
    assert provenance["exported"] == "2026-12-08T10:00:00Z"
    assert first.frontmatter["created"] == "2025-02-11T00:00:00Z"
    assert "- [entity] Always answer in German unless I write in English." in first.body
    assert "- [raw] [2025-02-11] - Always answer in German" in first.body
    assert "ChatGPT had saved this about its user (category: Instructions)" in first.body
    # No date given and no file time: the import time, and no claimed origin.
    assert undated.frontmatter["created"] == undated.frontmatter["modified"]
    assert not {"created_from", "saved"} & set(undated.frontmatter["import"])
    assert converted.frontmatter["created"] == "2024-11-03T00:00:00Z"
    assert converted.frontmatter["import"]["saved"] == "03.11.2024"


async def test_the_same_block_again_creates_nothing(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    service = _service(engine)
    first = await service.apply(_pasted(STRICT), source="chatgpt", vault="work")
    head = engine.git.head()

    renamed = _pasted(STRICT, "chatgpt-export.md")
    again = await service.apply(renamed, source="chatgpt", vault="work")
    reordered = STRICT.replace("## Instructions", "## Tone").replace("[2025-02-11]", "[unknown]")
    later = await service.apply(_pasted(reordered), source="chatgpt", vault="work")

    assert first.created_count == 3
    assert (again.created_count, again.already_imported_count) == (0, 3)
    assert (later.created_count, later.already_imported_count) == (0, 3)
    assert engine.git.head() == head


@pytest.mark.parametrize("source", ["auto", "chatgpt"])
@pytest.mark.parametrize("chats", ["conversations.json", "conversations-000.json"])
async def test_chatgpts_own_export_names_the_way_that_works(
    tmp_path: Path, source: str, chats: str
) -> None:
    """Issue #1342. Too large to be read, the chats are named all the same."""
    load = LoadResult(
        items=[
            SourceItem(path="export/chat.html", content=b"<html></html>"),
            SourceItem(path="export/user.json", content=b"{}"),
        ],
        skipped=[SkippedItem(f"export/{chats}", "too large")],
    )
    service = _service(await _engine(tmp_path))
    with pytest.raises(ChatGptExportError) as refused:
        await service.preview(load, source=source, vault="work")
    assert "choose ChatGPT, copy the question" in refused.value.text.render("en")


async def test_as_note_files_memories_under_the_app_folder(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    report = await _service(engine).apply(
        _pasted(STRICT), source="chatgpt", vault="work", options=ImportOptions(destination="note")
    )

    permalinks = [item.permalink for item in report.items]
    assert permalinks[0].startswith("imported/chatgpt/instructions/always-answer-in-german-")
    assert permalinks[2].startswith("imported/chatgpt/personal-details/lives-in-leipzig-")
    note = await engine.read_note(permalinks[0])
    assert note.frontmatter["type"] == "note"
    assert note.body.startswith("[2025-02-11] - Always answer in German")


def test_cli_dry_run_apply_and_rerun(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folder = tmp_path / "export"
    folder.mkdir()
    (folder / "chatgpt.txt").write_text(STRICT, encoding="utf-8")
    vault = tmp_path / "vault"
    runs = []
    for extra in (["--dry-run"], [], []):
        main(["import", "auto", str(folder), "--vault", str(vault), "--json", *extra])
        runs.append(json.loads(capsys.readouterr().out))

    assert [(run["source"], run["created"], run["already_imported"]) for run in runs] == [
        ("chatgpt", 3, 0),
        ("chatgpt", 3, 0),
        ("chatgpt", 0, 3),
    ]
    assert len(list((vault / "inbox").glob("chatgpt-*.md"))) == 3


# --------------------------------------------------------------- prompts


@pytest.mark.parametrize("name", CHAT_SOURCES)
def test_an_answer_that_follows_the_prompt_is_read_strictly(name: str) -> None:
    prompt = _source(name).export_prompt
    assert f'The first line is exactly "palaia-export: {name}".' in prompt
    assert "[YYYY-MM-DD] - memory" in prompt
    answer = (
        f"```\npalaia-export: {name}\n## Personal details\n"
        "[2024-11-03] - Lives in Leipzig.\n[unknown] - Has a dog named Juno.\n"
        "### History\n[2023-05-01] - Lived in Dresden.\n```\n"
        "This is the complete set.\n"
    )
    export = parse_export(answer)
    assert normalize_app(export.app or "") == name
    assert [memory.strict for memory in export.memories] == [True, True, True]
    assert _source(name).detect([_item(answer)]) == 100


@pytest.mark.parametrize("name", CHAT_SOURCES)
def test_the_docs_carry_each_prompt_verbatim(name: str) -> None:
    assert _source(name).export_prompt in DOCS.read_text(encoding="utf-8")
