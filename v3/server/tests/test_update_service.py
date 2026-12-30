"""SPEC-501 amendment 2026-12-09: :class:`palaia_hub.update_service.UpdateService`
— the user's update channel (default ``stable``, switched without a
restart), the refusals of the update button, the request file in exactly the
shape the host updater accepts, and reading the updater's status."""

from __future__ import annotations

import json
import os
import stat
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

import palaia_hub.vault.atomic as atomic_module
from palaia_hub.config import DEFAULT_CONFIG_TEMPLATE, HubConfig, load_config
from palaia_hub.update_service import (
    REQUEST_FILE,
    STATUS_FILE,
    TAKEN_FILE,
    UPDATER_FILE,
    NoUpdaterError,
    UpdateAlreadyRunningError,
    UpdateService,
    VersionNotAvailableError,
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _registry(tags: dict[str, str | None]) -> tuple[httpx.AsyncClient, list[str]]:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(200, json={"token": "t"})
        tag = request.url.path.rsplit("/", 1)[-1]
        requested.append(tag)
        version = tags.get(tag)
        if version is None:
            return httpx.Response(404)
        return httpx.Response(
            200,
            json={"schemaVersion": 2, "annotations": {"org.opencontainers.image.version": version}},
        )

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), requested


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for key in ("PALAIA_CHANNEL", "PALAIA_DEPLOYMENT", "PALAIA_MODE"):
        monkeypatch.delenv(key, raising=False)
    hub_home = tmp_path / "data"
    hub_home.mkdir()
    (hub_home / "config.yaml").write_text(DEFAULT_CONFIG_TEMPLATE, encoding="utf-8")
    return hub_home


def _service(
    home: Path,
    client: httpx.AsyncClient,
    *,
    current: str = "3.0.0",
    image_channel: str = "stable",
) -> UpdateService:
    config = load_config(home).model_copy(update={"channel": image_channel})
    return UpdateService(config, home=home, current_version=current, client=client)


def _install_updater(home: Path, kind: str = "installer") -> None:
    host = home / "host"
    host.mkdir(exist_ok=True)
    (host / UPDATER_FILE).write_text(
        json.dumps({"kind": kind, "updater_version": 1}), encoding="utf-8"
    )


# -- channel ---------------------------------------------------------------


def test_the_default_update_channel_is_stable(home: Path) -> None:
    assert HubConfig().update_channel == "stable"
    assert load_config(home).update_channel == "stable"
    client, _ = _registry({})
    assert _service(home, client).get_channel() == "stable"


@pytest.mark.anyio
async def test_a_channel_switch_changes_the_next_check_without_a_restart(home: Path) -> None:
    client, requested = _registry({"stable": "3.0.0", "beta": "3.1.0-rc1"})
    async with client:
        service = _service(home, client)
        first = await service.check()
        assert first.state == "up_to_date"
        assert requested == ["stable"]

        service.set_channel("beta")
        second = await service.check()

    assert second.state == "update_available"
    assert second.latest_version == "3.1.0-rc1"
    assert second.channel == "beta"
    # Persisted for the next start, and only that line changed.
    text = (home / "config.yaml").read_text(encoding="utf-8")
    assert "\nupdate_channel: beta\n" in text
    assert load_config(home).update_channel == "beta"
    assert text.replace("update_channel: beta\n", "") == DEFAULT_CONFIG_TEMPLATE


def test_an_unknown_channel_is_refused_and_nothing_is_written(home: Path) -> None:
    client, _ = _registry({})
    service = _service(home, client)
    with pytest.raises(ValueError):
        service.set_channel("edge")  # type: ignore[arg-type]
    assert service.get_channel() == "stable"
    assert (home / "config.yaml").read_text(encoding="utf-8") == DEFAULT_CONFIG_TEMPLATE


@pytest.mark.anyio
async def test_an_edge_image_is_not_version_checked_whatever_its_channel(home: Path) -> None:
    client, requested = _registry({"stable": "9.0.0", "beta": "9.1.0-rc1"})
    async with client:
        service = _service(home, client, image_channel="edge")
        service.set_channel("beta")
        result = await service.check()
    assert result.state == "cannot_check"
    assert result.channel == "edge"
    assert requested == []


# -- host folder -----------------------------------------------------------


def test_ensure_host_dir_creates_it_readable_for_the_updater(home: Path) -> None:
    client, _ = _registry({})
    old_umask = os.umask(0o077)
    try:
        path = _service(home, client).ensure_host_dir()
    finally:
        os.umask(old_umask)
    assert path == home / "host"
    assert stat.S_IMODE(path.stat().st_mode) == 0o755


def test_constructing_the_service_creates_nothing(home: Path) -> None:
    client, _ = _registry({})
    _service(home, client)
    assert not (home / "host").exists()


# -- updater presence --------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "present"),
    [
        (None, False),
        ('{"kind": "installer", "updater_version": 1}', True),
        ('{"kind": "pi", "updater_version": 1}', True),
        ('{"kind": "something-else", "updater_version": 1}', False),
        ("not json", False),
        ("[]", False),
    ],
)
def test_updater_presence_follows_updater_json(
    home: Path, content: str | None, present: bool
) -> None:
    client, _ = _registry({})
    service = _service(home, client)
    if content is not None:
        (home / "host").mkdir()
        (home / "host" / UPDATER_FILE).write_text(content, encoding="utf-8")
    assert service.updater_present() is present


# -- request_install ---------------------------------------------------------


async def _service_offering(home: Path, version: str = "3.1.0") -> UpdateService:
    client, _ = _registry({"stable": version})
    async with client:
        service = _service(home, client)
        result = await service.check()
    assert result.state == "update_available"
    return service


@pytest.mark.anyio
async def test_install_is_refused_without_an_updater(home: Path) -> None:
    service = await _service_offering(home)
    with pytest.raises(NoUpdaterError):
        service.request_install("3.1.0")
    assert not (home / "host" / REQUEST_FILE).exists()


@pytest.mark.anyio
@pytest.mark.parametrize("version", ["3.2.0", "3.0.0", "3.1.0; rm -rf /", "v3.1.0", "3.1.0+build"])
async def test_install_is_refused_for_anything_but_the_offered_version(
    home: Path, version: str
) -> None:
    _install_updater(home)
    service = await _service_offering(home)
    with pytest.raises(VersionNotAvailableError):
        service.request_install(version)
    assert not (home / "host" / REQUEST_FILE).exists()


def test_install_is_refused_before_any_check(home: Path) -> None:
    _install_updater(home)
    client, _ = _registry({})
    with pytest.raises(VersionNotAvailableError):
        _service(home, client).request_install("3.1.0")


@pytest.mark.anyio
async def test_install_is_refused_when_the_hub_is_up_to_date(home: Path) -> None:
    _install_updater(home)
    client, _ = _registry({"stable": "3.0.0"})
    async with client:
        service = _service(home, client)
        await service.check()
    with pytest.raises(VersionNotAvailableError):
        service.request_install("3.0.0")


@pytest.mark.anyio
async def test_a_channel_switch_withdraws_the_offer_of_the_old_channel(home: Path) -> None:
    _install_updater(home)
    client, _ = _registry({"stable": "3.0.0", "beta": "3.1.0-rc1"})
    async with client:
        service = _service(home, client)
        service.set_channel("beta")
        await service.check()
        service.set_channel("stable")
    with pytest.raises(VersionNotAvailableError):
        service.request_install("3.1.0-rc1")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("name", "content"),
    [
        (REQUEST_FILE, '{"action": "update", "version": "3.1.0"}'),
        (TAKEN_FILE, '{"action": "update", "version": "3.1.0"}'),
        (STATUS_FILE, '{"state": "running", "version": "3.1.0"}'),
    ],
)
async def test_install_is_refused_while_a_request_waits_or_runs(
    home: Path, name: str, content: str
) -> None:
    _install_updater(home)
    service = await _service_offering(home)
    (home / "host" / name).write_text(content, encoding="utf-8")
    with pytest.raises(UpdateAlreadyRunningError):
        service.request_install("3.1.0")


@pytest.mark.anyio
@pytest.mark.parametrize("finished", ["done", "failed", "rejected"])
async def test_a_finished_run_does_not_block_the_next_request(home: Path, finished: str) -> None:
    _install_updater(home)
    service = await _service_offering(home)
    (home / "host" / STATUS_FILE).write_text(
        json.dumps({"state": finished, "version": "3.0.5"}), encoding="utf-8"
    )
    service.request_install("3.1.0")
    assert (home / "host" / REQUEST_FILE).exists()


@pytest.mark.anyio
async def test_the_request_is_written_atomically_in_the_contract_shape(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _install_updater(home, kind="pi")
    # On the beta channel only — a stable hub never offers an rc.
    client, _ = _registry({"stable": "3.0.0", "beta": "3.1.0-rc2"})
    async with client:
        service = _service(home, client)
        service.set_channel("beta")
        await service.check()

    replaced: list[tuple[Path, Path]] = []
    real_replace = os.replace

    def recording_replace(src: str | Path, dst: str | Path) -> None:
        replaced.append((Path(src), Path(dst)))
        real_replace(src, dst)

    monkeypatch.setattr(atomic_module.os, "replace", recording_replace)
    before = datetime.now(UTC).replace(microsecond=0)
    request_id = service.request_install("3.1.0-rc2")

    target = home / "host" / REQUEST_FILE
    # Written next to the target under another name, then renamed into place:
    # the updater never sees a half-written request.
    assert len(replaced) == 1
    src, dst = replaced[0]
    assert dst == target
    assert src.parent == target.parent and src.name != target.name
    assert not src.exists()

    document = json.loads(target.read_text(encoding="utf-8"))
    assert list(document) == ["action", "version", "request_id", "requested_at"]
    assert document["action"] == "update"
    assert document["version"] == "3.1.0-rc2"
    assert document["request_id"] == request_id
    assert uuid.UUID(request_id).version == 4
    assert document["requested_at"].endswith("Z")
    requested_at = datetime.strptime(document["requested_at"], "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=UTC
    )
    assert before <= requested_at <= datetime.now(UTC)
    # A second click while that one waits is refused.
    with pytest.raises(UpdateAlreadyRunningError):
        service.request_install("3.1.0-rc2")
    assert service.pending_request() == {
        "request_id": request_id,
        "version": "3.1.0-rc2",
        "requested_at": document["requested_at"],
        "taken": False,
    }


# -- status ------------------------------------------------------------------


def _write_status(home: Path, content: str) -> UpdateService:
    (home / "host").mkdir(exist_ok=True)
    (home / "host" / STATUS_FILE).write_text(content, encoding="utf-8")
    client, _ = _registry({})
    return _service(home, client)


def test_no_status_file_is_none(home: Path) -> None:
    client, _ = _registry({})
    assert _service(home, client).status() is None


def test_a_complete_status_is_read_field_by_field(home: Path) -> None:
    status = {
        "request_id": "0b5c8a3e-3a51-4a39-9d1a-5c4f8a1b2c3d",
        "state": "failed",
        "version": "3.1.0",
        "from_version": "3.0.0",
        "message": "The new version did not start; 3.0.0 is still running.",
        "log_tail": ["pulling", "starting", "health check failed"],
        "started_at": "2026-12-09T10:00:00Z",
        "finished_at": "2026-12-09T10:02:00Z",
    }
    assert _write_status(home, json.dumps(status)).status() == status


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        '["running"]',
        '{"state": "exploded"}',
        '{"version": "3.1.0"}',
        "\xff\xfe",
    ],
)
def test_a_malformed_status_is_none_not_an_error(home: Path, content: str) -> None:
    assert _write_status(home, content).status() is None


def test_an_oversized_status_is_ignored(home: Path) -> None:
    content = json.dumps({"state": "done", "log_tail": ["x" * 1024] * 400})
    assert _write_status(home, content).status() is None


def test_fields_of_the_wrong_type_are_dropped_not_trusted(home: Path) -> None:
    content = json.dumps(
        {
            "request_id": None,
            "state": "running",
            "version": 310,
            "message": ["not", "a", "sentence"],
            "log_tail": ["ok", 7, None, "last"],
            "finished_at": None,
        }
    )
    status = _write_status(home, content).status()
    assert status == {
        "request_id": None,
        "state": "running",
        "version": None,
        "from_version": None,
        "message": None,
        "log_tail": ["ok", "last"],
        "started_at": None,
        "finished_at": None,
    }


# -- what a user without the update button is told (#822) --------------------


@pytest.mark.anyio
async def test_the_check_tells_an_installer_install_its_own_line(home: Path) -> None:
    client, _ = _registry({"stable": "3.0.0", "beta": "3.1.0-rc1"})
    config = load_config(home).model_copy(
        update={"channel": "stable", "deployment": "installer", "update_channel": "beta"}
    )
    service = UpdateService(
        config,
        home=home,
        current_version="3.0.0",
        client=client,
        environ={"PALAIA_INSTALL_OPTIONS": "PALAIA_CONTAINER_NAME=palaia PALAIA_NO_TAILSCALE=1 "},
    )

    result = await service.check()

    assert result.state == "update_available"
    assert result.guidance.commands == (
        "curl -fsSL https://get.palaia.ai | PALAIA_NO_TAILSCALE=1 PALAIA_CHANNEL=beta sh",
    )
    assert "3.1.0-rc1" in result.guidance.message


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("environ", "steps"),
    [
        ({"PALAIA_CLOUD_BIND": "127.0.0.1"}, 1),
        ({"PALAIA_CLOUD_HOST_PORT": "8422"}, 2),
        ({}, 3),
    ],
)
async def test_the_check_tells_a_docker_install_the_commands_it_was_started_with(
    home: Path, environ: dict[str, str], steps: int
) -> None:
    """The Linux commands run on the host network with the cloud entry on
    loopback (PALAIA_CLOUD_BIND); the Docker Desktop ones publish the port."""
    from palaia_hub.update import docker_run_commands

    client, _ = _registry({"stable": "3.0.1"})
    config = load_config(home).model_copy(update={"channel": "stable", "deployment": "docker"})
    service = UpdateService(
        config, home=home, current_version="3.0.0", client=client, environ=environ
    )

    result = await service.check()

    # Linux: one chained command; Docker Desktop: the download, then the rest
    # (issue #881), and between them the check of a port this palaia does not
    # hold yet (issue #1431).
    assert len(result.guidance.commands) == steps
    shown = "\n".join(result.guidance.commands)
    for command in docker_run_commands(tag="stable", desktop=steps > 1):
        assert command in shown
