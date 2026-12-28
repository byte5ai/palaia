#!/usr/bin/env python3
"""The parts CI splits the server test suite into (issue #1312).

The `python` jobs of `v3-ci.yml` and `v3-ci-batch.yml` run one part each, side
by side. This table is the only place that says which test runs where: an
entry is a directory or a file below ``server/tests``, ``.`` stands for the
test files directly in it, and the most specific entry wins. A test file no
entry covers, an entry listed twice and an entry that no longer matches
anything are errors, in the jobs and in
``server/tests/test_server_test_parts.py``.

Keep the parts about equally long. Every test's line in a job's log carries a
timestamp, and the slowest tests are listed at its end. Every part needs tests
without the `integration` marker, because the pull request lane runs the same
parts without the marked ones and pytest fails when it selects nothing.

Usage, from ``v3/``::

    python3 tools/server_test_parts.py market > parts.txt
    uv run pytest -c pyproject.toml @parts.txt
"""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

V3 = Path(__file__).resolve().parents[1]
TESTS = V3 / "server" / "tests"

# The SPEC-113 scenarios have a job of their own in v3-ci-batch.yml.
OWN_JOB = "e2e"

# Seconds: the slower of the batch runs 52115169469 and 52141307230 / the pull
# request run 52160274166 (all of 2026-12-27).
PARTS: dict[str, tuple[str, ...]] = {
    # 693 / 25, of it 666 / 0 in test_install_matrix.py
    "install-matrix": (
        "market/test_install_matrix.py",
        "agent_rules",
        "automations",
        "directory",
        "docs_site",
        "doctor",
        "effectiveness",
        "events",
        "funnel",
        "hooks",
        "messenger",
        "modes",
        "notifications",
        "nudges",
        "stash",
        "state",
        "supervisor",
        "targets",
    ),
    # 701 / 58
    "market": (
        "market",
        "index",
        "telegram",
    ),
    # 706 / 571
    "deploy": (
        "deploy",
        "credentials",
    ),
    # 705 / 487
    "security": (
        ".",
        "oauth",
        "security",
        "upstream",
        "vault",
    ),
    # 580 / 593
    "backup": (
        "admin",
        "agents",
        "aitools",
        "auth",
        "backup",
        "clients",
        "consolidation",
        "curator",
        "devices",
        "gateway",
        "importers",
        "mcpb",
        "netroute",
        "recall",
    ),
}


class PartsError(Exception):
    """The table and the test tree do not match."""


def _test_files(tests: Path) -> list[str]:
    """Every file pytest collects by its default name patterns, without the
    ones of :data:`OWN_JOB`."""
    found = {
        path.relative_to(tests).as_posix()
        for pattern in ("test_*.py", "*_test.py")
        for path in tests.rglob(pattern)
    }
    return sorted(file for file in found if not file.startswith(f"{OWN_JOB}/"))


def split(tests: Path = TESTS, parts: Mapping[str, Sequence[str]] = PARTS) -> dict[str, list[str]]:
    """The test files of every part, relative to `tests`."""
    owner: dict[str, str] = {}
    problems: list[str] = []
    for part, entries in parts.items():
        for entry in entries:
            if entry in owner:
                problems.append(f"{entry}: listed in {owner[entry]} and in {part}")
            owner[entry] = part
    files: dict[str, list[str]] = {part: [] for part in parts}
    used: set[str] = set()
    for file in _test_files(tests):
        directories = [parent.as_posix() for parent in Path(file).parents]
        # "." covers only the files directly in the tests directory; anything
        # deeper must be named, or a new directory would go unnoticed.
        candidates = [file, *(d for d in directories if d != "." or len(directories) == 1)]
        covering = [c for c in candidates if c in owner]
        if not covering:
            problems.append(f"{file}: belongs to no part")
            continue
        used.add(covering[0])
        files[owner[covering[0]]].append(file)
    problems += [f"{entry}: matches no test file" for entry in owner if entry not in used]
    if problems:
        raise PartsError("\n".join(problems))
    return files


def main(argv: Sequence[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 1 or args[0] not in PARTS:
        print(f"usage: server_test_parts.py {{{','.join(PARTS)}}}", file=sys.stderr)
        return 2
    try:
        files = split()[args[0]]
    except PartsError as exc:
        print(f"{exc}\nFix the table in v3/tools/server_test_parts.py.", file=sys.stderr)
        return 1
    for file in files:
        print((TESTS / file).relative_to(V3).as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main())
