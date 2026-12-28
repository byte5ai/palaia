"""The migration guide for agents stays true to the importers (issue #744).

The guide is a general part (``palaia_hub/importers/migration_guide.md``) and
one page per source that has its own export steps
(``palaia_hub/importers/guide_sources/<source>.md``, issue #742). It reaches
agents three ways: the hub's ``migration_guide`` resource (all of it), its
``import_guide`` tool (the general part, plus a page with ``source``), and
the ``palaia-migrate`` skill (the general part). These tests hold it to what
the hub really does, so a guide that drifts fails here instead of in a
user's chat:

- its source table names every registered source (``SOURCE_MODULES``) as
  ``supported`` and nothing else, so the PR that registers a source also
  tells agents and people about it, and the guide never promises one that
  palaia cannot import;
- every page belongs to a supported source whose row says **its steps**,
  and every such row has its page;
- the chat-app export prompts are the sources' own, the export commands are
  the ones ``docs/import-mappings.md`` documents, and the limits it quotes
  are the import core's;
- the paths it gives an AI tool's files keep two folders' files apart, so
  importing the user's folder and a project one after the other loses none;
- the skill carries the general part verbatim, and the docs site's "Bring your
  existing memory" page lists the same sources with the same status.

After editing the guide, rewrite the skill's body from it with::

    PALAIA_UPDATE_GUIDE=1 uv run pytest server/tests/importers/test_migration_guide.py
"""

from __future__ import annotations

import http.server
import os
import re
import shutil
import subprocess
import textwrap
import threading
from pathlib import Path

import pytest

from palaia_hub.importers import (
    BATCH_LIMITS,
    CLI_LIMITS,
    JOB_LIMITS,
    ImportService,
    items_from_batch,
    registry,
)
from palaia_hub.importers.chat_memory import ChatMemorySource
from palaia_hub.importers.guide import general_guide, migration_guide, source_pages
from palaia_hub.vault.engine import VaultEngine

V3 = Path(__file__).resolve().parents[3]
SKILL_PATH = V3 / "clients" / "skills" / "palaia-migrate" / "SKILL.md"
DOCS_PAGE = V3 / "site" / "docs" / "src" / "content" / "docs" / "bring-your-memory.md"
MAPPINGS = V3 / "docs" / "import-mappings.md"
UPDATE = os.environ.get("PALAIA_UPDATE_GUIDE") == "1"

#: Sources whose page gives an export command (a script or a shell loop).
COMMAND_SOURCES = (
    "mempalace",
    "mem0",
    "zep",
    "graphiti",
    "supermemory",
    "honcho",
    "hindsight",
    "openclaw-lancedb",
    "openviking",
    "holographic",
    "openclaw-intents",
)
#: The statuses the guide's table may give a source.
STATUSES = frozenset({"supported", "on demand", "no way out"})
_GB = 1024 * 1024 * 1024
_MB = 1024 * 1024

_FRONTMATTER_RE = re.compile(r"\A(---\n.*?\n---\n)(.*)\Z", re.DOTALL)
_FENCE_RE = re.compile(r"^```(?P<info>[^\n]*)\n(?P<body>.*?)^```$", re.MULTILINE | re.DOTALL)
_SOURCE_CELL_RE = re.compile(r"^`(?P<name>[a-z0-9]+(?:-[a-z0-9]+)*)`$")


def _section(text: str, heading: str) -> str:
    """The body of the ``## heading`` section, up to the next ``## ``."""
    start = text.index(f"\n## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def _rows(text: str, header: str) -> list[list[str]]:
    """The cells of every row of the Markdown table whose header row starts
    with ``header``, in order."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(header))
    rows: list[list[str]] = []
    for line in lines[start + 2 :]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def _guide_rows() -> list[tuple[str | None, list[str]]]:
    """``(source name or None, cells)`` per row of the guide's source table."""
    rows = []
    for cells in _rows(_section(general_guide(), "Sources"), "| Source | Status |"):
        match = _SOURCE_CELL_RE.match(cells[2]) if len(cells) > 2 else None
        rows.append((match.group("name") if match else None, cells))
    return rows


def _guide_table() -> list[tuple[str, str, str | None]]:
    """``(source label, status, source name or None)`` per row of the guide's
    source table."""
    entries: list[tuple[str, str, str | None]] = []
    for cells in _rows(_section(migration_guide(), "Sources"), "| Source | Status |"):
        assert len(cells) == 5, f"a source row needs five cells: {cells}"
        label, status, name_cell = cells[0], cells[1], cells[2]
        match = _SOURCE_CELL_RE.match(name_cell)
        entries.append((label, status, match.group("name") if match else None))
    return entries


# ------------------------------------------------------------------ sources


def test_every_row_has_a_known_status_and_a_source_name_where_one_exists() -> None:
    entries = _guide_table()
    assert len(entries) >= len(registry.SOURCE_MODULES)
    for label, status, name in entries:
        assert status in STATUSES, f"{label}: unknown status {status!r}"
        if status == "supported":
            assert name, f"{label}: a supported source names its `source`"
        else:
            assert name is None, f"{label}: a source that cannot be imported has no name"


def test_every_registered_source_is_supported_and_nothing_else_is() -> None:
    registered = set(registry.source_names())
    supported = {name for _, status, name in _guide_table() if status == "supported"}
    assert registered - supported == set(), "registered but not supported in the guide"
    assert supported - registered == set(), "supported in the guide but not registered"


def test_every_source_page_belongs_to_a_row_that_points_to_it() -> None:
    pages = set(source_pages())
    rows = {name: cells for name, cells in _guide_rows() if name is not None}
    pointing = {name for name, cells in rows.items() if "its steps" in " ".join(cells)}
    assert pages - set(rows) == set(), "a page whose name is no `source` in the table"
    assert pages - pointing == set(), "a page its table row does not point to"
    assert pointing - pages == set(), "a row that points to steps no page has"
    for name, page in source_pages().items():
        assert page.startswith("## "), f"guide_sources/{name}.md starts with a ## heading"
        prose = _FENCE_RE.sub("", page)
        assert "\n## " not in prose, f"guide_sources/{name}.md is one section"


def test_each_chat_apps_page_carries_its_export_prompt_verbatim() -> None:
    chat_sources = [s for s in registry.sources().values() if isinstance(s, ChatMemorySource)]
    assert chat_sources
    for source in chat_sources:
        page = source_pages()[source.name]
        blocks = [m.group("body") for m in _FENCE_RE.finditer(page)]
        assert f"{source.export_prompt}\n" in blocks, f"{source.name}: prompt differs"


def test_every_export_command_is_the_one_the_mapping_doc_documents() -> None:
    # The mapping doc indents its blocks inside list items: compare dedented.
    documented = {
        textwrap.dedent(body)
        for _, body in re.findall(
            r"^( *)```(?:bash|python)\n(.*?)^\1```$",
            MAPPINGS.read_text(encoding="utf-8"),
            re.MULTILINE | re.DOTALL,
        )
    }
    for name in COMMAND_SOURCES:
        commands = [
            m.group("body")
            for m in _FENCE_RE.finditer(source_pages()[name])
            if m.group("info").strip() in {"bash", "python"}
        ]
        assert commands, f"{name}: its page gives the export command"
    commands = [
        m.group("body")
        for m in _FENCE_RE.finditer(migration_guide())
        if m.group("info").strip() in {"bash", "python"}
    ]
    for command in commands:
        assert command in documented, command


def test_the_general_part_carries_no_source_steps() -> None:
    """The skill is the general part: a script there would grow it with every
    source instead of going to the source's page."""
    infos = {m.group("info").strip() for m in _FENCE_RE.finditer(general_guide())}
    assert infos & {"bash", "python", "text"} == set(), infos


def test_the_limits_the_guide_quotes_are_the_import_cores() -> None:
    guide = " ".join(migration_guide().split())
    batch = (
        f"at most {BATCH_LIMITS.max_items} files and "
        f"{BATCH_LIMITS.max_total_bytes // _MB} MB per call, "
        f"{BATCH_LIMITS.max_item_bytes // _MB} MB per file"
    )
    # The dashboard's import is a job (issue #782): the job's caps.
    upload = (
        f"one zip or export file up to {JOB_LIMITS.max_total_bytes // _GB} GB, as long as the "
        f"palaia server has the disk space; at most {JOB_LIMITS.max_item_bytes // _MB} MB per "
        f"file in a zip, an Evernote .enex or a Roam graph up to "
        f"{JOB_LIMITS.max_stream_bytes // _GB} GB"
    )
    assert batch in guide
    assert upload in guide
    assert f"an .enex up to {CLI_LIMITS.max_stream_bytes // _GB} GB is read note by note" in guide
    assert f"shell (up to {CLI_LIMITS.max_stream_bytes // _GB} GB, read page by page)" in guide


# ------------------------------------------------------------------- paths

#: "`~/<path on disk>` is `<path to send>`": the guide's path examples.
_PATH_EXAMPLE_RE = re.compile(r"`~/(?P<home>[^`]+)`\s+is\s+`(?P<path>[^`]+)`")
#: "`/<path on disk>` is `<path to send>`": a file outside the home folder.
_ROOT_EXAMPLE_RE = re.compile(r"`/(?P<disk>[^`]+)`\s+is\s+`(?P<path>[^`]+)`")


@pytest.mark.anyio
async def test_the_guides_ai_tool_paths_keep_two_folders_files_apart(tmp_path: Path) -> None:
    # The user's CLAUDE.md and a project's, sent in separate calls with the
    # paths the guide gives, are two notes. Sent with paths from each folder
    # (both `CLAUDE.md`), the second was reported as imported before.
    examples = [
        (match.group("home"), match.group("path"))
        for match in _PATH_EXAMPLE_RE.finditer(migration_guide())
    ]
    for home, path in examples:
        assert home == path or home.endswith(f"/{path}"), (home, path)
    claude_md = sorted({path for home, path in examples if home.endswith("CLAUDE.md")})
    assert len(claude_md) >= 2, "the guide gives the paths of two folders' CLAUDE.md"

    engine = VaultEngine(tmp_path / "vault", "t")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    service = ImportService(engine_for, limits=BATCH_LIMITS)
    for path in claude_md:
        load = items_from_batch([(path, f"# Instructions in {path}\n".encode(), None)])
        report = await service.apply(load, source="claude-code", vault="t")
        assert [(item.source_path, item.outcome) for item in report.items] == [(path, "created")]


@pytest.mark.anyio
async def test_a_project_outside_the_home_folder_keeps_its_own_path(tmp_path: Path) -> None:
    """Comment on issue #769: with home ``/home/u``, both
    ``/home/u/code/app/CLAUDE.md`` and ``/code/app/CLAUDE.md`` were sent as
    ``code/app/CLAUDE.md``, and the second was left out as imported before."""
    [(disk, outside)] = [
        (match.group("disk"), match.group("path"))
        for match in _ROOT_EXAMPLE_RE.finditer(migration_guide())
    ]
    home = {
        match.group("home"): match.group("path")
        for match in _PATH_EXAMPLE_RE.finditer(migration_guide())
    }
    inside = home[disk]  # the same project path, once inside the home folder
    assert outside != inside

    engine = VaultEngine(tmp_path / "vault", "t")
    await engine.open()

    async def engine_for(_name: str) -> VaultEngine:
        return engine

    service = ImportService(engine_for, limits=BATCH_LIMITS)
    titles = []
    for path in (inside, outside):
        load = items_from_batch([(path, b"Run the tests first.\n", None)])
        report = await service.apply(load, source="claude-code", vault="t")
        assert [(item.source_path, item.outcome) for item in report.items] == [(path, "created")]
        titles.append((await engine.read_note(report.items[0].permalink)).title)
    assert titles == [
        "Claude Code instructions for code/app",
        "Claude Code instructions for /code/app",
    ]


# ------------------------------------------------------------------- skill


def test_the_skill_carries_the_general_part_verbatim() -> None:
    text = SKILL_PATH.read_text(encoding="utf-8")
    match = _FRONTMATTER_RE.match(text)
    assert match is not None, "palaia-migrate/SKILL.md has no frontmatter"
    expected = f"\n{general_guide()}"
    if UPDATE and match.group(2) != expected:
        SKILL_PATH.write_text(match.group(1) + expected, encoding="utf-8")
        pytest.skip("rewrote palaia-migrate/SKILL.md from the guide: review the diff")
    assert match.group(2) == expected, (
        "palaia-migrate/SKILL.md differs from the guide; rewrite it with "
        "PALAIA_UPDATE_GUIDE=1 (see this module's docstring)"
    )


# --------------------------------------------------------------- docs page


def _docs_table() -> list[tuple[str, str]]:
    text = DOCS_PAGE.read_text(encoding="utf-8")
    entries: list[tuple[str, str]] = []
    for cells in _rows(text, "| Source | Status |"):
        assert len(cells) == 3, f"a docs row needs three cells: {cells}"
        entries.append((cells[0], cells[1].lower()))
    return entries


def test_the_docs_page_lists_every_source_with_the_guides_status() -> None:
    guide = sorted((label, status) for label, status, _ in _guide_table())
    assert sorted(_docs_table()) == guide


def test_the_docs_page_says_the_easiest_way_is_to_ask_an_ai() -> None:
    text = DOCS_PAGE.read_text(encoding="utf-8")
    assert "bring my old memory into palaia" in text
    assert "Hol mein altes Gedächtnis nach palaia" in text


def _commands(name: str) -> list[str]:
    return [
        m.group("body")
        for m in _FENCE_RE.finditer(source_pages()[name])
        if m.group("info").strip() in {"bash", "python"}
    ]


@pytest.mark.parametrize("name", ["honcho", "supermemory", "openclaw-intents"])
def test_an_export_request_has_a_deadline(name: str) -> None:
    """rc16 review (#905): a server that accepts the connection and never
    answers left the export waiting for ever."""
    script = "\n".join(_commands(name))
    calls = re.findall(r"urlopen\([^)]*\)|\bcurl\b[^|>]*", script)
    assert calls, name
    for call in calls:
        assert "timeout=" in call or "--max-time" in call, call


def test_the_gateway_token_is_no_curl_argument(tmp_path: Path) -> None:
    """rc16 review (#905): ``-H "Authorization: Bearer $token"`` put the token
    in curl's process arguments, readable by every user of the computer. The
    command sends it through curl's input and the Gateway still receives it."""
    if shutil.which("curl") is None or shutil.which("bash") is None:
        pytest.skip("needs curl and bash")
    (script,) = _commands("openclaw-intents")
    assert not re.search(r"curl[^|]*\$token", script, re.DOTALL)
    received: list[str | None] = []

    class Gateway(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            received.append(self.headers.get("Authorization"))
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            body = b'{"ok": true, "result": {"details": {"intents": []}}}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Gateway)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(tmp_path),
            "OPENCLAW_GATEWAY_TOKEN": "dummy-token",
            "OPENCLAW_GATEWAY_PORT": str(server.server_address[1]),
        }
        done = subprocess.run(
            ["bash", "-c", script], cwd=tmp_path, env=env, timeout=60, capture_output=True
        )
    finally:
        server.shutdown()
    assert done.returncode == 0, done.stderr
    assert received == ["Bearer dummy-token"]
    assert (tmp_path / "openclaw-intents" / "main.json").read_bytes().startswith(b'{"ok": true')
