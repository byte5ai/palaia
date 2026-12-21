"""``/api/notices`` — which one-time Overview notices were dismissed (issue #1201).

The Overview shows notices that are meant to be read once and closed:
the "first note saved — setup took …" celebration (SPEC-504), the note
that securing the server moved the AI tools to another account (issue #826)
and the note that updates for add-ons are waiting (issue #1215).
Their dismissal used to live in the browser's ``localStorage``, so it came
back in every other browser, profile or cleared session. It is stored here,
on the hub, so one dismissal holds for this hub, whichever browser signs in.

Only these notices exist; a value is what was dismissed (for the moved
notice, which move; for the add-on note, which updates), so a later, different
move or a newer add-on version shows again. The file
(``notices.json`` in the hub home) holds nothing else and is owner-only.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from .security.files import harden_file
from .vault.atomic import atomic_write_text

logger = logging.getLogger("palaia_hub.notices_api")

NOTICES_FILE = "notices.json"

#: The Overview's one-time notices.
NoticeKey = Literal["first-memory", "ai-tools-moved", "addon-updates"]
NOTICE_KEYS: tuple[str, ...] = ("first-memory", "ai-tools-moved", "addon-updates")

_LOCK = threading.Lock()


class NoticesOut(BaseModel):
    """Each dismissed notice and what was dismissed; absent ones still show."""

    model_config = ConfigDict(extra="forbid")

    dismissed: dict[NoticeKey, str]


class DismissIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: What was dismissed: ``"1"`` for the celebration, the move's signature
    #: for the moved notice, the waiting updates' signature for the add-on one.
    value: str = Field(min_length=1, max_length=200)


def read_dismissed(home: Path) -> dict[str, str]:
    path = home / NOTICES_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.warning("could not read %s; showing every notice", path)
        return {}
    dismissed = data.get("dismissed") if isinstance(data, dict) else None
    if not isinstance(dismissed, dict):
        return {}
    return {
        key: value
        for key, value in dismissed.items()
        if key in NOTICE_KEYS and isinstance(value, str)
    }


def dismiss(home: Path, key: str, value: str) -> dict[str, str]:
    with _LOCK:
        dismissed = read_dismissed(home)
        dismissed[key] = value
        home.mkdir(parents=True, exist_ok=True)
        path = home / NOTICES_FILE
        atomic_write_text(path, json.dumps({"dismissed": dismissed}, indent=2) + "\n")
        harden_file(path)
    return dismissed


def build_notices_router(home: Path) -> APIRouter:
    router = APIRouter(tags=["notices"])

    # Plain functions, not coroutines (issue #1210): they read and write a
    # file under a threading lock, so FastAPI runs them in its thread pool
    # and the event loop never waits for the disk or the lock.
    @router.get("/api/notices", response_model=NoticesOut)
    def get_notices() -> NoticesOut:
        return NoticesOut.model_validate({"dismissed": read_dismissed(home)})

    @router.put("/api/notices/{key}", response_model=NoticesOut)
    def dismiss_notice(key: NoticeKey, body: DismissIn) -> NoticesOut:
        return NoticesOut.model_validate({"dismissed": dismiss(home, key, body.value)})

    return router


__all__ = [
    "NOTICES_FILE",
    "NOTICE_KEYS",
    "NoticesOut",
    "build_notices_router",
    "dismiss",
    "read_dismissed",
]
