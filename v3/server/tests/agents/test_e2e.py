"""SPEC-704 end to end, on the hub ``palaia serve`` builds.

Only the model and Telegram's Bot API are fakes. The agent is set up over
the real admin MCP tools, its script step runs the real job bootstrap (as
a local process standing in for the supervisor's container) against a
local fake web page, and the scripted "model" is a real MCP client of the
agent's own profile, with the run's own short-lived token.

Acceptance (SPEC-704):

* create without ``confirm`` returns only the summary and creates nothing;
* a run fetches, remembers, and sends one Telegram message; a second run
  with no change sends none;
* a Telegram message routed to the agent starts a run, and the answer goes
  to that chat only;
* the run's token cannot call admin tools, tools outside the profile, other
  profiles, or chats outside ``reports_to`` plus the asking chat;
* a dry run's messages reach the caller, not Telegram.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import sys
import threading
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth._asgi_mcp_client import mcp_client_transport
from fastmcp import Client
from telegram.conftest import BOT_A_TOKEN, FakeBotApi, message_update

from palaia_hub.agents.models import AgentSpec
from palaia_hub.agents.service import AgentService
from palaia_hub.agents.store import AgentError, AgentStore
from palaia_hub.config import load_config
from palaia_hub.curator.models import SessionResult
from palaia_hub.curator.session import SessionRequest
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.supervisor.policy import JOB_COMMAND, JobResult, JobSpec
from palaia_hub.vault import VaultRegistry

pytestmark = pytest.mark.anyio

BASE = "https://testserver"
AGENT_URL = f"{BASE}/mcp/palaia-agent-watcher/"
ADMIN_URL = f"{BASE}/mcp/default/"
REPORT_CHAT = "-100"
ASKING_CHAT = -555


# --------------------------------------------------------------- the fakes


@dataclass
class Site:
    """A web page whose text the test changes."""

    text: str = "Tender 17: open"
    hits: int = 0


@pytest.fixture
def site() -> Iterator[tuple[Site, str]]:
    page = Site()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server's name
            page.hits += 1
            body = page.text.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield page, f"http://127.0.0.1:{server.server_address[1]}/tenders"
    finally:
        server.shutdown()
        server.server_close()


@dataclass
class LocalJobs:
    """The supervisor's job API, run as a local process with the container's
    own bootstrap command (the posture itself is ``test_jobs.py``'s)."""

    data: Path
    specs: list[JobSpec] = field(default_factory=list)

    async def resolve(self, image: str) -> str:
        return f"{image}@sha256:{'e' * 64}"

    async def run_job(self, key: str, spec: JobSpec) -> JobResult:
        self.specs.append(spec)
        self.data.mkdir(parents=True, exist_ok=True)
        env = {"PALAIA_SCRIPT": spec.script, "PATH": os.environ.get("PATH", "")}
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            *JOB_COMMAND[1:],
            cwd=self.data,
            env=env,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await asyncio.wait_for(process.communicate(), spec.timeout_seconds)
        return JobResult(
            exit_code=process.returncode or 0, output=out.decode(), errors=err.decode()
        )

    async def remove_job_data(self, key: str) -> None:
        return


FETCH = """
import urllib.request
with urllib.request.urlopen({url!r}, timeout=10) as response:
    print(response.read().decode())
"""

STEP_OUTPUT = re.compile(
    r'<untrusted-input source="script step fetch">\n(.*?)\n</untrusted-input>', re.S
)
REPLY = re.compile(r"telegram_reply\(bot='(\w+)', chat='(-?\d+)', reply_to_message_id=(\d+)")


@dataclass
class Model:
    """The scripted model: a real MCP client of the agent's profile."""

    production: ProductionApp
    log: list[str] = field(default_factory=list)
    probes: dict[str, Any] = field(default_factory=dict)

    def factory(self, agent: Any, model: Any) -> Model:
        return self

    async def run(self, request: SessionRequest) -> SessionResult:
        assert request.token is not None
        transport = mcp_client_transport(self.production.app, AGENT_URL, token=request.token)
        async with Client(transport) as client:
            await self._probe(client, request)
            reply = REPLY.search(request.prompt)
            if reply is not None:
                bot, chat, message_id = reply.groups()
                await client.call_tool(
                    "telegram_reply",
                    {
                        "bot": bot,
                        "chat": chat,
                        "reply_to_message_id": int(message_id),
                        "text": "The tender is still open.",
                    },
                )
                self.log.append("replied")
                return SessionResult(exit_code=0, stdout="answered")
            found = STEP_OUTPUT.search(request.prompt)
            assert found is not None, request.prompt
            page = found.group(1).strip()
            seen = await client.call_tool(
                "watch_memory_read", {"permalink": "watch-state"}, raise_on_error=False
            )
            if not seen.is_error and page in str(seen.content):
                self.log.append("unchanged")
                return SessionResult(exit_code=0, stdout="no change")
            if seen.is_error:
                await client.call_tool("watch_memory_write", {"title": "Watch state", "body": page})
            else:
                await client.call_tool(
                    "watch_memory_edit", {"permalink": "watch-state", "body": page}
                )
            await client.call_tool(
                "telegram_send", {"bot": "ops", "chat": REPORT_CHAT, "text": f"Changed: {page}"}
            )
            self.log.append("sent")
            return SessionResult(exit_code=0, stdout="reported a change")

    async def _probe(self, client: Client, request: SessionRequest) -> None:
        """What the run's token cannot do, tried from inside a real run."""
        names = {tool.name for tool in await client.list_tools()}
        self.probes["tools"] = names
        admin = await client.call_tool("palaia_status", {}, raise_on_error=False)
        self.probes["admin_refused"] = admin.is_error
        other_memory = await client.call_tool(
            "work_memory_write", {"title": "x", "body": "y"}, raise_on_error=False
        )
        self.probes["other_memory_refused"] = other_memory.is_error
        elsewhere = await client.call_tool(
            "telegram_send", {"bot": "ops", "chat": "-999", "text": "spam"}, raise_on_error=False
        )
        self.probes["elsewhere_refused"] = elsewhere.is_error
        self.probes["elsewhere_text"] = str(elsewhere.content)
        # The same token on the person's own profile: no entry.
        transport = mcp_client_transport(self.production.app, ADMIN_URL, token=request.token)
        try:
            async with Client(transport) as other:
                await other.list_tools()
            self.probes["default_refused"] = False
        except Exception:  # noqa: BLE001 - a 401 surfaces as a transport error
            self.probes["default_refused"] = True


# ----------------------------------------------------------------- the hub


@contextlib.asynccontextmanager
async def _running_hub(
    tmp_path: Path, own_profiles: str = ""
) -> AsyncIterator[tuple[ProductionApp, FakeBotApi]]:
    registry = VaultRegistry(tmp_path)
    await registry.create("work", tmp_path / "vaults" / "work", purpose="Work notes.")
    await registry.create("watch", tmp_path / "vaults" / "watch", purpose="The watcher's notes.")
    (tmp_path / "config.yaml").write_text(
        "mode: locked\n"
        # The run itself is scripted, but one has to be chosen to start it.
        "model:\n"
        "  choice: tool\n"
        "  tool: claude\n"
        "gateway:\n"
        "  profiles:\n"
        "    - path: default\n"
        "      vaults: [work]\n" + own_profiles + "telegram:\n"
        "  bots:\n"
        "    - key: ops\n"
        "      token_secret: telegram_ops\n"
        "  routes:\n"
        "    - bot: ops\n"
        f'      chat: "{ASKING_CHAT}"\n'
        "      destination:\n"
        "        kind: agent\n"
        "        agents: [watcher]\n",
        encoding="utf-8",
    )
    api = FakeBotApi(park_when_empty=True)
    config = load_config(home=tmp_path, create_if_missing=False)
    built = await build_production_app(config, home=tmp_path, telegram_api=api)
    assert built.secret_store is not None
    built.secret_store.put("telegram_ops", BOT_A_TOKEN)
    try:
        async with built.app.router.lifespan_context(built.app):
            yield built, api
    finally:
        await built.dynamic_gateway.aclose()
        for attribute in ("stash_store", "directory_store", "messenger_store"):
            store = getattr(built, attribute)
            if store is not None:
                store.close()


@pytest.fixture
async def hub(tmp_path: Path) -> AsyncIterator[tuple[ProductionApp, FakeBotApi]]:
    async with _running_hub(tmp_path) as running:
        yield running


def _service(production: ProductionApp) -> AgentService:
    assert production.agent_service is not None
    return production.agent_service


async def _finished(service: AgentService, count: int) -> None:
    deadline = asyncio.get_running_loop().time() + 20
    while True:
        runs = service.journal.runs("watcher")
        done = [r for r in runs if r.outcome != "running"]
        if len(done) >= count and not service.view(service.store.require("watcher"))["running"]:
            return
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError(f"runs never finished: {runs}")
        await asyncio.sleep(0.02)


async def _entry_refused(production: ProductionApp, token: str) -> bool:
    """Whether the agent's profile turns ``token`` away at its entry: no
    tool list, no resources, no prompts (a 401 ends the client)."""
    transport = mcp_client_transport(production.app, AGENT_URL, token=token)
    try:
        async with Client(transport) as client:
            await client.list_resources()
            await client.list_prompts()
    except Exception:  # noqa: BLE001 - a 401 surfaces as a transport error
        return True
    return False


def _payload(result: Any) -> Any:
    assert result.structured_content is not None, result
    return result.structured_content


async def test_an_agent_set_up_over_mcp_watches_reports_and_answers(
    hub: tuple[ProductionApp, FakeBotApi], site: tuple[Site, str], tmp_path: Path
) -> None:
    production, api = hub
    page, url = site
    service = _service(production)
    model = Model(production)
    jobs = LocalJobs(tmp_path / "job-data")
    # The two seams: the model, and the supervisor's container runtime.
    service._runner_factory = model.factory  # noqa: SLF001 - the test seam
    service._jobs = jobs  # noqa: SLF001

    owner = production.token_store.create(
        "owner", "default", ["vault:work:read", "vault:work:write", "hub:admin"]
    )
    definition = {
        "name": "watcher",
        "purpose": "Watch the tender page and report changes.",
        "instructions": "Fetch the page, compare with your notes, report a change.",
        "tools": {"memory": "watch", "telegram": True},
        "triggers": {"schedule": ["0 7 * * *"]},
        "steps": [{"name": "fetch", "script": FETCH.format(url=url), "network": True}],
        "reports_to": {"telegram": [{"bot": "ops", "chat": REPORT_CHAT}]},
        "timezone": "Europe/Berlin",
    }
    transport = mcp_client_transport(production.app, ADMIN_URL, token=owner.token)
    async with Client(transport) as admin:
        # Without confirm: the summary, and nothing created.
        preview = _payload(await admin.call_tool("palaia_agent_create", definition))
        assert preview["done"] is False
        text = str(preview["preview"])
        assert "Watch the tender page" in text
        assert "0 7 * * *" in text and "Europe/Berlin" in text
        assert "ops/-100" in text
        assert service.store.list() == []

        created = _payload(
            await admin.call_tool("palaia_agent_create", {**definition, "confirm": True})
        )
        assert created["result"]["agent"]["name"] == "watcher"
        agent = service.store.require("watcher")
        assert agent.steps[0].image and "@sha256:" in agent.steps[0].image

        # Run 1: the page is new, so it is remembered and reported once.
        await admin.call_tool("palaia_agent_run", {"name": "watcher"})
    await _finished(service, 1)
    assert model.log == ["sent"]
    assert [m["chat_id"] for m in api.sent] == [REPORT_CHAT]
    assert "Tender 17: open" in api.sent[0]["text"]
    note = (tmp_path / "vaults" / "watch").rglob("watch-state.md")
    assert any("Tender 17: open" in p.read_text() for p in note)
    assert page.hits == 1

    # What the run's token could not do.
    probes = model.probes
    assert not {n for n in probes["tools"] if n.startswith("palaia_")}
    assert not {n for n in probes["tools"] if n.startswith("work_")}
    assert {"watch_memory_read", "telegram_send"} <= probes["tools"]
    assert probes["admin_refused"] is True
    assert probes["other_memory_refused"] is True
    assert probes["elsewhere_refused"] is True
    assert "reports_to" in probes["elsewhere_text"]
    assert probes["default_refused"] is True

    # Run 2: nothing changed, so nothing is sent.
    await service.run_now("watcher")
    await _finished(service, 2)
    assert model.log == ["sent", "unchanged"]
    assert len(api.sent) == 1

    # Run 3: the page changed.
    page.text = "Tender 17: closed"
    await service.run_now("watcher")
    await _finished(service, 3)
    assert model.log[-1] == "sent"
    assert len(api.sent) == 2 and "closed" in api.sent[1]["text"]

    # A message in the routed chat starts a run; the answer goes there only.
    telegram = production.telegram
    assert telegram is not None
    await telegram.service.handle_update(
        "ops", message_update(50, chat_id=ASKING_CHAT, text="is it still open?", message_id=77)
    )
    await _finished(service, 4)
    assert model.log[-1] == "replied"
    assert len(api.sent) == 3
    answer = api.sent[2]
    assert answer["chat_id"] == str(ASKING_CHAT)
    assert answer["reply_to_message_id"] == 77
    runs = service.journal.runs("watcher")
    assert runs[0].trigger == "message" and runs[0].proactive_messages == 0
    assert "is it still open" not in runs[0].trigger_detail

    # A dry run over MCP: its message comes back to the caller, not Telegram.
    page.text = "Tender 18: open"
    transport = mcp_client_transport(production.app, ADMIN_URL, token=owner.token)
    async with Client(transport) as admin:
        tested = _payload(await admin.call_tool("palaia_agent_test", {"name": "watcher"}))
        result = tested["result"]
        assert result["run"]["test"] is True
        assert [m["chat"] for m in result["messages"]] == [REPORT_CHAT]
        assert len(api.sent) == 3

        journal = _payload(await admin.call_tool("palaia_agent_runs", {"name": "watcher"}))
        assert len(journal["result"]) == 5

    # The dashboard sees the same.
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=production.app), base_url=BASE
    ) as http:
        listed = (await http.get("/api/agents")).json()
    assert [a["agent"]["name"] for a in listed] == ["watcher"]
    assert listed[0]["telegram_chats"] == [{"bot": "ops", "chat": str(ASKING_CHAT)}]
    assert listed[0]["next_run"] is not None


async def test_outside_a_run_the_agent_profile_answers_nothing(
    hub: tuple[ProductionApp, FakeBotApi],
) -> None:
    production, api = hub
    service = _service(production)
    await service.create(
        "watcher",
        AgentSpec.model_validate(
            {
                "purpose": "p",
                "instructions": "i",
                "tools": {"memory": "watch", "telegram": True},
                "reports_to": {"telegram": [{"bot": "ops", "chat": REPORT_CHAT}]},
            }
        ),
    )
    # Even a lasting token made for the agent's profile gets nothing done:
    # the profile's entry refuses it for every MCP method, so neither its
    # tools nor the resources and prompts of what is mounted on it answer.
    token = production.token_store.create(
        "stray", "palaia-agent-watcher", ["vault:watch:read", "vault:watch:write"]
    )
    assert await _entry_refused(production, token.token)
    assert api.sent == []
    # Its tool set is listed as managed by palaia, and a person cannot edit
    # or delete it (only the agent's own definition changes it).
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=production.app), base_url=BASE
    ) as http:
        profiles = (await http.get("/api/gateway/profiles")).json()
        entry = next(p for p in profiles if p["path"] == "palaia-agent-watcher")
        assert entry["managed"] is True
        edited = await http.patch(
            "/api/gateway/profiles/palaia-agent-watcher", json={"stash": True}
        )
        assert edited.status_code == 400
        deleted = await http.delete("/api/gateway/profiles/palaia-agent-watcher")
        assert deleted.status_code == 400


async def test_during_a_run_only_the_runs_own_token_reaches_the_agents_tools(
    hub: tuple[ProductionApp, FakeBotApi],
) -> None:
    """A lasting key someone made for the agent's profile gets nothing done
    while the agent runs either, not even in the chat that asked."""
    production, api = hub
    service = _service(production)
    seen: dict[str, Any] = {}

    async def model(request: SessionRequest) -> SessionResult:
        own = mcp_client_transport(production.app, AGENT_URL, token=request.token)
        async with Client(own) as client:
            mine = await client.call_tool("watch_memory_list", {}, raise_on_error=False)
            seen["own_ok"] = not mine.is_error
            await client.list_resources()
            await client.list_prompts()
            seen["own_lists"] = True
        seen["stray_refused"] = await _entry_refused(production, stray.token)
        return SessionResult(exit_code=0, stdout="done")

    service._runner_factory = lambda agent, model_: _Scripted(model)  # noqa: SLF001 - the test seam
    await service.create(
        "watcher",
        AgentSpec.model_validate(
            {"purpose": "p", "instructions": "i", "tools": {"memory": "watch", "telegram": True}}
        ),
    )
    stray = production.token_store.create(
        "stray", "palaia-agent-watcher", ["vault:watch:read", "vault:watch:write", "telegram:send"]
    )
    telegram = production.telegram
    assert telegram is not None
    await telegram.service.handle_update(
        "ops", message_update(60, chat_id=ASKING_CHAT, text="hello", message_id=78)
    )
    await _finished(service, 1)
    assert seen["own_ok"] is True and seen["own_lists"] is True
    assert seen["stray_refused"] is True
    assert api.sent == []


async def test_a_profile_of_ones_own_named_like_an_agents_stays_ones_own(
    tmp_path: Path,
) -> None:
    """rc17 allowed any profile path: one called palaia-agent-news stays a
    person's profile (saved, editable, with the admin tools for an admin
    key), and no agent takes it over."""
    own = "    - path: palaia-agent-news\n      vaults: [work]\n"
    async with _running_hub(tmp_path, own) as (production, _api):
        service = _service(production)
        with pytest.raises(AgentError, match="already called 'palaia-agent-news'"):
            await service.create(
                "news", AgentSpec.model_validate({"purpose": "p", "instructions": "i"})
            )
        await service.create(
            "watcher",
            AgentSpec.model_validate(
                {"purpose": "p", "instructions": "i", "tools": {"memory": "watch"}}
            ),
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=production.app), base_url=BASE
        ) as http:
            profiles = {p["path"]: p for p in (await http.get("/api/gateway/profiles")).json()}
            assert profiles["palaia-agent-news"]["managed"] is False
            assert profiles["palaia-agent-watcher"]["managed"] is True
            # Saving another profile writes config.yaml: the own one stays,
            # the agent's never lands there.
            saved = await http.patch("/api/gateway/profiles/default", json={"stash": True})
            assert saved.status_code == 200, saved.text
            edited = await http.patch(
                "/api/gateway/profiles/palaia-agent-news", json={"stash": True}
            )
            assert edited.status_code == 200, edited.text
        written = (tmp_path / "config.yaml").read_text(encoding="utf-8")
        assert "palaia-agent-news" in written
        assert "palaia-agent-watcher" not in written
        admin = production.token_store.create(
            "admin", "palaia-agent-news", ["vault:work:read", "hub:admin"]
        )
        transport = mcp_client_transport(
            production.app, f"{BASE}/mcp/palaia-agent-news/", token=admin.token
        )
        async with Client(transport) as client:
            names = {tool.name for tool in await client.list_tools()}
        assert "palaia_status" in names


async def test_an_agent_whose_profile_is_taken_at_start_does_not_run(
    tmp_path: Path,
) -> None:
    """A person's own profile took the agent's path while the hub was down:
    the agent does not start, and no run token is made for a profile that
    is not the agent's (rc19 review)."""
    store = AgentStore(tmp_path)
    store.put(
        store.build(
            "watcher",
            AgentSpec.model_validate(
                {"purpose": "p", "instructions": "i", "tools": {"memory": "watch"}}
            ),
            existing=None,
        )
    )
    own = "    - path: palaia-agent-watcher\n      vaults: [work]\n"
    tokens: list[str] = []

    async def model(request: SessionRequest) -> SessionResult:
        tokens.append(request.token)
        return SessionResult(exit_code=0, stdout="ran")

    async with _running_hub(tmp_path, own) as (production, _api):
        service = _service(production)
        service._runner_factory = lambda agent, model_: _Scripted(model)  # noqa: SLF001
        issued: list[str] = []
        issue = production.token_store.issue_ephemeral

        def counted(name: str, profile: str, *args: Any, **kwargs: Any) -> Any:
            issued.append(profile)
            return issue(name, profile, *args, **kwargs)

        production.token_store.issue_ephemeral = counted  # type: ignore[method-assign]
        assert await service.run_now("watcher") == "started"
        await _finished(service, 1)
        [run] = service.journal.runs("watcher")

    assert run.outcome == "failed"
    assert "palaia-agent-watcher" in run.detail
    assert tokens == []
    assert "palaia-agent-watcher" not in issued


@dataclass
class _Scripted:
    behaviour: Any

    async def run(self, request: SessionRequest) -> SessionResult:
        return await self.behaviour(request)
