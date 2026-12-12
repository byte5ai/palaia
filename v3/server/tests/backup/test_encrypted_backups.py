"""SPEC-705 backup encryption, end to end, in one process.

fresh home -> set the backup password -> put a known fake secret into the
secret store -> write an archive through every path (dashboard download,
a backup target's scheduled pass, ``palaia backup``, the MCP tool
``palaia_backup_run``) -> each archive is encrypted and holds no readable
secret-store file -> ``palaia restore`` onto a new home with the password
brings the secret back -> the wrong password restores nothing.

Plus the standard ``age`` command: it decrypts an archive with the password
alone (``age -d -i key.age``). In CI the binary is installed by the workflow
and its absence fails the test; on a developer machine without it the test
is skipped with the reason.
"""

from __future__ import annotations

import io
import logging
import os
import pty
import shutil
import tarfile
import time
import zipfile
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
from fastmcp.server.auth import AccessToken
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

from palaia_hub import backup_crypto, cli
from palaia_hub.admin_session import CSRF_HEADER
from palaia_hub.backup_api import BACKUP_PATH
from palaia_hub.backup_schedule import BackupScheduler
from palaia_hub.config import (
    BackupSettings,
    DashboardSettings,
    LocalDirectoryBackupTarget,
    OAuthSettings,
    load_config,
)
from palaia_hub.oauth import AuthorizationServer, set_owner_password
from palaia_hub.oauth.login import CSRF_COOKIE, SESSION_COOKIE
from palaia_hub.restore import restore_archive
from palaia_hub.serve import ProductionApp, build_production_app
from palaia_hub.upstream.secrets import SecretStore

pytestmark = pytest.mark.anyio

BACKUP_PASSWORD = "correct horse battery staple"  # noqa: S105 - test fixture
WRONG_PASSWORD = "not the backup password"  # noqa: S105 - test fixture
OWNER = "owner"
OWNER_PASSWORD = "a-long-enough-passphrase"  # noqa: S105 - test fixture
SECRET_NAME = "spec705-fake-api"
SECRET_VALUE = "canary-6b1f0d9e-not-a-real-key"  # noqa: S105 - test fixture
NOTE = "The restored note, word for word."
NOW = 1_800_000_000


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@dataclass
class Hub:
    home: Path
    destination: Path
    built: ProductionApp
    server: AuthorizationServer


@pytest.fixture
async def hub(tmp_path: Path) -> AsyncIterator[Hub]:
    home = tmp_path / "home"
    destination = tmp_path / "nas"
    # A note on disk is all the archive needs to carry (a registered vault
    # would add the curator's sign-in profile, which this hub does not need).
    (home / "vaults" / "work").mkdir(parents=True)
    (home / "vaults" / "work" / "restored.md").write_text(f"# Restored\n\n{NOTE}\n")
    config = load_config(home=home).model_copy(
        update={
            "oauth": OAuthSettings(enabled=True, issuer="https://hub.example.test"),
            "dashboard": DashboardSettings(require_sign_in=True),
            "backup": BackupSettings(
                targets=[
                    LocalDirectoryBackupTarget(name="nas", path=str(destination), keep_last=None)
                ]
            ),
        }
    )
    server = AuthorizationServer.build(config, {"default": ["vault:work:read"]}, home=home)
    set_owner_password(server.store, OWNER, OWNER_PASSWORD, now=NOW)
    built = await build_production_app(config, home=home, oauth_server=server)
    try:
        async with built.app.router.lifespan_context(built.app):
            yield Hub(home=home, destination=destination, built=built, server=server)
    finally:
        auth_context_var.set(None)
        await built.dynamic_gateway.aclose()
        if built.stash_store is not None:
            built.stash_store.close()
        server.store.close()


def _signed_in(hub: Hub) -> httpx.AsyncClient:
    session, _expires = hub.server.store.create_login_session(
        OWNER, now=time.time(), ttl=hub.server.settings.session_ttl
    )
    client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=hub.built.app),
        base_url="http://testserver",
        headers={CSRF_HEADER: "csrf-value"},
    )
    client.cookies.set(SESSION_COOKIE, session)
    client.cookies.set(CSRF_COOKIE, "csrf-value")
    return client


def _put_secret(home: Path) -> None:
    store = SecretStore(home)
    try:
        store.put(SECRET_NAME, SECRET_VALUE)
    finally:
        store.close()


def _assert_sealed_and_unreadable(archive: Path) -> None:
    """Encrypted, and nothing of the secret store readable in it."""
    data = archive.read_bytes()
    assert archive.name.endswith(".zip"), archive.name
    with zipfile.ZipFile(archive) as opened:
        assert sorted(opened.namelist()) == ["README.txt", "backup.tar.gz.age", "key.age"]
        assert opened.read("key.age").startswith(b"age-encryption.org/v1\n-> scrypt ")
        assert opened.read("backup.tar.gz.age").startswith(b"age-encryption.org/v1\n-> X25519 ")
    assert SECRET_VALUE.encode() not in data
    assert b"SQLite format 3" not in data
    assert b"secrets.sqlite3" not in data
    assert b"secrets.key" not in data
    # Not even gzip-readable: the tar.gz is inside the encryption.
    with pytest.raises(tarfile.TarError):
        tarfile.open(fileobj=io.BytesIO(data), mode="r:*")


def _restore_and_read_secret(archive: Path, into: Path) -> str | None:
    report = restore_archive(archive, into, password=lambda: BACKUP_PASSWORD)
    assert report.encrypted
    assert (into / "vaults" / "work" / "restored.md").read_text().endswith(f"{NOTE}\n")
    store = SecretStore(into)
    try:
        return store.get(SECRET_NAME)
    finally:
        store.close()


async def _every_path(hub: Hub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    archives: dict[str, Path] = {}

    # 1. The dashboard download.
    async with _signed_in(hub) as client:
        response = await client.get(BACKUP_PATH)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    disposition = response.headers["content-disposition"]
    assert disposition.endswith('.zip"'), disposition
    download = tmp_path / "download.zip"
    download.write_bytes(response.content)
    archives["download"] = download

    # 2. A backup target's scheduled pass (the timer's own code path).
    scheduler = BackupScheduler(hub.built.app.state.backup_ledger, interval_seconds=3600)
    assert await scheduler.run_pass() == {"nas": True}
    (scheduled,) = sorted(hub.destination.glob("palaia-backup-*"))
    archives["schedule"] = scheduled

    # 3. `palaia backup` on the host.
    monkeypatch.setenv("PALAIA_HOME", str(hub.home))
    cli_out = tmp_path / "cli"
    cli_out.mkdir()
    cli.main(["backup", "--out", str(cli_out)])
    (written,) = sorted(cli_out.iterdir())
    archives["cli"] = written

    # 4. The MCP admin tool palaia_backup_run.
    toolkit = hub.built.admin_toolkit
    assert toolkit is not None
    created = hub.built.token_store.create("ops", "default", ["vault:work:read", "hub:admin"])
    token = AccessToken(
        token=created.token, client_id=created.info.id, scopes=list(created.info.scopes)
    )
    auth_context_var.set(AuthenticatedUser(token))
    before = set(hub.destination.iterdir())
    time.sleep(1.1)  # archive names are stamped to the second
    result = await toolkit.run_tool(toolkit.specs["palaia_backup_run"], {"name": "nas"})
    assert not getattr(result, "is_error", False), result.content
    (mcp_written,) = set(hub.destination.iterdir()) - before
    archives["mcp"] = mcp_written
    return archives


async def test_every_backup_path_writes_an_encrypted_archive_that_restores_the_secret(
    hub: Hub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    async with _signed_in(hub) as client:
        assert (await client.get("/api/backup/password")).json() == {"set": False, "set_at": None}
        response = await client.put("/api/backup/password", json={"password": BACKUP_PASSWORD})
        assert response.status_code == 200, response.text
        assert response.json()["set"] is True
        assert BACKUP_PASSWORD not in response.text
    assert backup_crypto.password_is_set(hub.home)
    _put_secret(hub.home)

    archives = await _every_path(hub, tmp_path, monkeypatch)
    assert set(archives) == {"download", "schedule", "cli", "mcp"}

    for way, archive in archives.items():
        _assert_sealed_and_unreadable(archive)
        restored = tmp_path / f"restored-{way}"
        assert _restore_and_read_secret(archive, restored) == SECRET_VALUE, way

    # The wrong password restores nothing: the folder is never created.
    nothing = tmp_path / "wrong"
    with pytest.raises(backup_crypto.WrongBackupPasswordError):
        restore_archive(archives["download"], nothing, password=lambda: WRONG_PASSWORD)
    assert not nothing.exists()

    # Canary: neither the password nor the secret value in any log line.
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert BACKUP_PASSWORD not in logged
    assert SECRET_VALUE not in logged


async def test_the_cli_restore_command_takes_the_password_and_refuses_a_wrong_one(
    hub: Hub,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    backup_crypto.set_password(hub.home, BACKUP_PASSWORD)
    _put_secret(hub.home)
    monkeypatch.setenv("PALAIA_HOME", str(hub.home))
    out = tmp_path / "b"
    out.mkdir()
    cli.main(["backup", "--out", str(out)])
    (archive,) = out.iterdir()

    wrong = tmp_path / "wrong"
    monkeypatch.setattr("sys.stdin", io.StringIO(WRONG_PASSWORD + "\n"))
    with pytest.raises(SystemExit):
        cli.main(["restore", str(archive), "--into", str(wrong), "--password-stdin"])
    assert not wrong.exists()
    assert "not the backup password" in capsys.readouterr().err

    right = tmp_path / "right"
    monkeypatch.setattr("sys.stdin", io.StringIO(BACKUP_PASSWORD + "\n"))
    cli.main(["restore", str(archive), "--into", str(right), "--password-stdin"])
    store = SecretStore(right)
    try:
        assert store.get(SECRET_NAME) == SECRET_VALUE
    finally:
        store.close()
    printed = capsys.readouterr()
    assert BACKUP_PASSWORD not in printed.out + printed.err


# ------------------------------------------------------------ the age binary


def _age_binary() -> str:
    found = os.environ.get("PALAIA_TEST_AGE") or shutil.which("age")
    if found:
        return found
    if os.environ.get("CI"):
        pytest.fail("the `age` command is not installed; the CI workflow must install it")
    pytest.skip("the `age` command is not installed on this machine")


def _age_decrypt(age: str, workdir: Path, password: str) -> int:
    """``age -d -i key.age -o backup.tar.gz backup.tar.gz.age`` in
    ``workdir``, typing ``password`` at age's prompt (age reads it from the
    terminal, so it runs on a pseudo-terminal)."""
    pid, fd = pty.fork()
    if pid == 0:  # pragma: no cover - the child
        os.chdir(workdir)
        os.execv(age, [age, "-d", "-i", "key.age", "-o", "backup.tar.gz", "backup.tar.gz.age"])
    seen = b""
    sent = False
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            chunk = os.read(fd, 1024)
        except OSError:
            break
        if not chunk:
            break
        seen += chunk
        if not sent and b"passphrase" in seen.lower():
            os.write(fd, password.encode() + b"\r")
            sent = True
    _, status = os.waitpid(pid, 0)
    os.close(fd)
    assert sent, seen
    return os.waitstatus_to_exitcode(status)


async def test_the_standard_age_command_decrypts_an_archive_with_the_password(
    hub: Hub, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    age = _age_binary()
    backup_crypto.set_password(hub.home, BACKUP_PASSWORD)
    _put_secret(hub.home)
    monkeypatch.setenv("PALAIA_HOME", str(hub.home))
    out = tmp_path / "b"
    out.mkdir()
    cli.main(["backup", "--out", str(out)])
    (archive,) = out.iterdir()

    unpacked = tmp_path / "unzipped"
    with zipfile.ZipFile(archive) as opened:
        opened.extractall(unpacked)

    assert _age_decrypt(age, unpacked, WRONG_PASSWORD) != 0
    assert (
        not (unpacked / "backup.tar.gz").exists() or not (unpacked / "backup.tar.gz").stat().st_size
    )

    assert _age_decrypt(age, unpacked, BACKUP_PASSWORD) == 0
    restored = tmp_path / "restored"
    restored.mkdir()
    with tarfile.open(unpacked / "backup.tar.gz", mode="r:gz") as tar:
        tar.extractall(restored, filter="data")
    store = SecretStore(restored)
    try:
        assert store.get(SECRET_NAME) == SECRET_VALUE
    finally:
        store.close()


# ------------------------------------------------------------------- MCP


async def test_mcp_reports_only_whether_a_password_is_set_and_never_takes_one(
    hub: Hub,
) -> None:
    toolkit = hub.built.admin_toolkit
    assert toolkit is not None
    # No admin tool stands for a password route: MCP can neither set,
    # change, replace nor read a backup password.
    for spec in toolkit.specs.values():
        for ref in spec.routes:
            assert not ref.path.startswith("/api/backup/password"), spec.name

    created = hub.built.token_store.create("ops", "default", ["vault:work:read", "hub:admin"])
    token = AccessToken(
        token=created.token, client_id=created.info.id, scopes=list(created.info.scopes)
    )
    auth_context_var.set(AuthenticatedUser(token))

    async def reported() -> object:
        result = await toolkit.run_tool(toolkit.specs["palaia_status"], {})
        assert result.structured_content is not None
        return result.structured_content["result"]["backup_password_set"]

    assert await reported() is False
    backup_crypto.set_password(hub.home, BACKUP_PASSWORD)
    assert await reported() is True
    listed = await toolkit.run_tool(toolkit.specs["palaia_backup_list"], {})
    assert BACKUP_PASSWORD not in str(listed.content)
    assert "age1" not in str(listed.content)
