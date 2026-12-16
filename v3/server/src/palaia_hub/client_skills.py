"""palaia's client skills, as the hub and the release ship them (issue #1074).

The skills an agent loads to use palaia well live in one place,
``v3/clients/skills/<name>/SKILL.md``. Every other copy is made from those
files, never written by hand:

- the hub serves the usage skill (:data:`USAGE_SKILL`) on every memory
  connection as an MCP prompt and an MCP resource
  (:mod:`palaia_hub.gateway.skill_prompt`), so an app that shows MCP prompts
  gets it without installing anything;
- the Claude Desktop extension declares that prompt in its manifest
  (``tools/build-mcpb/build.mjs`` and :mod:`palaia_hub.mcpb.builder`);
- the dashboard's AI apps page downloads each skill as the ZIP Claude's
  skill upload takes (``GET /api/connect/skills/<name>.zip``,
  :func:`skill_zip`);
- a release attaches the same ZIPs (``v3-cut-release.yml`` runs this file as
  a script, so it imports nothing outside the standard library);
- the Claude Code plugin is the folder itself (``v3/clients/.claude-plugin``).

``server/tests/clients/test_skill_delivery_drift.py`` checks every one of
them against the files.

Where the files are: a built hub carries them inside the package
(``server/pyproject.toml``'s ``force-include``, the image's build stage copies
``v3/clients/skills`` next to the server for it); a checkout reads the
repository's own.
"""

from __future__ import annotations

import argparse
import io
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

#: The skill every connected agent gets: how to use palaia's memory.
USAGE_SKILL = "palaia-memory"

#: Where a built hub carries them (``server/pyproject.toml``'s ``force-include``).
_PACKAGED = Path(__file__).resolve().parent / "shipped_skills"
# parents: [0] palaia_hub/, [1] src/, [2] server/, [3] v3/
_SOURCE = Path(__file__).resolve().parents[3] / "clients" / "skills"

_FRONTMATTER_RE = re.compile(r"\A---\r?\n(?P<head>.*?)\r?\n---\r?\n(?P<body>.*)\Z", re.DOTALL)
_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

#: A fixed time for every ZIP entry, so the same skill gives the same bytes
#: on every hub and in every release (ZIP cannot store a time before 1980).
_ZIP_TIME = (1980, 1, 1, 0, 0, 0)


class SkillNotFoundError(LookupError):
    """No skill of that name ships with this palaia."""


@dataclass(frozen=True)
class ClientSkill:
    """One skill: its SKILL.md as shipped, and what is read out of it."""

    name: str
    description: str
    #: The whole SKILL.md, frontmatter included: what a skill loader reads.
    source: str
    #: The text after the frontmatter: what an MCP prompt hands the model.
    body: str


def skills_root() -> Path | None:
    """The folder the skills are read from, ``None`` if this hub has none."""
    for root in (_PACKAGED, _SOURCE):
        if root.is_dir():
            return root
    return None


def _frontmatter_value(head: str, key: str) -> str:
    for line in head.splitlines():
        if line.startswith(f"{key}:"):
            return line[len(key) + 1 :].strip()
    return ""


def load_skill(name: str, root: Path | None = None) -> ClientSkill:
    """Read skill ``name``.

    Raises:
        SkillNotFoundError: no such skill, or ``name`` is not a skill name.
    """
    folder = root if root is not None else skills_root()
    if folder is None or not _NAME_RE.match(name):
        raise SkillNotFoundError(name)
    path = folder / name / "SKILL.md"
    if not path.is_file():
        raise SkillNotFoundError(name)
    source = path.read_text(encoding="utf-8")
    match = _FRONTMATTER_RE.match(source)
    if match is None:
        raise SkillNotFoundError(name)
    return ClientSkill(
        name=_frontmatter_value(match["head"], "name") or name,
        description=_frontmatter_value(match["head"], "description"),
        source=source,
        body=match["body"].strip() + "\n",
    )


def skill_names(root: Path | None = None) -> list[str]:
    """Every skill this palaia ships, by name."""
    folder = root if root is not None else skills_root()
    if folder is None:
        return []
    return sorted(p.name for p in folder.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())


def skill_zip(name: str, root: Path | None = None) -> bytes:
    """The ZIP Claude's skill upload takes: ``<name>/SKILL.md``, the folder
    named like the skill. The same skill gives the same bytes every time."""
    skill = load_skill(name, root)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        entry = zipfile.ZipInfo(f"{skill.name}/SKILL.md", date_time=_ZIP_TIME)
        entry.compress_type = zipfile.ZIP_DEFLATED
        entry.external_attr = 0o100644 << 16
        archive.writestr(entry, skill.source.encode("utf-8"))
    return buffer.getvalue()


def _write_zips(out: Path, names: list[str], root: Path | None) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in names or skill_names(root):
        target = out / f"{name}.zip"
        target.write_bytes(skill_zip(name, root))
        written.append(target)
    return written


def main(argv: list[str] | None = None) -> int:
    """``python client_skills.py zip --out DIR [NAME ...]``: one ZIP per skill
    (every skill without names). The release workflow attaches them."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    zips = commands.add_parser("zip", help="write one skill ZIP per skill")
    zips.add_argument("--out", type=Path, required=True)
    zips.add_argument("--skills", type=Path, default=None, help="the skills folder to read")
    zips.add_argument("names", nargs="*")
    args = parser.parse_args(argv)
    try:
        for path in _write_zips(args.out, list(args.names), args.skills):
            print(path)
    except SkillNotFoundError as exc:
        print(f"no skill named {exc.args[0]!r}", file=sys.stderr)
        return 1
    return 0


__all__ = [
    "USAGE_SKILL",
    "ClientSkill",
    "SkillNotFoundError",
    "load_skill",
    "skill_names",
    "skill_zip",
    "skills_root",
]

if __name__ == "__main__":
    raise SystemExit(main())
