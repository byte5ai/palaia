"""``about_palaia`` on every memory profile (issue #746).

A connected agent had no source for "what can palaia do with Telegram?": no
tool served the docs, and the public docs were unknown to it. Every memory
profile now answers from the docs site's own page sources, packaged into the
hub, so the answer matches the running version.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
import yaml
from fastmcp import Client

from palaia_hub import __version__
from palaia_hub.gateway import help_tool
from palaia_hub.gateway.build import build_gateway
from palaia_hub.gateway.config import (
    CURATOR_PROFILE_PATH,
    GatewayConfig,
    ProfileConfig,
    VaultMountConfig,
)
from palaia_hub.gateway.fake_vault import FakeVaultService

pytestmark = pytest.mark.anyio

V3_ROOT = Path(__file__).resolve().parents[3]
DOCS = V3_ROOT / "site" / "docs" / "src" / "content" / "docs"


def _server(path: str = "default") -> object:
    config = GatewayConfig(
        vaults=[VaultMountConfig(key="work", name="work")],
        profiles=[ProfileConfig(path=path, vaults=["work"])],
    )
    return build_gateway(config, {"work": FakeVaultService()}).profile_servers[path]


#: The docs site's language folders (issue #746): ``de/telegram.md`` is the
#: German ``telegram`` page.
LANGUAGES = ("de", "es", "fr", "it")


def _doc_pages(language: str | None = None) -> dict[str, str]:
    """Every English page of the docs site, by its address under /docs/, with
    its title — or with the title of its translation into ``language``."""
    pages: dict[str, str] = {}
    for path in DOCS.rglob("*.md"):
        if path.relative_to(DOCS).parts[0] in LANGUAGES:
            continue
        source = DOCS / language / path.relative_to(DOCS) if language else path
        meta = yaml.safe_load(source.read_text(encoding="utf-8").split("---\n")[1])
        relative = path.relative_to(DOCS).with_suffix("")
        parts = (
            [p for p in relative.parts if p != "index"]
            if relative.name == "index"
            else list(relative.parts)
        )
        pages["/".join(parts) or "start"] = meta["title"]
    return pages


async def test_the_overview_lists_every_docs_page_with_its_topic() -> None:
    async with Client(_server()) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
        result = await client.call_tool("about_palaia", {})

    tool = tools["about_palaia"]
    assert tool.annotations is not None and tool.annotations.readOnlyHint is True
    data = result.structured_content
    assert data is not None
    assert data["hub_version"] == __version__ and data["page"] is None
    listed = {entry["topic"]: entry["title"] for entry in data["topics"]}
    assert listed == _doc_pages()
    assert {"telegram", "automations", "marketplace", "connect/clients/claude-ai"} <= set(listed)
    by_topic = {entry["topic"]: entry for entry in data["topics"]}
    assert by_topic["telegram"]["url"] == "https://palaia.byte5.ai/docs/telegram/"
    assert by_topic["start"]["url"] == "https://palaia.byte5.ai/docs/"
    text = result.content[0].text  # type: ignore[union-attr]
    assert text.startswith(f"What palaia {__version__} can do")
    assert "- telegram: Telegram — Talk to your AI tools through your own Telegram bots" in text


@pytest.mark.parametrize(
    "asked", ["telegram", "Telegram", "/docs/telegram/", "https://palaia.byte5.ai/docs/telegram/"]
)
async def test_a_topic_answers_that_page_as_the_docs_have_it(asked: str) -> None:
    async with Client(_server()) as client:
        result = await client.call_tool("about_palaia", {"topic": asked})

    data = result.structured_content
    assert data is not None and data["topic"] == "telegram"
    source = (DOCS / "telegram.md").read_text(encoding="utf-8")
    body = source.split("---\n", 2)[2].strip()
    assert data["page"] == body
    text = result.content[0].text  # type: ignore[union-attr]
    assert text.startswith("# Telegram\n\n") and body in text
    assert text.endswith("also at https://palaia.byte5.ai/docs/telegram/)")


@pytest.mark.parametrize("language", LANGUAGES)
async def test_the_overview_comes_in_the_language_asked_for(language: str) -> None:
    async with Client(_server()) as client:
        result = await client.call_tool("about_palaia", {"language": language})

    data = result.structured_content
    assert data is not None and data["language"] == language
    listed = {entry["topic"]: entry["title"] for entry in data["topics"]}
    assert listed == _doc_pages(language)
    assert set(listed) == set(_doc_pages())
    by_topic = {entry["topic"]: entry for entry in data["topics"]}
    assert by_topic["telegram"]["url"] == f"https://palaia.byte5.ai/docs/{language}/telegram/"
    assert by_topic["start"]["url"] == f"https://palaia.byte5.ai/docs/{language}/"
    assert {entry["language"] for entry in data["topics"]} == {language}


@pytest.mark.parametrize(
    ("asked", "language"),
    [
        ("telegram", "de"),
        ("/docs/de/telegram/", "de-AT"),
        ("https://palaia.byte5.ai/docs/it/telegram/", "IT"),
        ("connect/clients/claude-code-cli", "fr"),
        ("start", "es"),
    ],
)
async def test_a_topic_answers_the_translated_page(asked: str, language: str) -> None:
    async with Client(_server()) as client:
        result = await client.call_tool("about_palaia", {"topic": asked, "language": language})

    data = result.structured_content
    assert data is not None
    locale = language[:2].lower()
    topic = data["topic"]
    relative = "index.md" if topic == "start" else f"{topic}.md"
    if not (DOCS / locale / relative).is_file():
        relative = f"{topic}/index.md"
    source = (DOCS / locale / relative).read_text(encoding="utf-8")
    meta = yaml.safe_load(source.split("---\n")[1])
    body = source.split("---\n", 2)[2].strip()
    # The English anchors the translated headings carry are not part of it.
    assert "{#" in body and "{#" not in data["page"]
    assert data["page"] == re.sub(r"[ \t]*\{#[a-z0-9-]+\}[ \t]*$", "", body, flags=re.MULTILINE)
    assert data["topics"][0]["title"] == meta["title"]
    assert data["topics"][0]["language"] == locale
    text = result.content[0].text  # type: ignore[union-attr]
    assert text.startswith(f"# {meta['title']}\n\n")
    assert f"also at https://palaia.byte5.ai/docs/{locale}/" in text
    assert "Not translated" not in text


async def test_a_language_the_docs_do_not_come_in_gets_english() -> None:
    async with Client(_server()) as client:
        english = await client.call_tool("about_palaia", {"topic": "telegram"})
        other = await client.call_tool("about_palaia", {"topic": "telegram", "language": "pt"})

    assert other.structured_content is not None
    assert other.structured_content["language"] == "en"
    assert other.content[0].text == english.content[0].text  # type: ignore[union-attr]


def test_a_page_not_translated_yet_answers_in_english_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    packaged = tmp_path / "help_docs"
    (packaged / "de").mkdir(parents=True)
    page = "---\ntitle: {title}\ndescription: {description}\n---\n\n{body}\n"
    (packaged / "both.md").write_text(
        page.format(title="Both", description="English.", body="## Hello\n\nEnglish text."),
        encoding="utf-8",
    )
    (packaged / "de" / "both.md").write_text(
        page.format(title="Beide", description="Deutsch.", body="## Hallo {#hello}\n\nDeutsch."),
        encoding="utf-8",
    )
    (packaged / "only.md").write_text(
        page.format(title="Only", description="Not translated.", body="Only English."),
        encoding="utf-8",
    )
    monkeypatch.setattr(help_tool, "_PACKAGED_DOCS", packaged)

    overview = help_tool.help_answer(language="de")
    assert [(t.topic, t.title, t.language) for t in overview.topics] == [
        ("both", "Beide", "de"),
        ("only", "Only", "en"),
    ]
    assert overview.topics[1].url == "https://palaia.byte5.ai/docs/only/"
    translated = help_tool.help_answer("both", "de")
    assert translated.page == "## Hallo\n\nDeutsch."
    fallback = help_tool.help_answer("only", "de")
    assert fallback.page == "Only English." and fallback.language == "de"
    assert help_tool._text(fallback, "only").endswith(
        "also at https://palaia.byte5.ai/docs/only/. "
        "Not translated into 'de' yet: this is the English page)"
    )


@pytest.mark.parametrize(
    ("given", "language"),
    [("de", "de"), ("de-AT", "de"), ("fr_CA", "fr"), (" ES ", "es"), ("pt", "en"), (None, "en")],
)
def test_the_language_is_read_from_its_primary_tag(given: str | None, language: str) -> None:
    assert help_tool.pick_language(given) == language


async def test_an_unknown_topic_gets_the_list_instead_of_an_error() -> None:
    async with Client(_server()) as client:
        result = await client.call_tool("about_palaia", {"topic": "weather"})

    assert not result.is_error
    data = result.structured_content
    assert data is not None and data["topic"] is None and data["page"] is None
    assert len(data["topics"]) == len(_doc_pages())
    assert result.content[0].text.startswith("No docs page is called 'weather'.")  # type: ignore[union-attr]


async def test_the_curator_does_not_get_it() -> None:
    async with Client(_server(CURATOR_PROFILE_PATH)) as client:
        names = {tool.name for tool in await client.list_tools()}
    assert "about_palaia" not in names


def test_a_built_hub_answers_from_its_packaged_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The packaged pages win over a checkout's: they are the ones this
    build carries."""
    packaged = tmp_path / "help_docs"
    packaged.mkdir()
    (packaged / "only.md").write_text(
        "---\ntitle: Only\ndescription: The packaged page.\n---\n\nPackaged text.\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(help_tool, "_PACKAGED_DOCS", packaged)
    answer = help_tool.help_answer("only")
    assert answer.page == "Packaged text." and answer.topic == "only"
    assert [t.topic for t in help_tool.help_answer().topics] == ["only"]


def test_without_any_copy_it_points_at_the_docs_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(help_tool, "_PACKAGED_DOCS", tmp_path / "none")
    monkeypatch.setattr(help_tool, "_SOURCE_DOCS", tmp_path / "none")
    answer = help_tool.help_answer()
    assert answer.topics == []
    assert "https://palaia.byte5.ai/docs/" in help_tool._text(answer, None)


def test_the_hub_packs_the_pages_the_tool_reads() -> None:
    """The packed folders' list (the sdist's force-include, which the
    wheel's build hook follows), the image's COPY and its ignore file, and
    the two places the tool looks all name the same folder."""
    server = V3_ROOT / "server"
    pyproject = tomllib.loads((server / "pyproject.toml").read_text(encoding="utf-8"))
    # The sdist packs it into the package; hatch_build.py gives the wheel
    # that copy, or in the repository this folder (issue #1091).
    force = pyproject["tool"]["hatch"]["build"]["targets"]["sdist"]["force-include"]
    # The client skills (#1074) ship the same way; test_skill_delivery_drift.py
    # checks their entry.
    assert force["../site/docs/src/content/docs"] == "src/palaia_hub/help_docs"
    wheel = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert "custom" in wheel["hooks"]
    assert (server / "hatch_build.py").is_file()
    assert (server / "../site/docs/src/content/docs").resolve() == DOCS
    assert help_tool._SOURCE_DOCS == DOCS
    package = Path(help_tool.__file__).resolve().parents[1]
    assert help_tool._PACKAGED_DOCS == package / "help_docs"
    dockerfile = (V3_ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY v3/site/docs/src/content/docs/ ./site/docs/src/content/docs/" in dockerfile
    # Copied before the step that builds the wheel, next to ./server/.
    assert dockerfile.index("COPY v3/site/docs/src/content/docs/") < dockerfile.rindex(
        "RUN uv sync --frozen --no-dev --no-editable --package palaia"
    )
    assert "COPY v3/server/ ./server/" in dockerfile
    ignore = (V3_ROOT / "deploy" / "Dockerfile.dockerignore").read_text(encoding="utf-8")
    assert "!v3/site/docs/src/content/docs" in ignore.splitlines()


def test_its_name_is_not_an_admin_tools() -> None:
    """Tools named ``palaia_*`` are the admin tools only an allowed app sees
    (SPEC-703); a help tool every app gets must not look like one."""
    from palaia_hub.admin.tools import TOOL_PREFIX

    assert not help_tool.TOOL_NAME.startswith(TOOL_PREFIX)
