"""The control API: token, add-on-level bodies only, errors."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import stat
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from palaia_hub.market.install import _T as install_texts
from palaia_hub.market.install import _reason
from palaia_hub.market.supervisor_client import (
    IMAGE_PULL_FAILED,
    SupervisorBusy,
    SupervisorClient,
    SupervisorRequestError,
    SupervisorUnavailable,
)
from palaia_hub.security.addon_origin import NETWORKS_NAME, AddonNetwork, AddonNetworks
from palaia_hub.supervisor import server as server_module
from palaia_hub.supervisor.api import build_supervisor_app
from palaia_hub.supervisor.docker_api import (
    DockerAPIError,
    DockerEngine,
    demux_logs,
    socket_path_from_env,
)
from palaia_hub.supervisor.policy import AddonSpec
from palaia_hub.supervisor.server import (
    SupervisorSettings,
    bind_control_socket,
    write_networks,
    write_token,
)
from palaia_hub.supervisor.service import AddonSupervisor, DataVolume

from .conftest import FakeDocker

pytestmark = pytest.mark.anyio

TOKEN = "t0ken"
IMAGE = f"ghcr.io/byte5ai/palaia-browser:0.1.0@sha256:{'d' * 64}"


async def _client(engine: DockerEngine) -> httpx.AsyncClient:
    supervisor = AddonSupervisor(engine, hub_container=None)
    await supervisor.start()
    app = build_supervisor_app(supervisor, token=TOKEN)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://sup")


async def test_every_call_needs_the_token(engine: DockerEngine) -> None:
    async with await _client(engine) as client:
        for method, path in [
            ("GET", "/v1/info"),
            ("GET", "/v1/addons"),
            ("PUT", "/v1/addons/browser"),
            ("DELETE", "/v1/addons/browser"),
            ("POST", "/v1/hub/attach"),
        ]:
            response = await client.request(method, path, headers={"Authorization": "Bearer no"})
            assert response.status_code == 401, path
            response = await client.request(method, path)
            assert response.status_code == 401, path


async def test_install_through_the_api(engine: DockerEngine, fake_docker: FakeDocker) -> None:
    auth = {"Authorization": f"Bearer {TOKEN}"}
    async with await _client(engine) as client:
        response = await client.put(
            "/v1/addons/browser", json={"image": IMAGE, "port": 8931}, headers=auth
        )
        assert response.status_code == 200, response.text
        assert response.json()["state"] == "running"
        listed = await client.get("/v1/addons", headers=auth)
        assert [a["key"] for a in listed.json()] == ["browser"]
        logs = await client.get("/v1/addons/browser/logs", headers=auth)
        assert logs.json() == {"logs": "hello\n"}
        health = await client.get("/v1/addons/browser/health", headers=auth)
        assert health.json() == {"output": None}
        assert (await client.get("/v1/addons/browser/health")).status_code == 401
        removed = await client.delete("/v1/addons/browser", headers=auth)
        assert removed.status_code == 204
    assert not fake_docker.containers


async def test_a_body_asking_for_more_is_refused(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    auth = {"Authorization": f"Bearer {TOKEN}"}
    async with await _client(engine) as client:
        for extra in ({"privileged": True}, {"binds": ["/:/host"]}, {"network_mode": "host"}):
            response = await client.put(
                "/v1/addons/browser", json={"image": IMAGE, "port": 8931, **extra}, headers=auth
            )
            assert response.status_code == 422, extra
        bad_key = await client.put(
            "/v1/addons/Bad_Key", json={"image": IMAGE, "port": 8931}, headers=auth
        )
        assert bad_key.status_code == 400
    assert not fake_docker.created


async def test_docker_errors_come_back_as_bad_gateway(
    engine: DockerEngine, fake_docker: FakeDocker
) -> None:
    fake_docker.pull_error = "denied"
    auth = {"Authorization": f"Bearer {TOKEN}"}
    async with await _client(engine) as client:
        response = await client.put(
            "/v1/addons/browser", json={"image": IMAGE, "port": 8931}, headers=auth
        )
    assert response.status_code == 502
    assert "denied" in response.json()["detail"]
    # The hub says this one in the owner's language (#1293).
    assert response.json()["code"] == "image_pull_failed"


def test_the_token_and_socket_are_only_for_the_hub_user(tmp_path: Path) -> None:
    settings = SupervisorSettings(
        control_dir=tmp_path / "control",
        hub_uid=os.getuid(),
        hub_gid=os.getgid(),
        docker_socket="/var/run/docker.sock",
        hub_container=None,
    )
    token = write_token(settings)
    token_file = settings.control_dir / "token"
    assert token_file.read_text() == token and len(token) >= 40
    assert stat.S_IMODE(token_file.stat().st_mode) == 0o600
    sock = bind_control_socket(settings)
    try:
        sock_path = settings.control_dir / "supervisor.sock"
        assert stat.S_ISSOCK(sock_path.stat().st_mode)
        assert stat.S_IMODE(sock_path.stat().st_mode) == 0o600
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(sock_path))
        client.close()
    finally:
        sock.close()
    # A second start writes a new token.
    assert write_token(settings) != token
    # The add-ons' networks reach the hub the same way (issue #1450).
    write_networks(settings, [AddonNetwork("172.30.0.0/16", "172.30.0.1")])
    path = settings.control_dir / NETWORKS_NAME
    assert path.stat().st_mode & 0o777 == 0o600
    assert AddonNetworks(path).contains("172.30.0.2")


async def test_the_control_socket_is_bound_only_once_the_supervisor_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The health check and the installers take a listening control socket
    for a working supervisor (review of rc16, #879): while Docker refuses,
    no socket is there, not even one an earlier run left behind."""
    settings = SupervisorSettings(
        control_dir=tmp_path / "control",
        hub_uid=os.getuid(),
        hub_gid=os.getgid(),
        docker_socket=str(tmp_path / "docker.sock"),
        hub_container=None,
    )
    settings.control_dir.mkdir()
    sock_path = settings.control_dir / "supervisor.sock"
    sock_path.write_text("left by an earlier run")
    seen: list[tuple[str, bool]] = []

    async def start(_self: AddonSupervisor) -> None:
        seen.append(("start", sock_path.exists()))
        if len(seen) < 3:
            raise DockerAPIError("connection refused")

    async def info(_self: AddonSupervisor) -> SimpleNamespace:
        return SimpleNamespace(
            docker_version="27.0", api_version="1.47", hub_container=None, hub_network="none"
        )

    async def serve(_self: object, sockets: list[socket.socket]) -> None:
        seen.append(("serve", stat.S_ISSOCK(sock_path.stat().st_mode)))
        for sock in sockets:
            sock.close()

    monkeypatch.setattr(server_module, "DOCKER_RETRY_SECONDS", 0.01)
    monkeypatch.setattr(AddonSupervisor, "start", start)
    monkeypatch.setattr(AddonSupervisor, "info", info)
    monkeypatch.setattr(server_module.uvicorn.Server, "serve", serve)

    await server_module.serve(settings, write_token(settings))

    assert seen == [("start", False), ("start", False), ("start", False), ("serve", True)]


async def test_the_networks_are_reported_as_long_as_the_supervisor_serves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue #1450."""
    settings = SupervisorSettings(
        control_dir=tmp_path / "control",
        hub_uid=os.getuid(),
        hub_gid=os.getgid(),
        docker_socket=str(tmp_path / "docker.sock"),
        hub_container=None,
    )
    seen: list[str] = []

    async def start(_self: AddonSupervisor) -> None:
        return None

    async def info(_self: AddonSupervisor) -> SimpleNamespace:
        return SimpleNamespace(
            docker_version="27.0", api_version="1.47", hub_container=None, hub_network="none"
        )

    async def keep(_self: AddonSupervisor) -> None:
        seen.append("reporting")
        try:
            await asyncio.Event().wait()
        finally:
            seen.append("ended")

    async def serve(_self: object, sockets: list[socket.socket]) -> None:
        await asyncio.sleep(0)
        seen.append("served")
        for sock in sockets:
            sock.close()

    monkeypatch.setattr(AddonSupervisor, "start", start)
    monkeypatch.setattr(AddonSupervisor, "info", info)
    monkeypatch.setattr(AddonSupervisor, "keep_networks_reported", keep)
    monkeypatch.setattr(server_module.uvicorn.Server, "serve", serve)

    await server_module.serve(settings, write_token(settings))

    assert seen == ["reporting", "served", "ended"]


def test_the_hub_is_named_or_its_network_declared_never_both() -> None:
    assert SupervisorSettings.from_env({"PALAIA_HUB_CONTAINER": "palaia"}).hub_container == "palaia"
    shared = SupervisorSettings.from_env({"PALAIA_HUB_NETWORK": "host"})
    assert shared.hub_on_daemon_network and shared.hub_container is None
    with pytest.raises(ValueError, match="not both"):
        SupervisorSettings.from_env(
            {"PALAIA_HUB_CONTAINER": "palaia", "PALAIA_HUB_NETWORK": "host"}
        )
    with pytest.raises(ValueError, match="'host' or unset"):
        SupervisorSettings.from_env({"PALAIA_HUB_NETWORK": "bridge"})


def test_only_unix_docker_hosts_are_accepted() -> None:
    assert socket_path_from_env(None) == "/var/run/docker.sock"
    assert socket_path_from_env("unix:///data/docker.sock") == "/data/docker.sock"
    with pytest.raises(Exception, match="unix socket"):
        socket_path_from_env("tcp://10.0.0.1:2375")


def test_logs_are_demultiplexed() -> None:
    frames = b"\x01\x00\x00\x00\x00\x00\x00\x03out" + b"\x02\x00\x00\x00\x00\x00\x00\x03err"
    assert demux_logs(frames) == "outerr"
    assert demux_logs(b"plain tty output") == "plain tty output"


async def test_an_old_daemon_is_refused(fake_docker: FakeDocker) -> None:
    fake_docker.api_version = "1.40"
    engine = DockerEngine(transport=httpx.MockTransport(fake_docker.handler))
    with pytest.raises(Exception, match="too old"):
        await engine.negotiate()
    await engine.aclose()


async def test_a_newer_daemon_is_spoken_to_at_the_tested_version(fake_docker: FakeDocker) -> None:
    fake_docker.api_version = "1.60"
    engine = DockerEngine(transport=httpx.MockTransport(fake_docker.handler))
    await engine.negotiate()
    await engine.inspect_container("x")
    await engine.aclose()
    assert "GET /v1.51/containers/x/json" in fake_docker.calls


async def test_the_hub_reads_the_health_output_and_tolerates_an_older_supervisor(
    engine: DockerEngine, fake_docker: FakeDocker, tmp_path: Path
) -> None:
    """Issue #1204: the hub's client asks for the health check's output; a
    supervisor from before that endpoint answers 404, which means "nothing
    to say", never an error."""
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")
    supervisor = AddonSupervisor(engine, hub_container=None)
    await supervisor.start()
    app = build_supervisor_app(supervisor, token=TOKEN)
    client = SupervisorClient(tmp_path, transport=httpx.ASGITransport(app=app))
    await client.apply("browser", AddonSpec(image=IMAGE, port=8931))
    assert await client.health_output("browser") is None
    fake_docker.containers["palaia-addon-browser"]["State"]["Health"] = {
        "Log": [{"ExitCode": 0, "Output": '{"route":{"route":"direct"}}'}]
    }
    assert await client.health_output("browser") == '{"route":{"route":"direct"}}'

    older = SupervisorClient(
        tmp_path,
        transport=httpx.MockTransport(lambda _r: httpx.Response(404, json={"detail": "Not Found"})),
    )
    assert await older.health_output("browser") is None


async def test_the_hub_waits_only_briefly_for_the_health_output(tmp_path: Path) -> None:
    """#1207: every listing of the installed add-ons asks for it; a slow
    answer costs seconds, not the client's 30-second default."""
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")
    timeouts: list[dict[str, float]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        timeouts.append(request.extensions["timeout"])
        return httpx.Response(200, json={"output": None})

    client = SupervisorClient(tmp_path, transport=httpx.MockTransport(handler))
    assert await client.health_output("browser") is None
    assert timeouts and timeouts[0]["read"] <= 3.0


async def test_the_hub_reads_an_add_ons_last_lines(
    engine: DockerEngine, fake_docker: FakeDocker, tmp_path: Path
) -> None:
    """Issue #1210: the hub's client asks for what an add-on printed last, to
    quote it when the add-on stopped right after starting."""
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")
    supervisor = AddonSupervisor(engine, hub_container=None)
    await supervisor.start()
    app = build_supervisor_app(supervisor, token=TOKEN)
    client = SupervisorClient(tmp_path, transport=httpx.ASGITransport(app=app))
    await client.apply("browser", AddonSpec(image=IMAGE, port=8931))
    assert await client.logs("browser", tail=3) == "hello\n"
    with pytest.raises(SupervisorRequestError):
        await client.logs("not-installed", tail=3)


async def test_the_hub_can_tell_a_failed_download_from_other_refusals(
    engine: DockerEngine, fake_docker: FakeDocker, tmp_path: Path
) -> None:
    """#1293: that one it explains in the owner's language."""
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")
    app = build_supervisor_app(AddonSupervisor(engine, hub_container=None), token=TOKEN)
    client = SupervisorClient(tmp_path, transport=httpx.ASGITransport(app=app))
    with pytest.raises(SupervisorRequestError) as refused:
        await client.start("browser")
    assert refused.value.code is None
    fake_docker.pull_error = "no route to host"
    with pytest.raises(SupervisorRequestError, match="no route to host") as failed:
        await client.apply("browser", AddonSpec(image=IMAGE, port=8931))
    assert failed.value.code == IMAGE_PULL_FAILED


async def test_the_hub_names_the_volume_and_tolerates_an_older_supervisor(
    engine: DockerEngine, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The id and the owner of a data volume go over the control API (final
    rc24 review 6); a supervisor from before them is still understood."""
    spec = AddonSpec(image=IMAGE, port=8931)
    client = SupervisorClient(Path("/unused"))
    async with await _client(engine) as http:
        answers: dict[str, httpx.Response] = {}

        async def call(method: str, path: str, **options: object) -> httpx.Response:
            if path in answers:
                return answers[path]
            response = await http.request(
                method,
                path,
                json=options.get("body"),
                params=options.get("params"),  # type: ignore[arg-type]
                headers={"Authorization": f"Bearer {TOKEN}"},
            )
            if response.status_code >= 400:
                raise SupervisorRequestError(response.text, status=response.status_code)
            return response

        monkeypatch.setattr(client, "_call", call)
        await client.apply("browser", spec, volume="ab12", owner="palaia.browser")
        assert await client.volume("browser") == DataVolume(
            exists=True, id="ab12", owner="palaia.browser"
        )
        with pytest.raises(SupervisorRequestError, match="not the data of this add-on"):
            await client.apply("browser", spec, volume="cd34", owner="palaia.browser")
        with pytest.raises(SupervisorRequestError, match="not the data of this add-on"):
            await client.remove("browser", volume="cd34")
        assert "palaia-addon-browser-data" in fake_docker.volumes
        answers["/v1/addons/browser/volume"] = httpx.Response(200, json={"exists": True})
        assert await client.volume("browser") == DataVolume(exists=True, id=None)
        del answers["/v1/addons/browser/volume"]
        await client.remove("browser", volume="ab12")
        assert "palaia-addon-browser-data" not in fake_docker.volumes


@pytest.mark.parametrize(
    ("error", "busy"), [(httpx.ReadTimeout, True), (httpx.ConnectError, False)]
)
async def test_the_hub_tells_a_busy_supervisor_from_one_that_is_not_there(
    tmp_path: Path, error: type[httpx.TransportError], busy: bool
) -> None:
    """During a long download it does not answer about that add-on in time."""
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")

    def fail(_request: httpx.Request) -> httpx.Response:
        raise error("no answer")

    client = SupervisorClient(tmp_path, transport=httpx.MockTransport(fail))
    with pytest.raises(SupervisorUnavailable) as raised:
        await client.status("browser")
    assert isinstance(raised.value, SupervisorBusy) is busy


async def test_the_hub_reads_what_the_add_ons_use_of_their_memory(
    engine: DockerEngine, fake_docker: FakeDocker, tmp_path: Path
) -> None:
    """Issue #1350: running add-ons only, the file cache left out, shared
    memory counted, and each kill for lack of memory once."""
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")
    supervisor = AddonSupervisor(engine, hub_container=None)
    await supervisor.start()
    app = build_supervisor_app(supervisor, token=TOKEN)
    client = SupervisorClient(tmp_path, transport=httpx.ASGITransport(app=app))
    for key in ("browser", "phone", "x"):
        await client.apply(key, AddonSpec(image=IMAGE, port=8931))
    await client.stop("x")
    limit = 1024**3
    fake_docker.stats["palaia-addon-browser"] = {
        "memory_stats": {
            "usage": 700,
            "limit": limit,
            "stats": {"file": 300, "shmem": 50, "anon": 400},
        }
    }
    fake_docker.stats["palaia-addon-phone"] = {
        "memory_stats": {
            "usage": 500,
            "limit": limit,
            "stats": {"total_cache": 100, "total_shmem": 0},
        }
    }
    first = await client.memory()
    assert first is not None
    assert [(a.key, a.used, a.limit) for a in first.addons] == [
        ("browser", 450, limit),
        ("phone", 400, limit),
    ]
    assert first.out_of_memory == []

    fake_docker.ooms = [
        (first.at - 100, "palaia-addon-browser"),
        (first.at - 5, "palaia-addon-phone"),
    ]
    later = await client.memory(since=first.at - 10)
    assert later is not None and later.out_of_memory == ["phone"]


async def test_an_older_supervisor_reports_no_memory_and_refuses_a_limit(tmp_path: Path) -> None:
    (tmp_path / "token").write_text(TOKEN, encoding="utf-8")
    bodies: list[dict[str, object]] = []

    def older(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(404, json={"detail": "Not Found"})
        body = json.loads(request.content)
        bodies.append(body)
        if "memory_mb" in body:
            return httpx.Response(422, json={"detail": "extra_forbidden"})
        return httpx.Response(200, json={"key": "browser", "state": "running"})

    client = SupervisorClient(tmp_path, transport=httpx.MockTransport(older))
    assert await client.memory() is None
    await client.apply("browser", AddonSpec(image=IMAGE, port=8931))
    assert "memory_mb" not in bodies[0]
    with pytest.raises(SupervisorRequestError, match="Update palaia") as refused:
        await client.apply("phone", AddonSpec(image=IMAGE, port=8000, memory_mb=2048))
    # #1354: inside the install's sentence, both in the reader's language.
    text = install_texts.later("could_not_start", name="phone", reason=_reason(refused.value))
    said = text.render("fr")
    assert "n'a pas pu être démarré" in said and "trop ancien" in said
