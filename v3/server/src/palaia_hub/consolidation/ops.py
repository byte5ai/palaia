"""What each plan operation does to a note — one definition for check and apply.

The pure helpers here are used twice: by :mod:`.checks`, which plays a plan
through on copies of the notes, and by :mod:`.apply`, which performs it on
the vault. Keeping both on the same functions is what makes "the checked
plan" and "the applied plan" the same thing.

Semantics (SPEC-702):

- ``merge`` adds to the target every line of the source it does not
  already contain (under a "Merged from" heading), then retires the source;
- ``retire`` never deletes: the note moves to ``archive/`` (its old path
  stays an alias), gets ``status: superseded``, ``superseded_by`` and a
  ``superseded_by`` relation line to its replacement;
- ``move`` keeps the permalink and adds the old path as an alias, so a
  link written as a path still resolves;
- ``retitle`` keeps the old title as an alias.
"""

from __future__ import annotations

import posixpath

#: Folders consolidation never writes into or changes (SPEC-702 step 3).
RESERVED_PREFIXES: tuple[str, ...] = ("inbox/", "review/", "meta/", "archive/")

#: Where retired notes go.
ARCHIVE_PREFIX = "archive/"


class PlanRejected(ValueError):
    """The plan failed a check; nothing of it is applied."""


def _norm(line: str) -> str:
    return " ".join(line.split()).lower()


def merged_body(target_body: str, source_body: str, source_title: str) -> str:
    """``target_body`` plus every line of ``source_body`` it lacks."""
    present = {_norm(line) for line in target_body.splitlines() if line.strip()}
    carried: list[str] = []
    for line in source_body.splitlines():
        if line.strip() and _norm(line) in present:
            continue
        if not line.strip() and (not carried or not carried[-1].strip()):
            continue
        carried.append(line.rstrip())
    while carried and not carried[-1].strip():
        carried.pop()
    if not carried:
        return target_body
    section = "\n".join(carried)
    return f"{target_body.rstrip()}\n\n## Merged from {source_title}\n\n{section}\n"


def appended_body(body: str, text: str) -> str:
    return f"{body.rstrip()}\n{text.strip()}\n" if body.strip() else f"{text.strip()}\n"


def retired_body(body: str, replacement: str) -> str:
    line = f"- superseded_by [[{replacement}]]"
    if line in body.splitlines():
        return body
    return f"{body.rstrip()}\n\n{line}\n"


def path_alias(path: str) -> str:
    """The alias a note keeps for its old path (no ``.md``)."""
    return path[:-3] if path.endswith(".md") else path


def retired_path(path: str) -> str:
    return path if path.startswith(ARCHIVE_PREFIX) else f"{ARCHIVE_PREFIX}{path}"


def normalize_folder(folder: str) -> str:
    """A safe vault-relative folder, or ``ValueError``."""
    cleaned = folder.strip().replace("\\", "/").strip("/")
    if not cleaned:
        return ""
    normalized = posixpath.normpath(cleaned)
    if normalized.startswith("..") or normalized.startswith("/") or normalized == ".":
        raise ValueError(f"{folder!r} is not a folder inside the memory")
    return normalized


def moved_path(path: str, folder: str) -> str:
    try:
        target = normalize_folder(folder)
    except ValueError as exc:
        raise PlanRejected(str(exc)) from exc
    filename = path.rsplit("/", 1)[-1]
    return f"{target}/{filename}" if target else filename


def retitled_aliases(aliases: list[str], old_title: str, new_title: str) -> list[str]:
    result = [alias for alias in aliases if alias.lower() != new_title.lower()]
    if old_title.lower() != new_title.lower() and old_title.lower() not in {
        alias.lower() for alias in result
    }:
        result.append(old_title)
    return result


__all__ = [
    "ARCHIVE_PREFIX",
    "RESERVED_PREFIXES",
    "PlanRejected",
    "appended_body",
    "merged_body",
    "moved_path",
    "normalize_folder",
    "path_alias",
    "retired_body",
    "retired_path",
    "retitled_aliases",
]
