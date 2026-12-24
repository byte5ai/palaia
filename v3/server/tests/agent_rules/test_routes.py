"""``/api/agent-rules`` and ``/gateway/v1/agents`` (SPEC-710 "Dashboard",
"Device endpoints")."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, Request, Response
from signed_in_owner import SignedInOwner

from palaia_hub.agent_rules.models import BLOCK_BEGIN, BLOCK_END
from palaia_hub.agent_rules.routes import (
    build_agent_rules_device_router,
    build_agent_rules_router,
)
from palaia_hub.agent_rules.service import AgentRulesService
from palaia_hub.i18n import LocaleMiddleware

from .conftest import add_project, make_service, rule

pytestmark = pytest.mark.anyio

DEVICE_HEADER = "X-Test-Device"


@dataclass
class Device:
    id: str
    name: str = "laptop"
    platform: str = "linux"


def _app(
    svc: AgentRulesService, conflicts: list[tuple[str, dict[str, Any]]] | None = None
) -> FastAPI:
    devices = [Device("dev-1"), Device("dev-2")]

    async def authenticate(request: Request) -> Device | None:
        wanted = request.headers.get(DEVICE_HEADER)
        return next((d for d in devices if d.id == wanted), None)

    app = FastAPI()
    app.include_router(build_agent_rules_router(svc, list_devices=lambda: devices))
    app.include_router(
        build_agent_rules_device_router(
            svc,
            authenticate=authenticate,
            unauthenticated=lambda: Response(status_code=401),
            on_conflict=(lambda d, f: conflicts.append((d, f))) if conflicts is not None else None,
        )
    )
    return app


def _client(app: Any, *, owner: bool = True, lang: str | None = None) -> httpx.AsyncClient:
    wrapped = SignedInOwner(app) if owner else app
    headers = {"Accept-Language": lang} if lang else {}
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=LocaleMiddleware(wrapped)),
        base_url="http://hub",
        headers=headers,
    )


async def test_only_the_signed_in_owner_changes_anything(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    app = _app(svc)
    async with _client(app, owner=False) as anon:
        assert (await anon.get("/api/agent-rules")).status_code == 200
        writes = [
            ("POST", "/api/agent-rules/rules", {"text": "x"}),
            ("PUT", "/api/agent-rules/texts/global", {"body": "x"}),
            ("POST", "/api/agent-rules/hooks", "not even json"),
            ("PUT", "/api/agent-rules/settings", {"briefing_max_chars": 2000}),
            ("POST", "/api/agent-rules/devices/dev-1/stop", None),
            ("POST", "/api/agent-rules/import", {"text": "- a", "apply": True}),
        ]
        for method, path, body in writes:
            kw: dict[str, Any] = (
                {"content": body} if isinstance(body, str) else {"json": body} if body else {}
            )
            response = await anon.request(method, path, **kw)
            assert response.status_code == 403, (path, response.text)
            assert "signed-in owner" in response.json()["detail"]
    assert svc.load().revision == 0

    async with _client(app) as owner:
        created = await owner.post("/api/agent-rules/rules", json={"text": "Never push to main."})
        assert created.status_code == 200, created.text
        assert "history" not in created.json()
        history = await owner.get(f"/api/agent-rules/rules/{created.json()['id']}/history")
        assert [v["change"] for v in history.json()] == ["created"]


async def test_the_computers_are_listed_only_to_the_signed_in_owner(tmp_path: Path) -> None:
    """Names, systems, ids and sync reports (with file paths) went to anyone
    the ``locked`` dashboard lets in, while ``/api/devices`` needs the owner."""
    svc = make_service(tmp_path)
    svc.record_report("dev-1", {"files": [{"path": "/home/someone/.codex/AGENTS.md"}]})
    app = _app(svc)
    async with _client(app, owner=False) as anon:
        response = await anon.get("/api/agent-rules/devices")
        assert response.status_code == 403, response.text
        assert "signed-in owner" in response.json()["detail"]
        assert "laptop" not in response.text and "dev-1" not in response.text
    async with _client(app) as owner:
        listed = await owner.get("/api/agent-rules/devices")
        assert listed.status_code == 200, listed.text
        assert [d["id"] for d in listed.json()] == ["dev-1", "dev-2"]


async def test_a_refusal_comes_in_the_callers_language(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    async with _client(_app(svc), lang="de") as owner:
        bad = await owner.post("/api/agent-rules/rules", json={"text": "a <!-- palaia:end -->"})
        assert bad.status_code == 400
        assert "palaia" in bad.json()["detail"] and "Regel" in bad.json()["detail"]
        missing = await owner.get("/api/agent-rules/rules/r-nope/history")
        assert missing.status_code == 404 and "Es gibt keine Regel" in missing.json()["detail"]
        nobody = await owner.post("/api/agent-rules/devices/dev-9/stop")
        assert nobody.status_code == 404 and "dev-9" in nobody.json()["detail"]
        general = rule(svc, "General.")
        for_codex = rule(svc, "For Codex.", apps=["codex"], overrides=[general])
        crossed = await owner.put(
            f"/api/agent-rules/rules/{general}", json={"text": "General.", "apps": ["codex"]}
        )
        assert crossed.status_code == 400
        assert f"Regel {for_codex} ersetzt diese Regel" in crossed.json()["detail"]


async def test_the_overview_and_preview_show_what_each_app_gets(tmp_path: Path) -> None:
    svc = make_service(tmp_path)
    add_project(svc)
    rule(svc, "Never push to main.")
    rule(svc, "Use pnpm.", project="web", apps=["codex"])
    svc.set_text("project:web", "Web repo notes.", by="owner")
    async with _client(_app(svc)) as owner:
        data = (await owner.get("/api/agent-rules")).json()
        channels = {a["id"]: a["channel"] for a in data["apps"]}
        assert channels["codex"] == "hook" and channels["claude-ai"] == "instructions"
        assert data["longest_briefing"]["app"] == "codex"
        assert data["longest_briefing"]["project"] == "web"

        preview = (
            await owner.post("/api/agent-rules/preview", json={"app": "codex", "project": "web"})
        ).json()
        assert "Use pnpm." in preview["briefing"] and "Never push to main." in preview["briefing"]
        assert preview["project_file_block"] == f"{BLOCK_BEGIN}\nWeb repo notes.\n{BLOCK_END}"
        assert preview["user_file_block"] is None


async def test_a_computer_gets_its_briefing_and_nothing_without_its_credential(
    tmp_path: Path,
) -> None:
    svc = make_service(tmp_path)
    add_project(svc, paths=("~/code/web",))
    rule(svc, "General rule.")
    rule(svc, "Web rule for Codex.", project="web", apps=["codex"])
    async with _client(_app(svc), owner=False) as client:
        body = {"app": "codex", "cwd": "/home/ann/code/web/src", "remotes": []}
        assert (await client.post("/gateway/v1/agents/briefing", json=body)).status_code == 401
        got = await client.post(
            "/gateway/v1/agents/briefing", json=body, headers={DEVICE_HEADER: "dev-1"}
        )
        assert got.status_code == 200 and got.headers["cache-control"] == "no-store"
        data = got.json()
        assert data["project"] == {"id": "web", "name": "Web"}
        assert "Web rule for Codex." in data["text"] and data["chars"] == len(data["text"])

        # A stopped computer gets an empty briefing, and no files or hooks.
        svc.set_device_stopped("dev-1", True, by="owner")
        stopped = await client.post(
            "/gateway/v1/agents/briefing", json=body, headers={DEVICE_HEADER: "dev-1"}
        )
        assert stopped.json()["text"] == ""
        sync = await client.post(
            "/gateway/v1/agents/sync", json={}, headers={DEVICE_HEADER: "dev-1"}
        )
        assert sync.json()["stopped"] is True and sync.json()["hooks"] == []
        other = await client.post(
            "/gateway/v1/agents/briefing", json=body, headers={DEVICE_HEADER: "dev-2"}
        )
        assert "Web rule for Codex." in other.json()["text"]


async def test_sync_fills_each_slot_and_leaves_an_unknown_repo_alone(tmp_path: Path) -> None:
    from palaia_hub.agent_rules.service import HookInput

    svc = make_service(tmp_path)
    add_project(svc)
    svc.set_text("global", "Global text.", by="owner")
    svc.set_text("project:web", "Web text.", by="owner")
    rule(svc, "General rule.")
    hook = svc.create_hook(
        HookInput(name="lint", event="post_tool_use", command="make lint", apps=["codex"]),
        by="owner",
    )
    svc.create_hook(
        HookInput(name="off", event="stop", command="true", apps=["codex"], enabled=False),
        by="owner",
    )
    request = {
        "user_slots": [
            {"slot": "codex-agents", "apps": ["codex"], "include_rules": False},
            {"slot": "gemini-md", "apps": ["gemini-cli"], "include_rules": True},
        ],
        "repos": [
            {
                "repo": "a",
                "path": "/x/web",
                "remotes": ["git@github.com:acme/web.git"],
                "slots": [{"slot": "agents-md", "apps": ["codex"]}],
            },
            {
                "repo": "b",
                "path": "/x/other",
                "remotes": ["git@github.com:acme/other.git"],
                "slots": [{"slot": "agents-md", "apps": ["codex"]}],
            },
        ],
    }
    async with _client(_app(svc), owner=False) as client:
        data = (
            await client.post(
                "/gateway/v1/agents/sync", json=request, headers={DEVICE_HEADER: "dev-1"}
            )
        ).json()
    slots = {s["slot"]: s["content"] for s in data["user_slots"]}
    assert slots["codex-agents"] == "Global text."  # the hook carries the rules
    assert "General rule." in slots["gemini-md"]  # a file carries them
    repos = {r["repo"]: r for r in data["repos"]}
    assert repos["a"]["project"]["id"] == "web"
    assert repos["a"]["slots"][0]["content"] == "Web text."
    assert repos["b"]["project"] is None and repos["b"]["slots"][0]["content"] is None
    assert [(h["id"], h["sha"]) for h in data["hooks"]] == [(hook.id, hook.sha)]
    assert data["revision"] == svc.load().revision


async def test_sync_leaves_the_agent_text_out_of_a_slot_that_did_not_ask_for_it(
    tmp_path: Path,
) -> None:
    """Rules in the file but no agent text (the person deselected it): the
    block carries the rules only, at user and at project level."""
    svc = make_service(tmp_path)
    add_project(svc)
    svc.set_text("global", "Global text.", by="owner")
    svc.set_text("project:web", "Web text.", by="owner")
    rule(svc, "General rule.")
    rule(svc, "Web rule.", project="web")
    rules_only = {"apps": ["codex"], "include_rules": True, "include_text": False}
    request = {
        "user_slots": [
            {"slot": "codex", **rules_only},
            {"slot": "gemini", "apps": ["gemini-cli"], "include_text": False},
        ],
        "repos": [
            {
                "repo": "a",
                "path": "/x/web",
                "remotes": ["git@github.com:acme/web.git"],
                "slots": [{"slot": "agents", **rules_only}],
            },
        ],
    }
    async with _client(_app(svc), owner=False) as client:
        data = (
            await client.post(
                "/gateway/v1/agents/sync", json=request, headers={DEVICE_HEADER: "dev-1"}
            )
        ).json()
    slots = {s["slot"]: s["content"] for s in data["user_slots"]}
    assert "General rule." in slots["codex"] and "Global text." not in slots["codex"]
    assert slots["gemini"] is None  # neither part asked for: nothing for the file
    project = data["repos"][0]["slots"][0]["content"]
    assert "Web rule." in project and "Web text." not in project


async def test_a_report_shows_on_the_dashboard_and_a_new_conflict_is_announced(
    tmp_path: Path,
) -> None:
    svc = make_service(tmp_path)
    conflicts: list[tuple[str, dict[str, Any]]] = []
    app = _app(svc, conflicts)
    report = {
        "revision": 0,
        "files": [{"slot": "claude-md", "level": "user", "state": "changed", "path": "~/x"}],
    }
    async with _client(app, owner=False) as client:
        assert (await client.post("/gateway/v1/agents/report", json=report)).status_code == 401
        sent = await client.post(
            "/gateway/v1/agents/report", json=report, headers={DEVICE_HEADER: "dev-1"}
        )
        assert sent.status_code == 204
        await client.post(
            "/gateway/v1/agents/report", json=report, headers={DEVICE_HEADER: "dev-1"}
        )
    assert [(d, f["state"]) for d, f in conflicts] == [("dev-1", "changed")]
    async with _client(app) as owner:
        listed = {d["id"]: d for d in (await owner.get("/api/agent-rules/devices")).json()}
    assert listed["dev-1"]["report"]["files"][0]["state"] == "changed"
    assert listed["dev-2"]["report"] is None


async def test_a_malformed_report_is_refused_and_later_ones_still_work(tmp_path: Path) -> None:
    """#1258 item 6: a list as ``slot`` was stored, and every later report
    of that computer failed."""
    svc = make_service(tmp_path)
    headers = {DEVICE_HEADER: "dev-1"}
    good = {"slot": "claude-md", "level": "user", "apps": None, "state": "in_sync", "new": 1}
    async with _client(_app(svc), owner=False) as client:
        for bad in ({**good, "slot": ["x"]}, {**good, "repo": {}}, {**good, "state": 3}):
            refused = await client.post(
                "/gateway/v1/agents/report", json={"files": [bad]}, headers=headers
            )
            assert refused.status_code == 422, refused.text
        sent = await client.post(
            "/gateway/v1/agents/report", json={"files": [good]}, headers=headers
        )
        assert sent.status_code == 204, sent.text
    report = svc.device("dev-1").report
    assert report is not None and report["files"] == [good]  # kept as it came


async def test_no_owner_hook_can_have_the_id_of_the_briefing_entry(tmp_path: Path) -> None:
    """#1271 item 2: ``briefing`` is the id of palaia's own session-start
    entry. A hook's id is only ever made by palaia (``h-…``): a request
    cannot name one, and a hook called "briefing" gets an id like any."""
    svc = make_service(tmp_path)
    hook = {"name": "briefing", "event": "stop", "command": "true", "apps": ["codex"]}
    async with _client(_app(svc)) as owner:
        named = await owner.post("/api/agent-rules/hooks", json={**hook, "id": "briefing"})
        assert named.status_code == 422, named.text
        created = await owner.post("/api/agent-rules/hooks", json=hook)
        assert created.status_code == 200, created.text
        hook_id = created.json()["id"]
        assert hook_id.startswith("h-")
        renamed = await owner.put(
            f"/api/agent-rules/hooks/{hook_id}", json={**hook, "id": "briefing"}
        )
        assert renamed.status_code == 422, renamed.text
        other = await owner.put("/api/agent-rules/hooks/briefing", json=hook)
        assert other.status_code == 404, other.text
    assert [h.id for h in svc.load().hooks] == [hook_id]
