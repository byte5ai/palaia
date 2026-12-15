"""Issue #1048: a profile change never overwrites another section saved meanwhile.

A profile change stages its ``gateway:`` section, then starts the new
profile before it commits. Another writer of ``config.yaml`` (the Telegram
settings, the model choice, a mode change) may save its own section while
that start runs. The commit applies the ``gateway:`` section to the file as
it is at the commit, under the lock every writer of ``config.yaml`` holds,
so the other section's saved change stays.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest
import yaml

from palaia_hub.config import GatewayProfileSettings, GatewaySettings
from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.gateway.settings_bridge import stage_gateway_settings
from palaia_hub.modes.patch import config_lock, patch_config_values, replace_config_section
from palaia_hub.state import Transaction

pytestmark = pytest.mark.anyio

WORK = VaultMountConfig(key="work", name="work", purpose="Work.")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _config(home: Path) -> Path:
    path = home / "config.yaml"
    path.write_text(
        "# hand-written comment\n"
        "mode: locked\n"
        "telegram:\n"
        "  enabled: false\n"
        "gateway:\n"
        "  profiles:\n"
        "  - path: default\n"
        "    vaults:\n"
        "    - work\n",
        encoding="utf-8",
    )
    return path


def _stage(path: Path) -> Any:
    def stage(tx: Transaction, config: GatewayConfig) -> None:
        settings = GatewaySettings(
            profiles=[
                GatewayProfileSettings(path=p.path, vaults=list(p.vaults)) for p in config.profiles
            ]
        )
        stage_gateway_settings(tx, path, settings)

    return stage


async def test_a_telegram_save_during_a_profile_start_is_kept(tmp_path: Path) -> None:
    path = _config(tmp_path)
    gateway = DynamicGateway(
        GatewayConfig(vaults=[WORK], profiles=[ProfileConfig(path="default", vaults=["work"])]),
        {"work": FakeVaultService()},
        state_root=tmp_path,
    )
    await gateway.start()
    real_prepare = gateway._prepare_all

    async def prepare_while_telegram_saves(*args: Any, **kwargs: Any) -> Any:
        # The Telegram screen saves while the new profile starts.
        replace_config_section(path, "telegram", "  enabled: true\n")
        return await real_prepare(*args, **kwargs)

    gateway._prepare_all = prepare_while_telegram_saves  # type: ignore[method-assign]
    try:
        await gateway.upsert_profile("team", ["work"], persist=_stage(path))
    finally:
        await gateway.aclose()

    text = path.read_text(encoding="utf-8")
    saved = yaml.safe_load(text)
    assert saved["telegram"] == {"enabled": True}
    assert [p["path"] for p in saved["gateway"]["profiles"]] == ["default", "team"]
    assert text.startswith("# hand-written comment\nmode: locked\n")


def test_the_commit_reads_the_file_as_it_is_then(tmp_path: Path) -> None:
    path = _config(tmp_path)
    with Transaction(tmp_path, "save the profiles") as tx:
        stage_gateway_settings(tx, path, GatewaySettings(profiles=[]))
        patch_config_values(path, {"mode": "cloud"})

    saved = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert saved["mode"] == "cloud"
    assert saved["gateway"]["profiles"] == []
    assert saved["telegram"] == {"enabled": False}


@pytest.mark.parametrize(
    "write",
    [
        lambda path: replace_config_section(path, "telegram", "  enabled: true\n"),
        lambda path: patch_config_values(path, {"mode": "cloud"}),
    ],
    ids=["section", "values"],
)
def test_every_writer_waits_for_the_config_lock(tmp_path: Path, write: Any) -> None:
    """A writer that read while a commit holds the lock would decide from the
    old file and publish over the commit."""
    path = _config(tmp_path)
    before = path.read_bytes()
    lock = config_lock(path)
    lock.acquire()
    writer = threading.Thread(target=write, args=(path,))
    try:
        writer.start()
        time.sleep(0.2)
        assert path.read_bytes() == before
        assert writer.is_alive()
    finally:
        lock.release()
    writer.join(timeout=5)
    assert not writer.is_alive()
    assert path.read_bytes() != before


def test_the_lock_is_the_same_for_every_spelling_of_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert config_lock(Path("config.yaml")) is config_lock(tmp_path / "config.yaml")
