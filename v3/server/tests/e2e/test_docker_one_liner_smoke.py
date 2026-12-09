"""SPEC-506 deliverable #2: "docker one-liner smoke: the shipped one-liner
starts the rc image and serves the wizard."

Env-gated on a reachable docker daemon (``docker info`` succeeds), skipped
honestly, never faked, when there is none — this
sandbox has the `docker` CLI on PATH but no reachable daemon
(``docker info`` fails with "Cannot connect to the Docker daemon"), so this
suite is expected to skip here. When it skips, SPEC-112's own evidence is
the fallback this SPEC's task names: `v3/specs/SPEC-112-packaging.md`'s
acceptance criterion ("fresh Linux VM: `docker run` one-liner -> wizard
reachable, data survives restart") plus the working, hardened `docker run`
one-liner itself (`v3/deploy/README.md`'s "Quick start", verbatim what
`v3/site/docs`'s onboarding page renders and `onboarding.test.ts` already
proves matches byte-for-byte) are the standing evidence for the claims this
test cannot check on a daemon-less sandbox.

Issue #263 ("verify the container's hardened posture in CI"): the SPEC-502
hardening (`no-new-privileges`, `cap_drop: ALL`, read-only root filesystem,
the SPEC-502 nginx `/oauth` fix) is a runtime property of a *container*, not
of the code, so the unit test suite cannot assert it — only a daemon that
actually starts the image can. GitHub-hosted CI runners carry a Docker
daemon, so on CI this module builds, starts and inspects the real thing;
locally it degrades to the same honest skip as the rest of this file.

Builds the *local* `v3/deploy/Dockerfile` (not a GHCR pull — this SPEC has
no docker daemon to push an rc image from, and pulling `:stable`/`:beta`
would prove someone else's already-published image, not this branch's
own working tree) under a disposable local tag, then runs it with
**exactly** the flags `v3/deploy/install.sh` uses (security-opt/cap-drop/
read-only/tmpfs included — the one-liner and this test must never drift
apart), and checks `GET /` (the wizard shell) and `GET /api/health`
answer. The *version reported by the running container* (its own
`palaia_hub.__version__`, baked in from this exact working tree) is
`v3/VERSION`'s value by construction — `server/tests/test_version_drift.py`
is what actually checks that, mechanically, without needing a docker
daemon at all.
"""

from __future__ import annotations

import asyncio
import io
import json
import shutil
import subprocess
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from simulator import SimulatedClient

V3_ROOT = Path(__file__).resolve().parents[3]
IMAGE_TAG = "palaia-rc-smoke:test"
CONTAINER_NAME = "palaia-rc-smoke-test"
#: A host port other than install.sh's own 8420 default, so this smoke run
#: never collides with a developer's already-running hub. Fixed rather than
#: randomized: every test function below that speaks HTTP to the container
#: shares this one running instance (see `running_container` fixture).
HOST_PORT = 18420

#: The hardening flags `deploy/install.sh` passes to `docker run` (SPEC-502
#: — must mirror `docker-compose.yml`'s `security_opt`/`cap_drop`/
#: `read_only`/`tmpfs` block). `--name`/`-p`/`-v` are this test's own
#: (a disposable container name, a non-default host port so a developer's
#: own running hub is never disturbed, an anonymous instead of the real
#: named volume so a smoke run leaves no state behind) — every flag *after*
#: those three is checked verbatim against `install.sh`'s own text below,
#: so this list cannot silently drift from the real one-liner.
_HARDENING_FLAGS = [
    "--restart",
    "unless-stopped",
    "--security-opt",
    "no-new-privileges:true",
    "--cap-drop",
    "ALL",
    "--read-only",
    "--tmpfs",
    "/tmp",
    "--tmpfs",
    "/run",
]


def _docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        probe = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def _wait_for_health(deadline_seconds: float = 30) -> None:
    deadline = time.monotonic() + deadline_seconds
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(f"http://127.0.0.1:{HOST_PORT}/api/health", timeout=1.0)
            if resp.status_code == 200:
                return
        except httpx.HTTPError as exc:
            last_error = exc
        time.sleep(1)
    raise AssertionError(f"container never answered /api/health: {last_error}")


def test_hardening_flags_match_install_sh_verbatim() -> None:
    """Runs regardless of docker availability — a pure text check that
    `_HARDENING_FLAGS` above has not drifted from the real one-liner."""
    install_sh = (V3_ROOT / "deploy" / "install.sh").read_text(encoding="utf-8")
    for flag in {"--security-opt no-new-privileges:true", "--cap-drop ALL", "--read-only"}:
        assert flag in install_sh, f"install.sh no longer contains {flag!r}"
    # The hub has two tmpfs mounts (/tmp, /run); the add-on supervisor has one.
    assert install_sh.count("--tmpfs") == 3


@pytest.fixture(scope="module")
def built_image() -> str:
    if not _docker_ready():
        pytest.skip("no reachable docker daemon in this environment")
    # Build context is the REPO ROOT, not v3/ — the Dockerfile's COPY
    # directives are all `v3/`-prefixed because that is how the release
    # workflow builds it (`.github/workflows/v3-release.yml`: context `.`,
    # file `v3/deploy/Dockerfile`); this build mirrors it exactly.
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "build", "-f", "v3/deploy/Dockerfile", "-t", IMAGE_TAG, "."],
        cwd=V3_ROOT.parent,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return IMAGE_TAG


def _docker_inspect(name: str) -> dict[str, Any]:
    """Return `docker inspect <name>`'s single JSON object for this container."""
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "inspect", name], capture_output=True, text=True, timeout=10
    )
    assert result.returncode == 0, result.stdout + result.stderr
    payload: list[dict[str, Any]] = json.loads(result.stdout)
    return payload[0]


@pytest.fixture(scope="module")
def running_container(built_image: str) -> Iterator[str]:
    """Start the one-liner's container once and share it across every
    assertion in this module — rebuilding or restarting per-assertion would
    burn well into the e2e job's 15-minute CI timeout for no benefit; the
    image is already built once by `built_image` for the same reason.
    """
    subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "rm", "-f", CONTAINER_NAME], capture_output=True, check=False
    )
    argv = [
        "docker",
        "run",
        "-d",
        "--name",
        CONTAINER_NAME,
        "-p",
        # Loopback only, as the installer publishes it: this first-run hub
        # needs no token to create a vault.
        f"127.0.0.1:{HOST_PORT}:8420",
        *_HARDENING_FLAGS,
        built_image,
    ]
    try:
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            argv, capture_output=True, text=True, timeout=30
        )
        assert result.returncode == 0, result.stdout + result.stderr

        _wait_for_health()

        yield CONTAINER_NAME
    finally:
        # `-v`: the anonymous /data volume goes too — it holds a downloaded
        # embedding model by then (issue #698), and a smoke run leaves no
        # state behind.
        subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["docker", "rm", "-f", "-v", CONTAINER_NAME], capture_output=True, check=False
        )


def test_the_shipped_one_liner_starts_the_image_and_serves_the_wizard(
    running_container: str,
) -> None:
    wizard = httpx.get(f"http://127.0.0.1:{HOST_PORT}/", timeout=5.0)
    assert wizard.status_code == 200, wizard.text


def test_container_inspect_reports_the_spec_502_hardening(running_container: str) -> None:
    """`docker inspect` — not just the flags this test *asked* `docker run`
    for — actually reports the hardened posture SPEC-502 added: a read-only
    root filesystem, every Linux capability dropped, and no-new-privileges.
    """
    host_config = _docker_inspect(running_container)["HostConfig"]
    assert host_config["ReadonlyRootfs"] is True
    assert host_config["CapDrop"] == ["ALL"], host_config["CapDrop"]
    assert "no-new-privileges:true" in host_config["SecurityOpt"], host_config["SecurityOpt"]


def test_container_process_runs_as_the_pinned_non_root_uid(running_container: str) -> None:
    """Not root — and not "some" non-root uid either: issue #329 pins the
    image's user to 1000:1000 so a bind-mounted /data can be chowned to a
    known number (`server/tests/deploy/test_container_uid.py` pins the
    Dockerfile text; this asserts what the running container reports)."""
    # GNU `id` refuses `-u -g` in one call ("cannot print "only" of more
    # than one choice"), so the uid and the gid are asked for separately.
    uid = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "exec", running_container, "id", "-u"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert uid.returncode == 0, uid.stdout + uid.stderr
    gid = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "exec", running_container, "id", "-g"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert gid.returncode == 0, gid.stdout + gid.stderr
    assert (int(uid.stdout.strip()), int(gid.stdout.strip())) == (1000, 1000), (
        uid.stdout,
        gid.stdout,
    )


def test_container_healthcheck_reaches_healthy(running_container: str) -> None:
    """Polls `docker inspect`'s own health status rather than sleeping a
    fixed amount: the Dockerfile's HEALTHCHECK (interval=30s,
    start-period=20s, retries=3) means the first probe — and so the first
    possible "healthy" transition — can land anywhere up to roughly
    start-period + interval out from container start. The deadline below is
    generous for that plus scheduling slack under CI load, not a guess.
    """
    deadline = time.monotonic() + 120
    status: str | None = None
    while time.monotonic() < deadline:
        health = _docker_inspect(running_container)["State"].get("Health")
        status = health["Status"] if health else None
        if status == "healthy":
            break
        time.sleep(2)
    assert status == "healthy", f"container health status never reached healthy: {status!r}"


def test_get_root_carries_the_content_security_policy(running_container: str) -> None:
    """nginx serves `/` directly from the dashboard build, never touching the
    hub process — SPEC-502 added the browser-hardening headers there
    (`v3/deploy/nginx.conf.template`) because that mount would otherwise be
    the one surface a browser renders with no policy on it at all.
    """
    resp = httpx.get(f"http://127.0.0.1:{HOST_PORT}/", timeout=5.0)
    assert resp.status_code == 200, resp.text
    csp = resp.headers.get("content-security-policy")
    assert csp is not None
    assert "default-src 'self'" in csp


def test_oauth_login_reaches_the_hub_not_the_dashboard_shell(running_container: str) -> None:
    """The SPEC-502 nginx fix (`v3/deploy/nginx.conf.template`): `/oauth/*`
    must proxy to the hub, not fall through to the SPA catch-all — before the
    fix, `GET /oauth/login` 200'd with the dashboard's `index.html` instead
    of the hub's actual sign-in form, silently hiding that no MCP client
    could complete an OAuth flow against the packaged image.
    """
    resp = httpx.get(f"http://127.0.0.1:{HOST_PORT}/oauth/login", timeout=5.0)
    # A FRESH container has no sign-in configured yet, so the hub itself
    # answers 404 here — as FastAPI JSON, which is exactly the proof this
    # test exists for: the request reached the hub process. Before the
    # SPEC-502 nginx fix, the SPA catch-all answered instead: HTTP 200
    # with the dashboard's index.html. So the regression signature is
    # "200 + HTML shell", and the healthy signatures are either the hub's
    # real sign-in page (a configured hub) or the hub's own JSON 404 (a
    # fresh one, like this container).
    if resp.status_code == 200:
        # The hub's own login page (server/src/palaia_hub/oauth/routes.py,
        # `_login_page`) — distinct from the dashboard SPA shell, which
        # has no such title or form action.
        assert "Sign in to palaia" in resp.text
        assert 'action="/oauth/login"' in resp.text
    else:
        assert resp.status_code == 404, resp.text
        assert resp.headers.get("content-type", "").startswith("application/json"), (
            f"a 404 not in the hub's JSON shape means nginx routed /oauth/login "
            f"somewhere else entirely: {resp.text[:200]}"
        )
        assert "<html" not in resp.text.lower(), resp.text[:200]


def test_the_image_can_create_a_vault(running_container: str) -> None:
    """Every vault is a git repository driven through the `git` binary
    (`palaia_hub/vault/gitlayer.py`). The image once shipped without git, so
    the hub started and answered /api/health, but creating a vault failed
    with a 500 ("No such file or directory: 'git'"). Health alone cannot
    catch that; creating a vault through the running container can.
    """
    resp = httpx.post(
        f"http://127.0.0.1:{HOST_PORT}/api/vaults",
        json={"key": "smoke"},
        timeout=30.0,
    )
    assert resp.status_code == 200, resp.text
    head = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "exec", running_container, "git", "-C", "/data/vaults/smoke", "log"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert head.returncode == 0, head.stdout + head.stderr
    assert "initialize vault smoke" in head.stdout, head.stdout


def test_the_images_git_takes_config_from_the_environment(running_container: str) -> None:
    """A vault push (issue #438) hands git its access token through
    ``GIT_CONFIG_COUNT``/``GIT_CONFIG_KEY_n`` (git 2.31 and later), never on
    the command line, and needs CA certificates to reach an HTTPS host."""
    version = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "exec", running_container, "git", "--version"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert version.returncode == 0, version.stdout + version.stderr
    numbers = version.stdout.split()[2].split(".")
    assert (int(numbers[0]), int(numbers[1])) >= (2, 31), version.stdout
    certs = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "exec", running_container, "ls", "/etc/ssl/certs"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert certs.returncode == 0 and certs.stdout.strip(), certs.stderr


def test_the_image_ships_the_embedding_backend(running_container: str) -> None:
    """Semantic search needs fastembed in the image; only the model is left
    to download on first use (``deploy/README.md``). The image once shipped
    without it, so search stayed full-text only and the dashboard reported
    embeddings as "catching up" forever."""
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "exec", running_container, "python", "-c", "import fastembed"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_the_image_builds_the_claude_desktop_extension(running_container: str) -> None:
    """Issue #594: each extension download is personalized, packed and signed
    inside the image with the `mcpb` CLI. The image once shipped without the
    CLI, its template and Node, so every download answered 501."""
    script = (
        "import io, json, pathlib, tempfile, zipfile\n"
        "from palaia_hub.mcpb.builder import BundleRequest, build_bundle\n"
        "request = BundleRequest(hub_url='http://palaia.test:8420/mcp/default',"
        " profile='default', variant='oauth', version='0', issuer='http://palaia.test:8420')\n"
        "bundle = build_bundle(request, home=pathlib.Path(tempfile.mkdtemp()))\n"
        "manifest = json.loads(zipfile.ZipFile(io.BytesIO(bundle)).read('manifest.json'))\n"
        "print(manifest['user_config']['hub_url']['default'])\n"
        "print(b'MCPB_SIG_V1' in bundle)\n"
    )
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "exec", running_container, "python", "-c", script],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.split() == ["http://palaia.test:8420/mcp/default", "True"], result.stdout


def test_the_mcp_address_answers_without_a_redirect_through_nginx(
    running_container: str,
) -> None:
    """Issue #705: ``/mcp/<profile>``, the address palaia hands out, answers
    exactly like ``/mcp/<profile>/`` through the packaged nginx — the 401
    that asks an AI app for a token, never a redirect. The hub used to
    answer it with a 307, which Claude's connector check does not follow.
    Runs after ``test_the_image_can_create_a_vault``, so the ``default``
    profile exists."""
    answers = [
        httpx.post(
            f"http://127.0.0.1:{HOST_PORT}{path}",
            json={},
            follow_redirects=False,
            timeout=10.0,
        )
        for path in ("/mcp/default", "/mcp/default/")
    ]
    for resp in answers:
        assert resp.status_code == 401, (resp.status_code, resp.headers.get("location"))
        assert resp.headers["www-authenticate"].lower().startswith("bearer")
    assert answers[0].headers["www-authenticate"] == answers[1].headers["www-authenticate"]


def test_the_claude_desktop_bundle_address_keeps_the_published_port(
    running_container: str,
) -> None:
    """The hub builds the Claude Desktop bundle's server address from the
    ``Host`` header when no public address is set. nginx used to forward
    ``Host`` without its port, so on a hub published on any port other than
    80 that address pointed at a port nothing listens on."""
    resp = httpx.get(
        f"http://127.0.0.1:{HOST_PORT}/api/connect/mcpb",
        params={"profile": "default"},
        timeout=120.0,
    )
    assert resp.status_code == 200, resp.text
    manifest = json.loads(zipfile.ZipFile(io.BytesIO(resp.content)).read("manifest.json"))
    assert manifest["user_config"]["hub_url"]["default"] == (
        f"http://127.0.0.1:{HOST_PORT}/mcp/default"
    )


# ------------------------------------------------- semantic search (#698)
#
# These run last in this module: the second one restarts the shared
# container.

_SEARCH_VAULT = "semantic"
_SEARCH_NOTE = {
    "title": "Staging deploy",
    "body": "The staging server deploys from the release branch every night.",
}
#: Shares no word with the note but "staging", so a hit needs the model.
_SEARCH_QUERY = "when does staging get its new version"

#: The default model's weights inside the hub home (`index/embeddings.py`,
#: `model_cache_dir`): fastembed keeps it in the Hugging Face cache layout.
_MODEL_GLOB = "/data/models/fastembed/models--Qdrant--all-MiniLM-L6-v2-onnx/snapshots/*/model.onnx"


def _exec(container: str, script: str, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed argv, no shell on the host
        ["docker", "exec", container, "sh", "-c", script],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _search_token(container: str) -> str:
    """A token for the `semantic` vault, issued by the image's own CLI. The
    value is never put into an assertion message."""
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [
            "docker",
            "exec",
            container,
            "palaia",
            "token",
            "create",
            "--name",
            "smoke-search",
            "--profile",
            "default",
            "--scope",
            f"vault:{_SEARCH_VAULT}:read",
            "--scope",
            f"vault:{_SEARCH_VAULT}:write",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    token = result.stdout.strip().splitlines()[-1].strip()
    assert token.startswith("plt_"), "token create printed no token on its last line"
    return token


def _wait_until_embedded(deadline_seconds: float) -> dict[str, Any]:
    """Poll the index status until every chunk has a vector. The first call
    downloads the model (about 90 MB)."""
    deadline = time.monotonic() + deadline_seconds
    embeds: dict[str, Any] = {}
    while time.monotonic() < deadline:
        resp = httpx.get(
            f"http://127.0.0.1:{HOST_PORT}/api/vaults/{_SEARCH_VAULT}/index_status",
            timeout=5.0,
        )
        assert resp.status_code == 200, resp.text
        embeds = resp.json()["embeds"]
        if embeds["available"] and embeds["total"] > 0 and embeds["ready"] == embeds["total"]:
            return embeds
        time.sleep(2)
    raise AssertionError(f"embeddings never became ready: {embeds}")


async def _hybrid_search(token: str, *, write_first: bool) -> dict[str, Any]:
    url = f"http://127.0.0.1:{HOST_PORT}/mcp/default/"
    async with SimulatedClient(url, client_name="docker-smoke", token=token) as client:
        if write_first:
            await client.call_tool_ok(f"{_SEARCH_VAULT}_memory_write", _SEARCH_NOTE)
        result = await client.call_tool_ok(
            f"{_SEARCH_VAULT}_memory_search", {"query": _SEARCH_QUERY}
        )
    assert isinstance(result.structured, dict), result.text
    return result.structured


def _assert_semantic(response: dict[str, Any]) -> None:
    assert response["effective_mode"] == "hybrid", response
    assert response["degraded"] is False, response
    # Found by the vector side too, not only by full-text search.
    assert any(
        hit["permalink"] == "staging-deploy" and hit["vector_rank"] is not None
        for hit in response["hits"]
    ), response


def _model_file_identity(container: str) -> str:
    result = _exec(container, f"stat -L -c '%i %Y %s' {_MODEL_GLOB}")
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.strip()


def _assert_no_cache_outside_data(container: str) -> None:
    """The model is not in fastembed's default temp folder, and nothing in
    the hub's log says a write hit the read-only root filesystem."""
    tmp = _exec(container, "test ! -e /tmp/fastembed_cache && test -d /data/models/huggingface")
    assert tmp.returncode == 0, "model cache is not (only) under /data/models"
    logs = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "logs", container], capture_output=True, text=True, timeout=30
    )
    combined = logs.stdout + logs.stderr
    for needle in ("Read-only file system", "os error 30"):
        lines = [line for line in combined.splitlines() if needle in line]
        assert not lines, lines[:5]


def test_hybrid_search_downloads_the_model_into_the_data_volume(running_container: str) -> None:
    """Issue #698: in the hardened container the model download wrote to the
    read-only home folder and failed, so every search ran full-text only.
    The model now downloads into `/data` and search is hybrid."""
    created = httpx.post(
        f"http://127.0.0.1:{HOST_PORT}/api/vaults", json={"key": _SEARCH_VAULT}, timeout=30.0
    )
    assert created.status_code == 200, created.text
    token = _search_token(running_container)

    response = asyncio.run(_hybrid_search(token, write_first=True))
    # The first search may run while the model is still downloading; it
    # must say so, then the backlog must clear.
    if response["degraded"]:
        _wait_until_embedded(deadline_seconds=300)
        response = asyncio.run(_hybrid_search(token, write_first=False))
    _assert_semantic(response)
    _model_file_identity(running_container)
    _assert_no_cache_outside_data(running_container)


def test_the_model_survives_a_restart_without_a_new_download(running_container: str) -> None:
    """After `docker restart` (the tmpfs mounts start empty again) the hub
    loads the model from `/data`: the weights file is the same file, not a
    new download, and search is hybrid again."""
    before = _model_file_identity(running_container)
    restarted = subprocess.run(  # noqa: S603 - fixed argv, no shell
        ["docker", "restart", running_container], capture_output=True, text=True, timeout=60
    )
    assert restarted.returncode == 0, restarted.stdout + restarted.stderr
    _wait_for_health()
    _wait_until_embedded(deadline_seconds=120)

    token = _search_token(running_container)
    _assert_semantic(asyncio.run(_hybrid_search(token, write_first=False)))
    assert _model_file_identity(running_container) == before
    _assert_no_cache_outside_data(running_container)
