"""Issue #1312: CI runs the server suite in parts, every test exactly once.

``v3/tools/server_test_parts.py`` holds the table. A test directory nobody
added to it would never run in CI, so it has to turn a check red.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "server_test_parts.py"
_spec = importlib.util.spec_from_file_location("server_test_parts", _SCRIPT)
assert _spec is not None and _spec.loader is not None
parts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(parts)


def _tree(root: Path, *files: str) -> Path:
    for file in files:
        (root / file).parent.mkdir(parents=True, exist_ok=True)
        (root / file).touch()
    return root


def test_every_test_file_belongs_to_exactly_one_part() -> None:
    assigned = [file for files in parts.split().values() for file in files]
    tests = Path(__file__).parent
    expected = {
        path.relative_to(tests).as_posix()
        for path in [*tests.rglob("test_*.py"), *tests.rglob("*_test.py")]
        if path.relative_to(tests).parts[0] != "e2e"  # a job of its own in the batch
    }
    assert sorted(assigned) == sorted(expected)


def test_the_most_specific_entry_wins(tmp_path: Path) -> None:
    tree = _tree(tmp_path, "test_top.py", "a/test_slow.py", "a/test_x.py", "a/b/test_y.py")
    assert parts.split(tree, {"one": ("a", "."), "two": ("a/test_slow.py",)}) == {
        "one": ["a/b/test_y.py", "a/test_x.py", "test_top.py"],
        "two": ["a/test_slow.py"],
    }


@pytest.mark.parametrize(
    ("table", "problem"),
    [
        ({"one": (".",)}, "a/test_x.py: belongs to no part"),
        ({"one": ("a",)}, "test_top.py: belongs to no part"),
        ({"one": (".", "a"), "two": ("a",)}, "a: listed in one and in two"),
        ({"one": (".", "a", "gone")}, "gone: matches no test file"),
    ],
)
def test_a_table_that_does_not_fit_the_tree_is_refused(
    tmp_path: Path, table: dict[str, tuple[str, ...]], problem: str
) -> None:
    tree = _tree(tmp_path, "test_top.py", "a/test_x.py")
    with pytest.raises(parts.PartsError, match=problem):
        parts.split(tree, table)
