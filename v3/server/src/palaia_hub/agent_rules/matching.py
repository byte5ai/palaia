"""Which project a working folder belongs to (SPEC-710 "Words": project).

A git remote decides first: it is the same on every computer. A folder path
is the fallback, for a project without a remote; a path starting with ``~/``
matches the same folder under any home directory, since palaia does not know
each computer's home.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final

from .models import AgentRulesDoc, Project, normalize_remote

#: A home directory at the start of an absolute path, on Linux, macOS or
#: Windows: whole folder names only, so ``/rootdata`` is not in ``/root``.
_HOME_RE: Final = re.compile(
    r"^(?:/home/[^/]+|/Users/[^/]+|/root|/var/root|[A-Za-z]:[\\/]Users[\\/][^\\/]+)(?=[\\/]|$)"
)


def _norm_path(path: str) -> str:
    text = path.strip().replace("\\", "/")
    if re.match(r"^[A-Za-z]:/", text):
        text = text[0].lower() + text[1:]
    return text.rstrip("/") or "/"


def _home_relative(path: str) -> str | None:
    match = _HOME_RE.match(path.strip())
    if match is None:
        return None
    rest = path.strip()[match.end() :].replace("\\", "/")
    return "~" + rest


def _under(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def match_project(doc: AgentRulesDoc, *, cwd: str | None, remotes: Sequence[str]) -> Project | None:
    """The project for a working folder and its repository's remotes."""
    wanted = {normalize_remote(r) for r in remotes} - {""}
    if wanted:
        for project in doc.projects:
            if wanted & set(project.remotes):
                return project
    if not cwd:
        return None
    absolute = _norm_path(cwd)
    relative = _home_relative(cwd)
    relative = _norm_path(relative) if relative else None
    best: tuple[int, Project] | None = None
    for project in doc.projects:
        for folder in project.paths:
            target = _norm_path(folder)
            candidate = relative if target.startswith("~") else absolute
            if candidate is not None and _under(candidate, target):
                if best is None or len(target) > best[0]:
                    best = (len(target), project)
    return best[1] if best is not None else None


__all__ = ["match_project"]
