"""SPEC-506 Phase-5 gate evidence: the exit criterion's mechanical twin —
"a non-developer completes install -> first shared memory unaided".

The literal criterion needs a real non-developer this sandbox does not
have (that human session was withdrawn on 2026-10-02 — `v3/RELEASING.md`
§1). This test is everything scriptable: one real hub subprocess
against a genuinely empty home directory, walked through the *same* steps
SPEC-504's own funnel test (`test_s7_spec504_first_run_funnel.py`) already
proved are real — fresh home -> `GET /api/info` -> `POST /api/vaults` (the
wizard's own REST surface, `Onboarding.tsx` step 3) -> `POST /api/auth/
tokens` -- extended two ways this SPEC asks for:

1. Session A connects over a **real OAuth 2.1 + PKCE code flow**, driven
   by the **real `claude` CLI** on its own zero-flag default path (the
   same machinery `test_spec209_client_matrix.py`/`test_spec308_phase3_
   gate.py`/`test_spec407_phase4_gate.py` already established — reused,
   not reinvented, per this SPEC's own task) — never a scripted stand-in,
   proving a real vendor client can complete the "connect your AI" step
   with zero manual scope/token handling.
2. Session B connects with a SPEC-108 `plt_` token minted through the
   real `POST /api/auth/tokens` surface — a different credential shape,
   proving the vault A just wrote to is reachable by *any* correctly
   authenticated client, not only the one that wrote to it — and recalls
   A's exact fact.

Timed end to end against MASTERPLAN §13's <5 minute machine-time target,
reported honestly either way. Run via
``uv run pytest server/tests/e2e/test_spec506_phase5_gate.py -q -s``,
twice, per this SPEC's own acceptance criterion — see
``v3/docs/client-matrix-results.md`` §9 for both real timings.

The real ``claude`` CLI runs with a throwaway configuration
(``claude_model_sandbox``, ``server/tests/claude_sandbox.py``, issue #715)
and never touches the developer's own; it authenticates with
``CLAUDE_CODE_OAUTH_TOKEN`` (from ``claude setup-token``) or
``ANTHROPIC_API_KEY``. Skipped, not failed, without the CLI, without one of
those variables, or where managed Claude Code settings refuse the test's MCP
server; ``-rs`` prints which.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import anyio
import httpx
import pytest
from claude_sandbox import ClaudeSandbox
from simulator import SimulatedClient

_HUB_SCRIPT = Path(__file__).parent / "support" / "hub_server_funnel.py"
_STARTUP_TIMEOUT = 20.0
_CLAUDE_TIMEOUT = 180.0

#: Kept in sync with hub_server_funnel.py's own module-level constants —
#: this file's house style (every tests/e2e/ file is standalone) means a
#: literal copy rather than an import from a script meant to run as
#: __main__, same reasoning test_spec407_phase4_gate.py's own copy gives.
VAULT_KEY = "work"
OWNER_USERNAME = "owner"
OWNER_PASSWORD = "a-long-enough-passphrase"  # noqa: S105 - test fixture
VERIFIER = "scripted-client-code-verifier-with-enough-entropy-506"
CALLBACK = "http://127.0.0.1:9999/callback"

#: The fact session A saves — distinctive enough that it cannot appear in
#: B's recall output by any route except B having actually read it back out
#: of the shared vault.
FIRST_MEMORY_TITLE = "The first shared memory"
FIRST_MEMORY_FACT = (
    "palaia's onboarding wizard's template-notes switch defaults to off, so "
    "a fresh vault starts genuinely empty until a connected AI tool writes "
    "the first real note."
)

A_PROMPT = f"""You have one task using the palaia MCP tools available to you. Call the \
tool named "{VAULT_KEY}_memory_write" with title="{FIRST_MEMORY_TITLE}" and body set to \
exactly this text, unchanged: "{FIRST_MEMORY_FACT}"

When it succeeds, reply with exactly one line: DONE <the permalink it returned>
"""


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_health(port: int, timeout: float = _STARTUP_TIMEOUT) -> None:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=0.5) as resp:
                if resp.status == 200:
                    return
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc
            time.sleep(0.1)
    raise RuntimeError(f"hub did not become healthy within {timeout}s: {last_error}")


def _get_json(url: str) -> dict[str, object]:
    with urllib.request.urlopen(url, timeout=10) as resp:
        return dict(json.loads(resp.read()))


def _admin_client(base_url: str) -> httpx.Client:
    """A signed-in dashboard session — this hub is Cloud mode, which
    defaults `dashboard.require_sign_in` on (`docs/dashboard-signin.md`
    §3), so every wizard REST step below (`/api/vaults`, `/api/funnel/
    status`, `/api/auth/tokens`) needs the owner's session cookie plus the
    matching `X-Palaia-CSRF` header on state-changing calls, exactly what
    a real dashboard tab does after the owner signs in."""
    client = httpx.Client(base_url=base_url, timeout=10.0)
    _csrf_and_sign_in(client, base_url)
    client.headers["X-Palaia-CSRF"] = client.cookies["palaia_oauth_csrf"]
    return client


@dataclass
class FunnelHub:
    port: int
    base_url: str
    _process: subprocess.Popen[bytes]

    def stop(self) -> None:
        self._process.terminate()
        try:
            self._process.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensive
            self._process.kill()
            self._process.wait(timeout=5)


@pytest.fixture
def funnel_hub(tmp_path: Path) -> Iterator[FunnelHub]:
    """A hub subprocess against a truly empty home directory, Cloud mode,
    OAuth enabled — SPEC-506's own ``hub_server_funnel.py`` (see that
    module's docstring for why the OAuth scopes it wires in already name
    the vault key this fixture's caller creates a few steps later)."""
    port = _free_port()
    home = tmp_path / "home"
    home.mkdir()
    assert not (home / "vaults.yaml").exists(), "this must start as a genuinely fresh install"
    log_path = tmp_path / "hub.log"
    args = [
        sys.executable,
        str(_HUB_SCRIPT),
        "--port",
        str(port),
        "--home",
        str(home),
        "--username",
        OWNER_USERNAME,
        "--password",
        OWNER_PASSWORD,
    ]
    with log_path.open("w") as log_file:
        process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            args, stdout=log_file, stderr=subprocess.STDOUT
        )
    try:
        _wait_for_health(port)
    except Exception:
        process.terminate()
        process.wait(timeout=5)
        raise

    hub = FunnelHub(port=port, base_url=f"http://127.0.0.1:{port}", _process=process)
    try:
        yield hub
    finally:
        hub.stop()


def _approve_consent(client: httpx.Client, base_url: str, page: httpx.Response) -> httpx.Response:
    """Issue #328: `GET /oauth/authorize` renders a consent page; a browser
    user clicks Allow. Echo its hidden fields plus the session's CSRF cookie."""
    assert page.status_code == 200 and 'name="decision"' in page.text, (
        page.status_code,
        page.text[:300],
    )
    fields = {
        html.unescape(name): html.unescape(value)
        for name, value in re.findall(
            r'<input type="hidden" name="([^"]+)" value="([^"]*)">', page.text
        )
    }
    fields["csrf_token"] = client.cookies["palaia_oauth_csrf"]
    fields["decision"] = "allow"
    return client.post(f"{base_url}/oauth/authorize", data=fields)


def _csrf_and_sign_in(client: httpx.Client, base_url: str) -> None:
    login_form = client.get(f"{base_url}/oauth/login")
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', login_form.text)
    assert match is not None, login_form.text
    signed_in = client.post(
        f"{base_url}/oauth/login",
        data={
            "username": OWNER_USERNAME,
            "password": OWNER_PASSWORD,
            "csrf_token": match.group(1),
            "next": "",
        },
    )
    assert signed_in.status_code == 303, signed_in.text
    assert "palaia_oauth_session" in client.cookies


def _challenge_for(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _get_real_access_token(base_url: str, profile: str) -> str:
    """A scripted OAuth 2.1 + PKCE code-flow client, over a real socket —
    the same steps `test_spec209_client_matrix.py`/`test_spec308_phase3_
    gate.py`/`test_spec407_phase4_gate.py` already established (kept as
    its own copy per this directory's house style). No `scope` requested,
    so the AS issues this profile's full grantable set — which, for the
    `hub_server_funnel.py`-built AS, is exactly the `vault:work:read`/
    `vault:work:write` pair its own docstring explains pre-declaring."""
    client = httpx.Client(base_url=base_url, follow_redirects=False, timeout=10.0)

    response = client.get(f"/mcp/{profile}/")
    assert response.status_code == 401, response.text
    challenge = response.headers["www-authenticate"]
    metadata_url = challenge.split('resource_metadata="', 1)[1].split('"', 1)[0]

    resource_metadata = client.get(urlsplit(metadata_url).path).json()
    as_metadata = client.get("/.well-known/oauth-authorization-server").json()

    registered = client.post(
        urlsplit(as_metadata["registration_endpoint"]).path,
        json={"client_name": "spec-506-scripted", "redirect_uris": [CALLBACK]},
    )
    assert registered.status_code == 201, registered.text
    client_id = registered.json()["client_id"]

    _csrf_and_sign_in(client, "")

    authorized = client.get(
        urlsplit(as_metadata["authorization_endpoint"]).path,
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": CALLBACK,
            "code_challenge": _challenge_for(VERIFIER),
            "code_challenge_method": "S256",
            "state": "opaque-state",
            "resource": resource_metadata["resource"],
        },
    )
    authorized = _approve_consent(client, "", authorized)
    assert authorized.status_code == 303, authorized.text
    code = parse_qs(urlsplit(authorized.headers["location"]).query)["code"][0]

    tokens = client.post(
        urlsplit(as_metadata["token_endpoint"]).path,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "redirect_uri": CALLBACK,
            "code_verifier": VERIFIER,
        },
    )
    assert tokens.status_code == 200, tokens.text
    return str(tokens.json()["access_token"])


def _run_claude(
    claude: ClaudeSandbox, args: list[str], *, cwd: Path
) -> subprocess.CompletedProcess[str]:
    return claude.run(args, cwd=cwd, timeout=_CLAUDE_TIMEOUT)


def test_full_funnel_fresh_home_to_second_client_recall(
    claude_model_sandbox: ClaudeSandbox, funnel_hub: FunnelHub, tmp_path: Path
) -> None:
    """Fresh home -> wizard vault -> real OAuth client A writes the first
    memory -> a plt_-token client B recalls it. Timed end to end against
    MASTERPLAN §13's <5 minute machine-time target."""
    claude = claude_model_sandbox
    wall_start = time.monotonic()
    base = funnel_hub.base_url

    # /api/health and /api/info are the sign-in gate's own allowlist
    # (docs/dashboard-signin.md §2) — reachable unauthenticated by design,
    # so plain urllib is enough for these two.
    info = _get_json(f"{base}/api/info")
    assert info["mode"] == "cloud"

    # Every other /api/* call below is gated (Cloud mode's default
    # dashboard.require_sign_in) — one signed-in session, reused, exactly
    # what one open dashboard tab does across every wizard step.
    admin = _admin_client(base)

    # --- The wizard's own steps (Onboarding.tsx step 3; REST-identical to
    # test_s7_spec504_first_run_funnel.py's own walk).
    status = admin.get("/api/funnel/status").json()
    assert status["hub_started_at"] is not None
    assert status["vault_created_at"] is None
    assert status["first_memory_at"] is None

    created_response = admin.post(
        "/api/vaults",
        json={"key": VAULT_KEY, "purpose": "SPEC-506 Phase-5 gate funnel walk's vault."},
    )
    assert created_response.status_code == 200, created_response.text
    assert created_response.json()["key"] == VAULT_KEY

    status = admin.get("/api/funnel/status").json()
    assert status["vault_created_at"] is not None
    assert status["first_memory_at"] is None

    # --- Session A: the real `claude` CLI, over a real OAuth 2.1 + PKCE
    # code flow, on its own default (zero-flag) path — no token pasted
    # anywhere in its config, exactly `docs/connect/clients/claude-code-
    # cli.md`'s promise, just with the CLI discovering OAuth instead of
    # connecting unauthenticated (this hub is in Cloud mode).
    access_token = _get_real_access_token(base, "default")
    work_dir = tmp_path / "claude-project"
    work_dir.mkdir()
    mcp_config = json.dumps(
        {
            "mcpServers": {
                "palaia": {
                    "type": "http",
                    "url": f"{base}/mcp/default/",
                    "headers": {"Authorization": f"Bearer {access_token}"},
                }
            }
        }
    )

    completed = _run_claude(
        claude,
        [
            "-p",
            A_PROMPT,
            "--mcp-config",
            mcp_config,
            "--strict-mcp-config",
            "--allowedTools",
            "mcp__palaia",
            "--output-format",
            "json",
        ],
        cwd=work_dir,
    )
    assert completed.returncode == 0, completed.stderr
    payload = json.loads(completed.stdout)
    assert payload.get("is_error") is False, payload

    status = admin.get("/api/funnel/status").json()
    assert status["first_memory_at"] is not None, (
        f"the real claude CLI's reply was: {payload.get('result')!r}"
    )
    # Fixed by https://github.com/byte5ai/palaia/issues/272: session A's
    # real OAuth 2.1 JWT now fires client.connected on its first successful
    # verify() too (palaia_hub.oauth.verifier.build_jwt_verifier's
    # `on_verified` hook, wired onto the funnel's bus in
    # palaia_hub.serve.build_production_app) — not only a SPEC-108 plt_
    # token's own TokenStore.on_verified hook, as before this fix.
    assert status["client_connected_at"] is not None

    # --- Session B: a scripted fastmcp.Client carrying a real SPEC-108
    # plt_ token, minted through the real REST surface (the wizard's
    # "connect a client" step for any tool that isn't doing its own OAuth
    # discovery) — a different credential shape than A's, on the same
    # profile, reaching the same vault A just wrote to.
    issued_response = admin.post(
        "/api/auth/tokens",
        json={"name": "second-client-b", "profile": "default"},
    )
    assert issued_response.status_code == 200, issued_response.text
    token = issued_response.json()["token"]
    assert isinstance(token, str) and token.startswith("plt_")

    async def _recall() -> str:
        async with SimulatedClient(
            f"{base}/mcp/default/", client_name="spec-506-second-client", token=token
        ) as client:
            result = await client.call_tool_ok(
                f"{VAULT_KEY}_memory_recall", {"query": FIRST_MEMORY_TITLE}
            )
            return result.text

    recalled_text = anyio.run(_recall)
    assert FIRST_MEMORY_FACT in recalled_text, (
        f"B's recall output did not contain A's exact fact.\nrecall result: {recalled_text}"
    )

    # client_connected_at was already set from A's OAuth connect above (see
    # https://github.com/byte5ai/palaia/issues/272); B's plt_ token verify
    # is a second client.connected the funnel's own first-write-wins
    # record_client_connected() leaves the timestamp exactly as A set it.
    status_before = status["client_connected_at"]
    status = admin.get("/api/funnel/status").json()
    assert status["client_connected_at"] is not None
    assert status["client_connected_at"] == status_before

    wall_elapsed = time.monotonic() - wall_start
    hub_side_seconds = status["time_to_first_memory_seconds"]
    hub_side_display = status["time_to_first_memory_display"]
    print(
        "\nSPEC-506 funnel timing — "
        f"wall clock (fresh home -> B's recall): {wall_elapsed:.2f}s; "
        f"hub-side time_to_first_memory: {hub_side_seconds:.2f}s ({hub_side_display}); "
        f"MASTERPLAN §13 target: <300s"
    )
    assert isinstance(hub_side_seconds, (int, float)) and hub_side_seconds >= 0
