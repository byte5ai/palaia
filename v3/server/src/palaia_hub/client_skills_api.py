"""``GET /api/connect/skills/<name>.zip`` — a skill as Claude's upload takes it (issue #1074).

The Claude apps (claude.ai, Claude Desktop, the phone apps) add a skill from
a ZIP that holds one folder named like the skill, with its SKILL.md inside.
The AI apps page used to hand over SKILL.md and ask the person to make that
ZIP themselves; this route makes it, from the copy of the skill this hub
ships (:func:`palaia_hub.client_skills.skill_zip`), so the download is one
click and always matches the running version.

It sits under ``/api/*``, so the dashboard's session gate covers it like
every other dashboard route (:mod:`palaia_hub.admin_session`). The skills are
public text; the gate is only there because every ``/api`` route has it.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from .client_skills import SkillNotFoundError, skill_zip

SKILL_ZIP_PATH = "/api/connect/skills/{name}.zip"


def build_client_skills_router() -> APIRouter:
    """The router serving each shipped skill as a ZIP."""
    router = APIRouter(tags=["connect"])

    @router.get(
        SKILL_ZIP_PATH,
        response_class=Response,
        responses={200: {"content": {"application/zip": {}}}},
    )
    def skill_download(name: str) -> Response:
        try:
            content = skill_zip(name)
        except SkillNotFoundError:
            raise HTTPException(
                status_code=404,
                detail=f"palaia has no skill named {name!r}. Fix: pick one on the AI apps page.",
            ) from None
        return Response(
            content=content,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{name}.zip"'},
        )

    return router


__all__ = ["SKILL_ZIP_PATH", "build_client_skills_router"]
