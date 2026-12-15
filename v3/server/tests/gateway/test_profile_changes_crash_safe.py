"""SPEC-707: a profile change is all or nothing at every disk step (#991, #992,
#1002, #1004).

Every operation that changes the gateway's profiles — create, edit, delete,
and a memory added under several profiles — writes the generation record and
``config.yaml`` as one change, prepares the new mounts while the old ones
serve, and switches the mounts and the sign-in rights only after the commit.
The harness fails each disk step as an error, a process end and a power cut,
restarts, and requires the state before or after: the profiles
``config.yaml`` names are exactly those with a current generation, with the
same generation ids as before for the ones the change did not create.
"""

from __future__ import annotations

import asyncio
import itertools
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from palaia_hub import profile_generations
from palaia_hub.gateway.config import GatewayConfig, ProfileConfig, VaultMountConfig
from palaia_hub.gateway.dynamic import DynamicGateway
from palaia_hub.gateway.fake_vault import FakeVaultService
from palaia_hub.gateway.generations import FILE_NAME, ProfileGenerations
from palaia_hub.state import Transaction
from palaia_hub.state.harness import Scenario, run_matrix

WORK = VaultMountConfig(key="work", name="work", purpose="Work.")
MORE = VaultMountConfig(key="more", name="more", purpose="More.")


@pytest.fixture(autouse=True)
def _fixed_ids(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], None]]:
    """Generation ids from a counter, reset for every fresh home, so the
    state of separate runs compares equal."""
    counter = itertools.count()

    def token_hex(_n: int = 8) -> str:
        return f"g{next(counter):015d}"

    monkeypatch.setattr(profile_generations.secrets, "token_hex", token_hex)

    def reset() -> None:
        nonlocal counter
        counter = itertools.count()

    yield reset


@pytest.fixture(autouse=True)
def _built_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Build each memory's tool server once for the whole matrix: hundreds
    of restarts would otherwise spend minutes rebuilding the same tools.
    What is tested — which builds serve when — is unchanged."""
    from palaia_hub.gateway import dynamic

    real = dynamic._build_vault_servers
    built: dict[str, Any] = {}

    def cached(config: GatewayConfig, services: Any) -> dict[str, Any]:
        missing = [v for v in config.vaults if v.key not in built]
        if missing:
            built.update(real(GatewayConfig(vaults=missing), services))
        return {v.key: built[v.key] for v in config.vaults}

    monkeypatch.setattr(dynamic, "_build_vault_servers", cached)


def _config_file(home: Path) -> Path:
    return home / "config.yaml"


def _persist(home: Path) -> Callable[[Transaction, GatewayConfig], None]:
    def stage(tx: Transaction, config: GatewayConfig) -> None:
        body = {
            "profiles": [
                {"path": p.path, "vaults": list(p.vaults), "stash": p.stash}
                for p in config.profiles
            ],
            "vaults": [v.key for v in config.vaults],
        }
        tx.write(
            _config_file(home),
            yaml.safe_dump(body, sort_keys=True).encode("utf-8"),
            what="config.yaml",
            check=yaml.safe_load,
        )

    return stage


def _gateway(home: Path, vaults: list[VaultMountConfig] | None = None) -> DynamicGateway:
    """The gateway a start builds from ``config.yaml`` in ``home``."""
    raw = yaml.safe_load(_config_file(home).read_text(encoding="utf-8"))
    keys = raw["vaults"]
    mounted = [v for v in (vaults or [WORK, MORE]) if v.key in keys]
    config = GatewayConfig(
        vaults=mounted,
        profiles=[
            ProfileConfig(path=p["path"], vaults=p["vaults"], stash=p["stash"])
            for p in raw["profiles"]
        ],
    )
    return DynamicGateway(
        config,
        {v.key: FakeVaultService() for v in mounted},
        profile_generations=ProfileGenerations(home, clock=lambda: 1000.0),
        state_root=home,
    )


def _setup(reset: Callable[[], None]) -> Callable[[Path], None]:
    def setup(home: Path) -> None:
        reset()
        body = {
            "profiles": [
                {"path": "default", "vaults": ["work"], "stash": True},
                {"path": "other", "vaults": ["work"], "stash": False},
            ],
            "vaults": ["work"],
        }
        _config_file(home).write_text(yaml.safe_dump(body), encoding="utf-8")

        async def first_start() -> None:
            gateway = _gateway(home)
            await gateway.start()
            await gateway.aclose()

        asyncio.run(first_start())

    return setup


def _observe(home: Path) -> tuple[Any, ...]:
    """What a restart finds, checked for consistency between the two files."""
    raw = yaml.safe_load(_config_file(home).read_text(encoding="utf-8"))
    record = json.loads((home / FILE_NAME).read_text(encoding="utf-8"))
    in_config = sorted(p["path"] for p in raw["profiles"])
    current = record["profiles"]
    assert sorted(current) == in_config, f"config.yaml {in_config} vs record {sorted(current)}"
    return (
        tuple(sorted((p["path"], tuple(p["vaults"]), p["stash"]) for p in raw["profiles"])),
        tuple(sorted((path, entry["id"]) for path, entry in current.items())),
        tuple(sorted(record["ended"])),
        tuple(raw["vaults"]),
    )


def _run(home: Path, change: Callable[[DynamicGateway], Any]) -> None:
    """Run one change on a started gateway; whatever it raises, the live
    gateway must match what is on disk (memory never ahead of disk)."""

    async def main() -> None:
        gateway = _gateway(home)
        await gateway.start()
        try:
            await change(gateway)
        except Exception:
            # A failure the process lives through (a modelled process end is
            # a BaseException: its memory is gone anyway).
            on_disk = yaml.safe_load(_config_file(home).read_text(encoding="utf-8"))
            live = sorted(p.path for p in gateway.config.profiles)
            assert live == sorted(p["path"] for p in on_disk["profiles"])
            assert sorted(gateway.profile_servers) == live
            raise
        finally:
            await gateway.aclose()

    asyncio.run(main())


@pytest.mark.parametrize(
    "operation",
    ["create", "edit", "delete", "add-memory"],
)
def test_every_step_of_a_profile_change_leaves_before_or_after(
    tmp_path: Path, _fixed_ids: Callable[[], None], operation: str
) -> None:
    def change(home: Path) -> None:
        persist = _persist(home)

        async def act(gateway: DynamicGateway) -> None:
            if operation == "create":
                await gateway.upsert_profile("spare", ["work"], persist=persist, create=True)
            elif operation == "edit":
                await gateway.upsert_profile("default", ["work"], stash=False, persist=persist)
            elif operation == "delete":
                await gateway.remove_profile("other", persist=persist)
            else:
                await gateway.add_vault(
                    MORE, FakeVaultService(), profile_paths=["default", "third"], persist=persist
                )

        _run(home, act)

    matrix = run_matrix(
        tmp_path, Scenario(setup=_setup(_fixed_ids), operation=change, observe=_observe)
    )
    assert matrix.before != matrix.after


def test_a_second_mount_that_fails_leaves_the_first_endpoint_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _fixed_ids: Callable[[], None]
) -> None:
    """#1004: the first profile's new build never served the refused memory."""
    _setup(_fixed_ids)(tmp_path)
    real = DynamicGateway._prepare_mount
    calls: list[str] = []

    async def second_fails(self: DynamicGateway, profile: Any, plan: Any = None) -> Any:
        calls.append(profile.path)
        if len(calls) == 2:
            raise RuntimeError("no mount")
        return await real(self, profile, plan)

    async def main() -> None:
        gateway = _gateway(tmp_path)
        await gateway.start()
        try:
            before = await gateway.profile_servers["default"].list_tools()
            monkeypatch.setattr(DynamicGateway, "_prepare_mount", second_fails)
            with pytest.raises(RuntimeError, match="no mount"):
                await gateway.add_vault(
                    MORE, FakeVaultService(), profile_paths=["default", "other"]
                )
            monkeypatch.setattr(DynamicGateway, "_prepare_mount", real)
            after = await gateway.profile_servers["default"].list_tools()
            assert sorted(t.name for t in after) == sorted(t.name for t in before)
            assert not any(t.name.startswith("more") for t in after)
            assert [v.key for v in gateway.config.vaults] == ["work"]
            await gateway.add_vault(MORE, FakeVaultService(), profile_paths=["default", "other"])
            names = [t.name for t in await gateway.profile_servers["other"].list_tools()]
            assert any(name.startswith("more") for name in names)
        finally:
            await gateway.aclose()

    asyncio.run(main())
