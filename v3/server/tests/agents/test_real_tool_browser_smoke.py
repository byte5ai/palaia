"""Real AI tool + browser add-on smoke run for palaia agents (SPEC-704, #1087).

Excluded from CI by construction: nothing runs unless
``PALAIA_AGENT_TOOL_SMOKE=1``, and it needs a palaia server's own pieces on
this machine. What it proves is what no scripted runner can: an agent whose
model is an AI tool installed and signed in on the palaia server (SPEC-701,
run by the host helper) reads a real page through the managed browser
add-on (#784) and reports it, on the agent's own profile with the run's
short-lived token.

It needs, besides the flag:

* ``PALAIA_TOOLS_SOCKET``: the socket of the palaia host helper on this
  machine, with at least one AI tool installed, signed in and confined
  (palaia's **Settings › Model** shows it so). ``PALAIA_AGENT_SMOKE_TOOL``
  picks one (``claude``, ``codex``, ``agy``, ``grok``); otherwise the first
  ready one is used;
* ``PALAIA_AGENT_SMOKE_BROWSER_URL``: the MCP address of a running managed
  browser add-on, reachable from this machine (the add-on container's
  address on its network and the add-on's MCP port and path);
* ``PALAIA_AGENT_SMOKE_PAGE_HOST``: this machine's address as the browser
  add-on reaches it (the Docker bridge's gateway, for instance). The test
  serves the page the agent reads there, on a free port; its heading is a
  random value made for this run, so no model can report it without
  reading the page (#1150).

The hub runs in the test process on a loopback port the AI tool reaches
(``PALAIA_TOOLS_HUB_URL`` is set to it); Telegram is the fake Bot API. Run
it on the palaia server with::

    PALAIA_AGENT_TOOL_SMOKE=1 PALAIA_TOOLS_SOCKET=/path/to/helper.sock \\
        PALAIA_AGENT_SMOKE_BROWSER_URL=http://<add-on address>:<port>/mcp \\
        PALAIA_AGENT_SMOKE_PAGE_HOST=<this machine's address for the add-on> \\
        uv run pytest server/tests/agents/test_real_tool_browser_smoke.py -q -s -rs

When the flag is set but a piece is missing (no helper, no signed-in tool,
no browser), the test is skipped and says which. It spends one model run
of the signed-in account (at most 15 turns).

Checked: the run ends ``ok``; the browser fetched the served page (the
navigation reached it and got it); the run called a browser tool and
``telegram_send``; exactly one report reached the report chat, naming the
page's heading, this run's random value; no admin tool was called; and the
run's token no longer opens anything once the run is over.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import threading
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from aitools._hub_app import loopback_socket, serve_http
from fastmcp import Client
from telegram.conftest import BOT_A_TOKEN, FakeBotApi

from palaia_hub.agents.models import AgentSpec
from palaia_hub.aitools.client import SOCKET_ENV, HelperClient
from palaia_hub.aitools.runner import HUB_URL_ENV
from palaia_hub.config import load_config
from palaia_hub.curator.session import SessionRequest
from palaia_hub.serve import build_production_app
from palaia_hub.vault import VaultRegistry

ENV_FLAG = "PALAIA_AGENT_TOOL_SMOKE"
TOOL_ENV = "PALAIA_AGENT_SMOKE_TOOL"
BROWSER_ENV = "PALAIA_AGENT_SMOKE_BROWSER_URL"
PAGE_HOST_ENV = "PALAIA_AGENT_SMOKE_PAGE_HOST"
REPORT_CHAT = "-100"
#: How long the run may take; the test waits a little longer.
RUN_SECONDS = 600

pytestmark = [
    pytest.mark.skipif(
        os.environ.get(ENV_FLAG) != "1",
        reason=f"real AI-tool and browser smoke run: set {ENV_FLAG}=1 (see the docstring)",
    ),
    pytest.mark.anyio,
]


async def _ready_tool() -> str:
    """The signed-in AI tool to use, or a skip saying why there is none."""
    socket_path = os.environ.get(SOCKET_ENV, "").strip()
    if not socket_path:
        pytest.skip(f"no palaia host helper: set {SOCKET_ENV} to its socket")
    try:
        found = await HelperClient(socket_path).detect(refresh=True)
    except Exception as exc:  # noqa: BLE001 - said in the skip reason
        pytest.skip(f"the host helper at {socket_path} does not answer: {exc}")
    wanted = os.environ.get(TOOL_ENV, "").strip()
    rows = [row for row in found.tools if not wanted or row.tool == wanted]
    ready = [
        row.tool for row in rows if row.found and row.signed_in and row.confinement == "passed"
    ]
    if not ready:
        states = ", ".join(
            f"{row.tool}: found={row.found} signed_in={row.signed_in} confinement={row.confinement}"
            for row in rows
        )
        pytest.skip(f"no AI tool is installed, signed in and confined on the server ({states})")
    return ready[0]


async def _browser_url() -> str:
    url = os.environ.get(BROWSER_ENV, "").strip()
    if not url:
        pytest.skip(f"no managed browser add-on: set {BROWSER_ENV} to its MCP address")
    try:
        async with Client(url) as client:
            names = {tool.name for tool in await client.list_tools()}
    except Exception as exc:  # noqa: BLE001 - said in the skip reason
        pytest.skip(f"the browser add-on at {url} does not answer: {exc}")
    if "browser_navigate" not in names:
        pytest.skip(f"{url} offers no browser_navigate; is it the managed browser add-on?")
    return url


@dataclass
class Page:
    """The page the agent reads: served by the test, its heading made for
    this run (#1150)."""

    url: str
    path: str
    heading: str
    #: ``(path, status)`` of every request the browser made.
    hits: list[tuple[str, int]] = field(default_factory=list)


@pytest.fixture
def page() -> Iterator[Page]:
    host = os.environ.get(PAGE_HOST_ENV, "").strip()
    if not host:
        pytest.skip(
            f"no address for the test page: set {PAGE_HOST_ENV} to this machine's address "
            "as the browser add-on reaches it"
        )
    path = f"/smoke-{secrets.token_hex(8)}"
    heading = f"palaia smoke {secrets.token_hex(8)}"
    body = (
        f"<!doctype html><html><head><title>palaia smoke page</title></head>"
        f"<body><h1>{heading}</h1><p>This page exists for one test run.</p></body></html>"
    ).encode()
    hits: list[tuple[str, int]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - the server's own name
            status = 200 if self.path == path else 404
            hits.append((self.path, status))
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body) if status == 200 else 0))
            self.end_headers()
            if status == 200:
                self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    try:
        server = ThreadingHTTPServer((host, 0), Handler)
    except OSError as exc:
        pytest.skip(f"cannot serve the test page on {host}: {exc}")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        yield Page(url=f"http://{host}:{port}{path}", path=path, heading=heading, hits=hits)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
async def ready() -> AsyncIterator[tuple[str, str]]:
    yield await _ready_tool(), await _browser_url()


async def test_an_agent_on_a_real_ai_tool_reads_a_page_and_reports_it(
    tmp_path: Path, ready: tuple[str, str], page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool, browser_url = ready
    registry = VaultRegistry(tmp_path)
    await registry.create("watch", tmp_path / "vaults" / "watch", purpose="The agent's notes.")
    sock = loopback_socket()
    port = sock.getsockname()[1]
    # The AI tool runs on this machine, outside the hub: it reaches the hub
    # on the loopback port the test serves.
    monkeypatch.setenv(HUB_URL_ENV, f"http://127.0.0.1:{port}")
    (tmp_path / "config.yaml").write_text(
        f"mode: locked\nport: {port}\n"
        "gateway:\n"
        "  profiles:\n"
        "    - path: default\n"
        "      vaults: [watch]\n"
        "  upstreams:\n"
        "    - key: browser\n"
        "      kind: http\n"
        "      display_name: Browser\n"
        f"      url: {browser_url}\n"
        "      namespace: browser\n"
        "telegram:\n"
        "  bots:\n"
        "    - key: ops\n"
        "      token_secret: telegram_ops\n",
        encoding="utf-8",
    )
    api = FakeBotApi(park_when_empty=True)
    production = await build_production_app(
        load_config(home=tmp_path, create_if_missing=False), home=tmp_path, telegram_api=api
    )
    assert production.secret_store is not None
    production.secret_store.put("telegram_ops", BOT_A_TOKEN)
    service = production.agent_service
    assert service is not None
    tokens: list[str] = []
    build = service._runner_factory  # noqa: SLF001 - the run's token, for the check after

    def capturing(agent: Any, model: Any) -> Any:
        runner = build(agent, model)
        run = runner.run

        async def run_and_keep_token(request: SessionRequest) -> Any:
            if request.token:
                tokens.append(request.token)
            return await run(request)

        runner.run = run_and_keep_token
        return runner

    service._runner_factory = capturing  # noqa: SLF001
    try:
        async with production.app.router.lifespan_context(production.app):
            async with serve_http(production.app, sock):
                await service.create(
                    "smoke",
                    AgentSpec.model_validate(
                        {
                            "purpose": "Smoke check: read one page and report it.",
                            "instructions": (
                                f"Open {page.url} with the browser tools, read the page's "
                                "main heading, then send exactly one Telegram message with "
                                f"telegram_send to bot 'ops', chat '{REPORT_CHAT}', whose text "
                                "is 'Heading: ' followed by that heading. Then stop."
                            ),
                            "model": {"choice": "tool", "tool": tool},
                            "tools": {"memory": "watch", "telegram": True, "addons": ["browser"]},
                            "reports_to": {"telegram": [{"bot": "ops", "chat": REPORT_CHAT}]},
                            "limits": {"max_run_seconds": RUN_SECONDS, "max_turns": 15}
                            if tool in ("claude", "grok")
                            else {"max_run_seconds": RUN_SECONDS},
                        }
                    ),
                )
                await service.run_now("smoke")
                deadline = asyncio.get_running_loop().time() + RUN_SECONDS + 60
                while True:
                    runs = service.journal.runs("smoke")
                    if runs and runs[0].outcome != "running":
                        break
                    assert asyncio.get_running_loop().time() < deadline, "the run never ended"
                    await asyncio.sleep(0.5)
                run = runs[0]
                print(
                    f"\nsmoke run on {tool}: {run.outcome} / {run.detail!r} / "
                    f"{run.tools_called} / sent {api.sent}"
                )
                assert run.outcome == "ok", run.detail
                # The navigation reached the page and got it: the browser
                # fetched it from this test's server.
                assert (page.path, 200) in page.hits, page.hits
                assert any("navigate" in name for name in run.tools_called), run.tools_called
                assert "telegram_send" in run.tools_called
                assert all(not name.startswith("palaia_") for name in run.tools_called)
                reports = [m for m in api.sent if m["chat_id"] == REPORT_CHAT]
                assert len(reports) == 1, api.sent
                # Only a model that read the page knows this run's heading.
                assert page.heading in reports[0]["text"], reports[0]["text"]
                assert run.messages_sent == 1
                # The run's token ended with the run.
                assert len(tokens) == 1
                assert production.token_store.verify(tokens[0]) is None
                assert production.token_store.verify_ephemeral(tokens[0]) is None
    finally:
        await production.dynamic_gateway.aclose()
        for attribute in ("stash_store", "directory_store", "messenger_store"):
            store = getattr(production, attribute)
            if store is not None:
                store.close()
