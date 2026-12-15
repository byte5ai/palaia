"""A crafted file costs the importers time linear in its size (rc16 review).

A pattern that retries a quantifier from every start position (a leading
``\\s*`` searched for anywhere, a link destination that runs on into the
next link, a nested ``[^)]*&`` before ``[^)]*``) takes time quadratic in the
input. A source maps in a worker thread, but the regex engine holds the GIL,
so one such file stalls the whole hub: 32,000 spaces in front of an
OpenViking memory held a 50 ms timer of the event loop for 2.2 seconds.

Each case maps a crafted file through its source at a size and at
:data:`SIZE_FACTOR` times that size. Linear work grows about SIZE_FACTOR
times; quadratic work SIZE_FACTOR squared. The bound leaves room for timer
noise on a shared runner, not for a quadratic term.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable

import pytest

from palaia_hub.importers import ImportOptions, SourceItem, get_source
from palaia_hub.importers.markdown import first_heading
from palaia_hub.importers.markup import outside_code

#: How much larger the large input is than the small one.
SIZE_FACTOR = 8
#: Linear work grows ~SIZE_FACTOR; quadratic work grows SIZE_FACTOR**2 = 64.
MAX_GROWTH = 2.5 * SIZE_FACTOR
#: Each measurement runs at least this long, so timer noise stays small.
MIN_SECONDS = 0.005
#: The small input's size in characters: big enough that a quadratic term
#: shows, small enough that it stays a few seconds before the fix.
SIZE = 4000

HEX = "0123456789abcdef" * 2


def _map(source: str, items: list[SourceItem]) -> None:
    for _ in get_source(source).map(items, ImportOptions()):
        pass


def _ovpack(memory: str) -> list[SourceItem]:
    manifest = {
        "kind": "openviking.ovpack",
        "format_version": 3,
        "root": {"uri": "viking://user/alex/memories"},
    }
    return [
        SourceItem("_ovpack/manifest.json", json.dumps(manifest).encode()),
        SourceItem("files/entities/organization/acme.md", memory.encode()),
    ]


def _bear(text: str, path: str = "Note.textbundle/text.md") -> list[SourceItem]:
    info = {
        "net.shinyfrog.bear": {"uniqueIdentifier": "ID-1"},
        "type": "net.daringfireball.markdown",
    }
    return [
        SourceItem("Note.textbundle/info.json", json.dumps(info).encode()),
        SourceItem(path, text.encode()),
    ]


def _joplin(body: str, markup: str = "1") -> list[SourceItem]:
    meta = f"id: {HEX}\nparent_id: \nmarkup_language: {markup}\ntype_: 1"
    return [SourceItem(f"{HEX}.md", f"Note\n\n{body}\n\n{meta}".encode())]


def _apple(html: str) -> list[SourceItem]:
    note = {
        "format": "palaia-apple-notes",
        "version": 1,
        "id": "x-coredata://STORE/ICNote/p1",
        "title": "Note",
        "locked": False,
        "html": html,
        "attachments": [],
    }
    return [SourceItem("notes/iCloud/Notes/Note p1.json", json.dumps(note).encode())]


#: case -> (source, the crafted items of about ``n`` characters).
CASES: dict[str, tuple[str, Callable[[int], list[SourceItem]]]] = {
    "openviking: spaces before the memory": (
        "openviking",
        lambda n: _ovpack(" " * n + 'Acme.\n\n<!-- MEMORY_FIELDS\n{"name": "Acme"}\n-->\n'),
    ),
    "openviking: a long run of spaces in the memory": (
        "openviking",
        lambda n: _ovpack(
            "Acme" + " " * n + 'Acme.\n\n<!-- MEMORY_FIELDS\n{"name": "Acme"}\n-->\n'
        ),
    ),
    "bear: a note link with many query parameters": (
        "bear",
        lambda n: _bear("[x](bear://x-callback-url/open-note?" + "&id=a" * (n // 5)),
    ),
    "bear: note links that never close": (
        "bear",
        lambda n: _bear("[x](bear://x-callback-url/open-note?id=a" * (n // 40) + " )"),
    ),
    "bear: asset links that never close": (
        "bear",
        lambda n: _bear("![](assets/" * (n // 10)),
    ),
    "bear: spaces before no size hint": (
        "bear",
        lambda n: _bear("![](assets/a.png)" + " " * n + "x"),
    ),
    "bear: size hints that never close": (
        "bear",
        lambda n: _bear("![](assets/a.png)" + "<!--{" * (n // 5)),
    ),
    "bear: a path of bundle folders": (
        "bear",
        lambda n: _bear("text", path="a.textbundle/" * (n // 13) + "\nx/text.md"),
    ),
    "joplin: item links that never close": (
        "joplin-jex",
        lambda n: _joplin(f"[](:/{HEX}#" * (n // 38)),
    ),
    # One ">" at the end: every "<img" before it is scanned to it again. Without
    # any ">", Python's own HTML parser is quadratic too before 3.12.12
    # (CVE-2025-6069, gh-135462), which this test is not about.
    "joplin: image tags without a source": (
        "joplin-jex",
        lambda n: _joplin("<img " * (n // 5) + ">", markup="2"),
    ),
    "joplin: an image tag with many sources": (
        "joplin-jex",
        lambda n: _joplin("<img " + f'src=":/{HEX}" ' * (n // 10), markup="2"),
    ),
    "apple notes: a picture path of picture links": (
        "apple-notes",
        lambda n: _apple(
            '<div><img src="attachments/' + "![](attachments/" * (n // 16) + ' x"></div>'
        ),
    ),
}


def _seconds(run: Callable[[], None], repeats: int) -> float:
    """The best of three timings of ``repeats`` runs: noise only adds time."""
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        for _ in range(repeats):
            run()
        best = min(best, time.perf_counter() - started)
    return best


@pytest.mark.parametrize("case", list(CASES))
def test_mapping_time_grows_linearly_with_the_file(case: str) -> None:
    source, make = CASES[case]
    small, large = make(SIZE), make(SIZE * SIZE_FACTOR)

    def run_small() -> None:
        _map(source, small)

    def run_large() -> None:
        _map(source, large)

    run_small()  # warm up caches and the regex engine
    repeats = 1
    while _seconds(run_small, repeats) < MIN_SECONDS and repeats < 1024:
        repeats *= 2
    growth = _seconds(run_large, repeats) / _seconds(run_small, repeats)
    assert growth < MAX_GROWTH, (
        f"{case}: mapping took {growth:.1f}x as long for {SIZE_FACTOR}x the input; "
        f"linear work grows about {SIZE_FACTOR}x, so a pattern retries from every position"
    )


def _backtick_runs(n: int) -> str:
    """Runs of 1, 2, 3, … backticks, each followed by ``a``: none closes."""
    parts: list[str] = []
    length = 0
    run = 1
    while length < n:
        parts.append("`" * run + "a")
        length += run + 1
        run += 1
    return "".join(parts)


#: case -> (the shared helper on a crafted note of about ``n`` characters, n).
#: The sizes are smaller than :data:`SIZE` where the old pattern was cubic,
#: so the test stays a few seconds before a fix instead of never ending.
HELPER_CASES: dict[str, tuple[Callable[[int], object], int]] = {
    # issue #909: the lazy heading text and two \s* split a run of spaces.
    "first_heading: a long run of spaces in a heading": (
        lambda n: first_heading("# a" + " " * n + "b"),
        150,
    ),
    # issue #909: each backtick of an unclosed run searched to the end.
    "outside_code: backtick runs that never close": (
        lambda n: outside_code(_backtick_runs(n), str.upper),
        SIZE,
    ),
    # a backtick fence followed later by a backtick: each shorter run rescanned.
    "outside_code: a line of backticks with one more at its end": (
        lambda n: outside_code("`" * n + "a`", str.upper),
        SIZE,
    ),
}


@pytest.mark.parametrize("case", list(HELPER_CASES))
def test_shared_markdown_helpers_take_linear_time(case: str) -> None:
    helper, size = HELPER_CASES[case]

    def run_small() -> None:
        helper(size)

    def run_large() -> None:
        helper(size * SIZE_FACTOR)

    run_small()
    repeats = 1
    while _seconds(run_small, repeats) < MIN_SECONDS and repeats < 1024:
        repeats *= 2
    growth = _seconds(run_large, repeats) / _seconds(run_small, repeats)
    assert growth < MAX_GROWTH, (
        f"{case}: took {growth:.1f}x as long for {SIZE_FACTOR}x the input; "
        f"linear work grows about {SIZE_FACTOR}x"
    )
