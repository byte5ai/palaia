"""The shared Markdown helpers keep their meaning in their linear form (#909)."""

from __future__ import annotations

import pytest

from palaia_hub.importers.markdown import first_heading
from palaia_hub.importers.markup import outside_code


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a `b` c", "A `b` C"),
        # a span closes only with a run of the same length
        ("a ``b`c`` d", "A ``b`c`` D"),
        # an unclosed run is text; a later span still counts
        ("```a`` b `c` d", "```A`` B `c` D"),
        # a run inside a longer one never opens a span (CommonMark)
        ("x ```a`` y", "X ```A`` Y"),
        ("a `b\nc` d", "A `b\nc` D"),
        ("```\ncode `x`\n```\nafter", "```\ncode `x`\n```\nAFTER"),
        # a fence's info string holds no backtick: this is inline code
        ("```x``` y", "```x``` Y"),
        ("- ```py\nz\n```\nw", "- ```py\nz\n```\nW"),
    ],
)
def test_outside_code_leaves_code_spans_and_fences_alone(text: str, expected: str) -> None:
    assert outside_code(text, str.upper) == expected


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("# Title", "Title"),
        ("#   Title  ", "Title"),
        ("# Title ##", "Title"),
        ("# Title#", "Title"),
        ("# a   b ", "a   b"),
        ("#\tTabbed", "Tabbed"),
        ("# ##", "#"),
        ("#  ", ""),
        ("# ", None),
        ("#Title", None),
        ("## Second level", None),
        ("text\n# Later", "Later"),
        ("```\n# in code\n```\n# Real", "Real"),
    ],
)
def test_first_heading(body: str, expected: str | None) -> None:
    assert first_heading(body) == expected
