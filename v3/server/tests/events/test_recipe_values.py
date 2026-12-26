"""Issue #1287: a recipe of the automations editor inserts one value of an
event (``{{data.detail}}``, ``{{data.client_name}}``), so every place that
publishes the event has to send that value. The recipes and the publishers
are both read from the code: a new one of either is checked by itself."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import palaia_hub

SOURCE = Path(palaia_hub.__file__).parent
EDITOR = Path(__file__).resolve().parents[3] / "web" / "src" / "routes" / "AutomationEditor.tsx"


def _recipe_values() -> dict[str, set[str]]:
    """Event name → the values of it the editor's recipes insert."""
    values: dict[str, set[str]] = {}
    text = EDITOR.read_text(encoding="utf-8")
    # One recipe, from its event to the brace that closes it.
    for recipe in re.finditer(r'\n {6}trigger_event: "([a-z_.]+)",(.*?)\n {4}\}', text, re.S):
        used = set(re.findall(r"\{\{data\.(\w+)\}\}", recipe.group(2)))
        values.setdefault(recipe.group(1), set()).update(used)
    return values


def _keys(node: ast.AST | None, scope: ast.AST) -> set[str] | None:
    """The keys of the payload ``node``, a dict or a variable set to one."""
    if isinstance(node, ast.Name):
        found = [
            step.value
            for step in ast.walk(scope)
            if isinstance(step, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == node.id for t in step.targets)
        ]
        node = found[0] if len(found) == 1 else None
    if not isinstance(node, ast.Dict):
        return None
    return {key.value for key in node.keys if isinstance(key, ast.Constant)}


def _publishers(event: str) -> Iterator[tuple[str, set[str] | None]]:
    for path in sorted(SOURCE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        functions = [
            n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
        ]
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            position = next(
                (
                    i
                    for i, arg in enumerate(call.args)
                    if isinstance(arg, ast.Constant) and arg.value == event
                ),
                None,
            )
            if position is None:
                continue
            payload = next((k.value for k in call.keywords if k.arg == "data"), None)
            if payload is None and position + 1 < len(call.args):
                payload = call.args[position + 1]
            around = [f for f in functions if f.lineno <= call.lineno <= (f.end_lineno or 0)]
            scope = max(around, key=lambda f: f.lineno) if around else tree
            where = f"{path.relative_to(SOURCE)}:{call.lineno}"
            yield where, _keys(payload, scope)


def test_every_publisher_sends_what_the_recipes_insert() -> None:
    recipes = _recipe_values()
    assert recipes["doctor.finding"] == {"severity", "detail"}
    assert recipes["client.connected"] == {"client_name"}
    for event in ("doctor.finding", "client.connected"):
        publishers = list(_publishers(event))
        assert len(publishers) >= 2, f"no publisher of {event} found"
        for where, keys in publishers:
            assert keys is not None, f"{where}: cannot read what {event} carries"
            missing = recipes[event] - keys
            assert not missing, f"{where}: {event} lacks {sorted(missing)}"
