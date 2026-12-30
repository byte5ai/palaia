"""Shared mapping helpers: permalinks, titles, timestamps (SPEC-111 import core)."""

from __future__ import annotations

import unicodedata
from datetime import UTC, date, datetime
from typing import Any

import pytest

from palaia_hub.importers import ImportOptions, SourceItem
from palaia_hub.importers.compose import (
    address_title,
    build_item,
    capture_permalink,
    content_digest,
    identity_digest,
    import_permalink,
    source_title,
)
from palaia_hub.importers.models import MappedNote
from palaia_hub.importers.timestamps import normalize_time, source_times
from palaia_hub.vault import permalink as pl

# ------------------------------------------------------------- permalinks


def test_import_permalink_is_deterministic_and_under_the_source_folder() -> None:
    first = import_permalink("obsidian", "Projects/API Gateway.md")
    assert first == import_permalink("obsidian", "Projects/API Gateway.md")
    assert first.startswith("imported/obsidian/projects/api-gateway-")
    assert pl.is_canonical(first)


def test_import_permalink_keeps_paths_apart_that_slugify_alike() -> None:
    names = ["Notes/Foo Bar.md", "notes/foo-bar.md", "notes/foo_bar.md"]
    assert len({import_permalink("md", name) for name in names}) == 3


@pytest.mark.parametrize(
    "path",
    [
        "memory/2026-12-08.md",
        "journals/2026_12_08.md",
        "releases/v2.1/notes 2026-05.md",
        "rooms/room-1234.md",
        "1234/56.md",
    ],
)
def test_import_permalink_is_volatility_free(path: str) -> None:
    permalink = import_permalink("openclaw", path)
    assert pl.volatility_violations(permalink) == []
    assert pl.is_canonical(permalink)


def test_dated_files_differ_by_their_identity_digest() -> None:
    one = import_permalink("openclaw", "memory/2026-12-08.md")
    two = import_permalink("openclaw", "memory/2026-12-09.md")
    assert one != two
    assert one.startswith("imported/openclaw/memory/8-december-2026-")


def test_key_sets_identity_and_path_only_the_readable_part() -> None:
    by_key = import_permalink("notion", "Page.md", key="Page 0123abcd.md")
    assert by_key != import_permalink("notion", "Page.md")
    assert by_key.startswith("imported/notion/page-")


def test_capture_permalink_lives_in_the_inbox() -> None:
    permalink = capture_permalink("claude-ai", "export.txt#3", "Prefers dark mode since 2025-01")
    assert permalink.startswith("inbox/claude-ai-prefers-dark-mode-since-")
    assert pl.volatility_violations(permalink) == []


# ----------------------------------------------------------------- titles


@pytest.mark.parametrize(
    ("title", "spelled"),
    [
        ("Release 3.1.0-rc4 on 2026-12-29", "Release on 29 December 2026"),
        ("2026-12-08: Standup", "8 December 2026: Standup"),
        ("Log 2026-12-08T09:30:00Z start", "Log 8 December 2026 start"),
        ("Plan 2026-11", "Plan November 2026"),
        ("Part 2026-99-01 x", "Part x"),
    ],
)
def test_a_date_inside_a_title_is_spelled_out_in_the_address(title: str, spelled: str) -> None:
    assert address_title(title, fallback="x") == spelled


@pytest.mark.parametrize(
    "title", ["API Gateway", "Standup 2026-12-08", "1.5", "2026-03-05", "Proj/v1.2/Plan", "…"]
)
def test_a_title_is_the_sources_own(title: str) -> None:
    assert source_title(title, fallback="x") == title


def test_only_an_item_without_a_title_gets_one() -> None:
    assert source_title(" ", fallback="Untitled") == "Untitled"
    assert address_title("", fallback="Untitled") == "Untitled"
    assert address_title("1.5", fallback="Imported entry") == "Imported entry"


@pytest.mark.parametrize(
    ("title", "spelled"),
    [
        ("2026-03-05", "5 March 2026"),
        ("2026.03.05", "5 March 2026"),
        ("05.03.2026", "5 March 2026"),
        ("2026-11", "November 2026"),
        ("2026-13-40", "x"),  # no such day
    ],
)
def test_a_title_that_is_only_a_date_is_spelled_out(title: str, spelled: str) -> None:
    assert address_title(title, fallback="x") == spelled
    assert pl.volatility_violations(spelled) == []


def test_a_token_that_a_full_stop_hides_is_cut_too() -> None:
    title = "Moved from Postgres 14.2 to 16.1."
    assert address_title(title, fallback="x") == "Moved from Postgres to"
    assert address_title(title, fallback="x", sentence=True) == "Moved from Postgres … to …"


def test_a_title_in_another_script_survives_the_cut() -> None:
    assert address_title("Встреча 2026-11-20", fallback="x") == "Встреча 20 November 2026"


@pytest.mark.parametrize(
    ("fact", "shown"),
    [
        ("Rent rose from 3.5% to 4.5% in Berlin", "Rent rose from … to … in Berlin"),
        ("192.168.0.1 is the router", "… is the router"),
        ("Pays $19.99 since 2026-03-05T10:30:00Z", "Pays … since 5 March 2026"),
        ("Away 2026-03-05 - 2026-03-09 in Rome", "Away 5 March 2026 - 9 March 2026 in Rome"),
        ("Runs 3.0.0-rc5 on 1.5GB", "Runs … on …"),
        ("1.5 - 2.5", "Imported X entry"),
    ],
)
def test_a_capture_says_the_fact_and_only_its_address_is_cut(fact: str, shown: str) -> None:
    capture = _titled(fact, destination="capture")
    assert capture.title == fact
    assert f"- [entity] {fact}\n" in capture.body
    assert address_title(fact, fallback="Imported X entry", sentence=True) == shown
    assert pl.volatility_violations(capture.permalink) == []


def test_a_namespace_level_that_was_only_a_token_leaves_no_slash() -> None:
    assert address_title("Proj/v1.2", fallback="x") == "Proj"
    assert address_title("Proj/v1.2/Plan", fallback="x") == "Proj/Plan"


@pytest.mark.parametrize(
    ("folder", "segments"),
    [
        ("2026", "2026"),
        ("2026-11", "2026/11"),
        ("2026-11-20", "2026/11/20"),
        ("20.11.2026", "2026/11/20"),
        ("v1.2", "version-1-2"),
        ("Sprint 2026-11", "sprint-2026-november"),
        ("Sprint 2026-11-20", "sprint-2026-november-20"),
        ("Season 2019-20", "season-2019-to-20"),
        (unicodedata.normalize("NFD", "Größe"), "groesse"),
    ],
)
def test_a_folder_keeps_the_date_or_version_that_tells_it_apart(folder: str, segments: str) -> None:
    permalink = import_permalink("obsidian", f"{folder}/Plan.md")
    assert permalink.rsplit("/", 1)[0] == f"imported/obsidian/{segments}"
    assert pl.volatility_violations(permalink) == []
    assert pl.is_canonical(permalink)


def test_folders_whose_names_do_not_fit_a_slug_stay_apart() -> None:
    long = "a very long folder name that goes on and on until the slug has to be cut "
    names = ["日本語", "Привет", f"{long}one", f"{long}two"]
    folders = {import_permalink("obsidian", f"{name}/Plan.md").split("/")[2] for name in names}
    assert len(folders) == len(names)


# ------------------------------------------------------------- timestamps


@pytest.mark.parametrize(
    ("raw", "value", "ambiguous"),
    [
        ("2026-12-08T10:30:00+02:00", "2026-12-08T08:30:00Z", False),
        ("2026-12-08T08:30:00Z", "2026-12-08T08:30:00Z", False),
        (datetime(2026, 12, 8, 8, 30, tzinfo=UTC), "2026-12-08T08:30:00Z", False),
        ("2026-12-08 10:30", "2026-12-08T10:30:00Z", True),
        ("2026-12-08", "2026-12-08T00:00:00Z", True),
        (date(2026, 12, 8), "2026-12-08T00:00:00Z", True),
        ("2026/12/08", "2026-12-08T00:00:00Z", True),
        (1_609_459_200_000, "2021-01-01T00:00:00Z", False),
        (1_609_459_200, "2021-01-01T00:00:00Z", False),
        ("Tue, 08 Dec 2026 10:30:00 +0100", "2026-12-08T09:30:00Z", False),
        ("last Tuesday", None, False),
        (True, None, False),
    ],
)
def test_normalize_time(raw: object, value: str | None, ambiguous: bool) -> None:
    assert normalize_time(raw) == (value, ambiguous)


MTIME = datetime(2026, 1, 1, tzinfo=UTC)


def _item(path: str = "notes/a.md") -> SourceItem:
    return SourceItem(path=path, content=b"x", mtime=MTIME)


def test_frontmatter_time_wins_over_everything() -> None:
    times = source_times(
        _item("memory/2026-12-08.md"),
        {"created": "2025-05-05T05:05:05Z", "updated": "2025-06-06T06:06:06Z"},
        tool_created=("filed_at", "2024-01-01T00:00:00Z"),
    )
    assert times.created is not None and times.created.value == "2025-05-05T05:05:05Z"
    assert times.created.origin == "frontmatter:created"
    assert times.updated is not None and times.updated.value == "2025-06-06T06:06:06Z"


def test_order_is_tool_field_then_filename_then_mtime() -> None:
    tool = source_times(_item("memory/2026-12-08.md"), {}, tool_created=("filed_at", 1_609_459_200))
    assert tool.created is not None and tool.created.origin == "tool:filed_at"

    named = source_times(_item("memory/2026-12-08.md"))
    assert named.created is not None
    assert (named.created.value, named.created.origin) == ("2026-12-08T00:00:00Z", "filename")
    assert named.created.original == "2026-12-08"

    plain = source_times(_item("notes/plain.md"))
    assert plain.created is not None
    assert (plain.created.value, plain.created.origin) == ("2026-01-01T00:00:00Z", "mtime")


def test_unreadable_time_is_kept_and_the_order_moves_on() -> None:
    times = source_times(_item("notes/a.md"), {"created": "sometime last spring"})
    assert times.created is not None and times.created.origin == "mtime"
    assert times.unparsed == {"frontmatter:created": "sometime last spring"}
    assert times.provenance()["unparsed_times"] == {"frontmatter:created": "sometime last spring"}


def test_ambiguous_time_keeps_the_original_in_provenance() -> None:
    times = source_times(_item(), {"date": "2025-03-04 09:00"})
    assert times.created is not None and times.created.value == "2025-03-04T09:00:00Z"
    assert times.provenance()["created_original"] == "2025-03-04 09:00"


def test_updated_never_predates_created() -> None:
    times = source_times(_item(), {"created": "2026-06-01T00:00:00Z"})
    # Updated falls back to the mtime (January), before the creation.
    assert times.updated == times.created


def test_a_guessed_creation_time_never_moves_a_stated_last_change() -> None:
    """Issue #764: only ``modified`` in the frontmatter, and the file was
    zipped in December 2026. The mtime is a guess for the creation; it must
    not become the last change and skew recency."""
    item = SourceItem(
        path="notes/a.md", content=b"x", mtime=datetime(2026, 12, 3, 8, 0, tzinfo=UTC)
    )
    times = source_times(item, {"modified": "2025-01-01T00:00:00Z"})
    assert times.updated is not None and times.created is not None
    assert (times.updated.value, times.updated.origin) == (
        "2025-01-01T00:00:00Z",
        "frontmatter:modified",
    )
    # Created no later than the change, and marked as derived from it.
    assert (times.created.value, times.created.origin) == ("2025-01-01T00:00:00Z", "updated")
    assert times.provenance() == {"created_from": "updated"}

    # A date in the file name is a guess as well; a tool's own field is not.
    named = source_times(
        _item("journal/2026-12-08.md"), tool_updated=("updated_at", "2026-11-20T10:15:00Z")
    )
    assert named.updated is not None and named.updated.value == "2026-11-20T10:15:00Z"
    assert named.created is not None and named.created.value == "2026-11-20T10:15:00Z"


def test_two_stated_times_that_contradict_keep_the_creation() -> None:
    times = source_times(
        _item(), {"created": "2026-06-01T00:00:00Z", "modified": "2025-01-01T00:00:00Z"}
    )
    assert times.created is not None and times.created.value == "2026-06-01T00:00:00Z"
    assert times.updated == times.created


# ------------------------------------------------------------- build_item


def test_build_item_note_carries_provenance_and_times() -> None:
    item = _item("projects/Gateway.md")
    note = build_item(
        "obsidian",
        label="Obsidian",
        path=item.path,
        title="Gateway",
        body="Fronts every service.",
        options=ImportOptions(exported_at="2026-12-01T00:00:00Z"),
        tags=["infra"],
        times=source_times(item, {"created": "2025-01-01T00:00:00Z"}),
    )
    assert note.destination == "note"
    assert note.permalink == import_permalink("obsidian", "projects/Gateway.md")
    assert note.frontmatter["import"] == {
        "source": "obsidian",
        "source_path": "projects/Gateway.md",
        "exported": "2026-12-01T00:00:00Z",
        "updated_from": "mtime",
        "content_digest": content_digest("Fronts every service."),
    }
    assert note.identity == identity_digest("obsidian", "projects/Gateway.md")
    assert note.permalink.endswith(f"-{note.identity}")
    assert note.created is not None and note.created.value == "2025-01-01T00:00:00Z"


def test_build_item_capture_has_the_inbox_shape() -> None:
    capture = build_item(
        "chatgpt",
        label="ChatGPT",
        path="memories.txt",
        key="memories.txt#line-4",
        title="Prefers short answers",
        body="User prefers short answers.\nSecond line kept.",
        options=ImportOptions(),
        destination="capture",
    )
    assert capture.destination == "capture"
    assert capture.permalink.startswith("inbox/chatgpt-prefers-short-answers-")
    assert capture.frontmatter["type"] == "capture"
    assert capture.frontmatter["status"] == "uncurated"
    assert "- [entity] Prefers short answers" in capture.body
    assert "- [why] Imported from ChatGPT; unreviewed." in capture.body
    assert "- [raw] User prefers short answers.\n  Second line kept.\n" in capture.body
    assert "- [source] ChatGPT import, memories.txt" in capture.body
    assert capture.frontmatter["import"]["source_key"] == "memories.txt#line-4"


def _titled(title: str, **more: Any) -> MappedNote:
    return build_item(
        "x", label="X", path="a.md", title=title, body="", options=ImportOptions(), **more
    )


def test_a_note_keeps_its_title_and_gets_nothing_added_for_it() -> None:
    note = _titled("Release v2.1", frontmatter={"aliases": ["The release"]})
    assert note.title == "Release v2.1"
    assert note.frontmatter["aliases"] == ["The release"]
    assert note.body == ""
    assert "aliases" not in _titled("Release v2.1").frontmatter


def test_a_tag_of_several_words_stays_one_tag() -> None:
    """As ``#to read`` in a text it would be the tag ``to`` (issue #1342)."""
    for destination, kept in (("note", []), ("capture", ["inbox"])):
        item = _titled("A", tags=["To read", "Q4", " To  read "], destination=destination)
        assert item.frontmatter["tags"] == [*kept, "To-read", "Q4"]


def test_build_item_refuses_engine_owned_keys() -> None:
    with pytest.raises(ValueError, match="import core"):
        build_item(
            "x",
            label="X",
            path="a.md",
            title="A",
            body="",
            options=ImportOptions(),
            frontmatter={"created": "2020"},
        )
