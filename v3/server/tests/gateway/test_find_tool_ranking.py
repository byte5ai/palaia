"""``find_tool``'s ranking (SPEC-305 #4): a query that names a tool finds
it ahead of tools whose descriptions merely repeat the same words (#1071)."""

from __future__ import annotations

from fastmcp.tools.base import Tool

from palaia_hub.gateway.semantic_routing import _score


def _tool(name: str, description: str) -> Tool:
    def run() -> None:
        return None

    return Tool.from_function(run, name=name, description=description)


STATUS = _tool("palaia_status", "Is palaia running, which version, what needs a restart.")
WORDY = _tool(
    "work_memory_import_session_apply",
    "Apply an import into palaia. palaia keeps the status of each note; palaia "
    "never needs a restart for it, and palaia says so.",
)
ABOUT = _tool("about_palaia", "What palaia is. palaia, palaia, palaia: a memory hub.")


def _ranked(query: str, *tools: Tool) -> list[str]:
    return [t.name for t in sorted(tools, key=lambda t: _score(query, t), reverse=True)]


def test_a_query_naming_the_tool_ranks_it_first() -> None:
    for query in ("palaia status restart settings", "palaia_status", "status"):
        assert _ranked(query, WORDY, ABOUT, STATUS)[0] == "palaia_status", query


def test_repeating_a_word_in_the_description_earns_nothing() -> None:
    assert _score("palaia", WORDY) == _score("palaia", _tool("x", "about palaia"))


def test_a_word_in_the_name_counts_more_than_one_in_the_description() -> None:
    assert _score("restart", _tool("palaia_restart", "Start it again.")) > _score("restart", STATUS)


def test_a_part_of_the_name_as_written_still_finds_it() -> None:
    search = _tool("work_memory_search", "Search notes.")
    assert _ranked("memory_search", WORDY, STATUS, search)[0] == "work_memory_search"


def test_a_short_word_matches_whole_words_only() -> None:
    assert _score("to", _tool("x", "a tool")) == 0
    assert _score("setting", _tool("x", "change settings")) == 1


def test_a_query_in_a_script_without_spaces_finds_its_words_inside_a_phrase() -> None:
    """#1092: the description "搜索笔记" is one run of letters; "搜索"
    (search) and "笔记" (notes) are still found in it, as written."""
    search = _tool("work_memory_search", "搜索笔记。")
    assert _score("搜索", search) == 1
    assert _score("笔记", search) == 1
    assert _ranked("搜索", STATUS, WORDY, search)[0] == "work_memory_search"
    assert _score("搜索", _tool("x", "Search notes.")) == 0


def test_words_in_other_latin_scripts_count_whole() -> None:
    """#1092: "über" and "änderung" are words, not the bare "ber"."""
    notes = _tool("x", "Notizen über Änderungen")
    assert _score("über", notes) == 1
    assert _score("Änderung", notes) == 1
    assert _score("ber", notes) == 0
