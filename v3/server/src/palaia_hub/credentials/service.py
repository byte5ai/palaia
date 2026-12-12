"""Credentials as the rest of the hub uses them (SPEC-705).

:class:`CredentialService` puts the store, the gateway engine, the device
registry and the backup-password check together, for the dashboard's REST
surface (:mod:`palaia_hub.credentials.api`), the devices' gateway endpoints
(:mod:`palaia_hub.credentials.http`) and the MCP tools
(:mod:`palaia_hub.credentials.tools`).

**The first credential needs a backup password.** A backup archive holds the
secret store and its key (SPEC-604), so once credentials exist every archive
is encrypted with the owner's backup password; until one is set, no
credential can be created and no value saved. The refusal carries the link to
the backup-password screen.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path
from typing import Any

from ..upstream.secrets import SecretStore
from .devices import DeviceDirectory, DeviceRef
from .engine import Caller, GatewayEngine, Publish, TestSeam
from .models import DEFAULT_SIZE_LIMIT_MB, Credential, EnvVar, Grant, Rule
from .presets import PRESETS, preset_binding, preset_env, single_placeholder
from .store import CredentialError, CredentialStore

logger = logging.getLogger("palaia_hub.credentials")

#: The dashboard screen a backup password is set on (W1, SPEC-705).
BACKUP_PASSWORD_PATH = "/settings/backups"
#: The dashboard screen credentials are managed on.
CREDENTIALS_PATH = "/settings/credentials"

#: Called with the profile paths whose credential tools may have changed.
ProfilesChanged = Callable[[set[str]], Awaitable[None]]


def _hub_password_is_set(home: Path) -> Callable[[], bool]:
    def check() -> bool:
        backup_crypto = importlib.import_module("palaia_hub.backup_crypto")
        return bool(backup_crypto.password_is_set(home))

    return check


class CredentialService:
    """Create, change, grant and use credentials."""

    def __init__(
        self,
        home: Path,
        secrets: SecretStore,
        *,
        devices: DeviceDirectory,
        publish: Publish | None = None,
        dashboard_base: str | None = None,
        password_is_set: Callable[[], bool] | None = None,
        test_seam: TestSeam | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.home = Path(home)
        self.store = CredentialStore(self.home, secrets)
        self.devices = devices
        self._base = (dashboard_base or "").rstrip("/")
        self._password_is_set = password_is_set or _hub_password_is_set(self.home)
        self.engine = GatewayEngine(
            self.store,
            publish=publish,
            dashboard_link=self.dashboard_link,
            test_seam=test_seam,
            clock=clock,
        )
        #: Set by the app once the MCP gateway exists (profile tools).
        self.on_profiles_changed: ProfilesChanged | None = None

    # -------------------------------------------------------------- links

    def link(self, path: str) -> str:
        return f"{self._base}{path}"

    def dashboard_link(self, name: str) -> str:
        suffix = f"?credential={name}" if name else ""
        return self.link(f"{CREDENTIALS_PATH}{suffix}")

    def backup_password_link(self) -> str:
        return self.link(BACKUP_PASSWORD_PATH)

    def backup_password_ready(self) -> bool:
        """Whether a backup password is set (no credential can be saved before)."""
        try:
            self._require_backup_password()
        except CredentialError:
            return False
        return True

    def _require_backup_password(self) -> None:
        try:
            ready = self._password_is_set()
        except Exception:  # noqa: BLE001 - an unreadable state is "not set"
            logger.warning("could not read whether a backup password is set", exc_info=True)
            ready = False
        if not ready:
            raise CredentialError(
                "backup_password_missing",
                "Set a backup password first: once credentials exist, palaia encrypts every "
                "backup with it, so a copied backup cannot give them away. Open the dashboard: "
                f"Settings › Backups ({self.backup_password_link()}).",
            )

    # -------------------------------------------------------------- shapes

    def create(
        self,
        *,
        name: str,
        preset: str,
        purpose: str = "",
        hosts: list[str] | None = None,
        path_prefixes: list[str] | None = None,
        header_name: str | None = None,
        env: list[str] | None = None,
        rules: list[Rule] | None = None,
        size_limit_mb: int | None = None,
    ) -> Credential:
        """Create a credential's shape — never its value, and granted to nobody."""
        self._require_backup_password()
        chosen = PRESETS.get(preset)
        if chosen is None:
            raise CredentialError(
                "invalid", f"There is no preset {preset!r}. Use one of: {', '.join(PRESETS)}."
            )
        try:
            credential = Credential(
                name=name,
                purpose=purpose,
                preset=chosen.id,
                fields=list(chosen.fields),
                binding=preset_binding(
                    chosen, hosts=hosts, path_prefixes=path_prefixes, header_name=header_name
                ),
                env=preset_env(chosen, name, env),
                rules=_numbered(rules or []),
                grants=[],
                size_limit_mb=size_limit_mb or DEFAULT_SIZE_LIMIT_MB,
            )
        except ValueError as exc:
            raise CredentialError("invalid", plain_error(exc)) from None
        return self.store.create(credential)

    def update(
        self,
        name: str,
        *,
        purpose: str | None = None,
        hosts: list[str] | None = None,
        path_prefixes: list[str] | None = None,
        header_name: str | None = None,
        env: list[str] | None = None,
        size_limit_mb: int | None = None,
    ) -> Credential:
        current = self.store.require(name)
        data = current.model_dump()
        preset = PRESETS.get(current.preset)
        if purpose is not None:
            data["purpose"] = purpose
        if hosts is not None:
            data["binding"]["hosts"] = hosts
        if path_prefixes is not None:
            data["binding"]["path_prefixes"] = path_prefixes
        if header_name and preset is not None and preset.editable_header:
            data["binding"]["headers"][0]["name"] = header_name
        if env is not None and (preset is None or preset.editable_env):
            data["env"] = [
                EnvVar(name=e, placeholder=single_placeholder(name)).model_dump() for e in env
            ]
        if size_limit_mb is not None:
            data["size_limit_mb"] = size_limit_mb
        try:
            updated = Credential.model_validate(data)
        except ValueError as exc:
            raise CredentialError("invalid", plain_error(exc)) from None
        return self.store.save(updated)

    def set_values(self, name: str, values: dict[str, str]) -> Credential:
        self._require_backup_password()
        return self.store.set_values(name, values)

    async def set_grants(self, name: str, grants: Iterable[Grant]) -> Credential:
        current = self.store.require(name)
        unique: list[Grant] = []
        for grant in grants:
            if grant not in unique:
                unique.append(grant)
        known = (
            {d.id for d in self.devices.list_devices()}
            if any(g.kind == "device" for g in unique)
            else set()
        )
        unknown = [g.id for g in unique if g.kind == "device" and g.id not in known]
        if unknown:
            raise CredentialError(
                "invalid", f"There is no signed-in device {', '.join(map(repr, unknown))}."
            )
        before = {g.id for g in current.grants if g.kind == "profile"}
        updated = self.store.save(current.model_copy(update={"grants": unique}))
        after = {g.id for g in unique if g.kind == "profile"}
        await self._profiles_changed(before ^ after)
        return updated

    def set_rules(self, name: str, rules: list[Rule]) -> Credential:
        current = self.store.require(name)
        try:
            updated = Credential.model_validate(
                {**current.model_dump(), "rules": [r.model_dump() for r in _numbered(rules)]}
            )
        except ValueError as exc:
            raise CredentialError("invalid", plain_error(exc)) from None
        return self.store.save(updated)

    def set_paused(self, name: str, paused: bool) -> Credential:
        current = self.store.require(name)
        return self.store.save(current.model_copy(update={"paused": paused}))

    async def delete(self, name: str) -> bool:
        current = self.store.get(name)
        if current is None:
            return False
        self.store.delete(name)
        await self._profiles_changed({g.id for g in current.grants if g.kind == "profile"})
        return True

    async def _profiles_changed(self, paths: set[str]) -> None:
        if paths and self.on_profiles_changed is not None:
            await self.on_profiles_changed(paths)

    # -------------------------------------------------------------- reading

    def profiles_with_grants(self) -> set[str]:
        return {g.id for c in self.store.all() for g in c.grants if g.kind == "profile"}

    def describe(self, credential: Credential) -> dict[str, Any]:
        """What a listing may show about a credential: never its value."""
        return {
            "name": credential.name,
            "purpose": credential.purpose,
            "hosts": list(credential.binding.hosts),
            "path_prefixes": list(credential.binding.path_prefixes),
            "env": [e.name for e in credential.env],
            "paused": credential.paused,
        }

    def device_config(self, device: DeviceRef) -> dict[str, Any]:
        """``GET /gateway/v1/config`` for one device (docs/credential-gateway.md)."""
        caller = Caller(kind="device", id=device.id, name=device.name, via="device")
        granted = self.engine.granted(caller)
        credentials = [
            {
                "name": c.name,
                "purpose": c.purpose,
                "hosts": list(c.binding.hosts),
                "env": {e.name: e.placeholder for e in c.env},
            }
            for c in granted
            if not c.paused
        ]
        hosts = sorted({h for c in granted if not c.paused for h in c.binding.hosts})
        version = _config_version(credentials)
        return {
            "device": {"id": device.id, "name": device.name},
            "credentials": credentials,
            "intercept_hosts": hosts,
            "version": version,
        }

    async def aclose(self) -> None:
        await self.engine.aclose()
        self.store.close()


def _numbered(rules: list[Rule]) -> list[Rule]:
    """Give every rule an id that is unique within its credential."""
    used: set[str] = set()
    out: list[Rule] = []
    counter = 1
    for rule in rules:
        rule_id = rule.id
        if rule_id in used:
            while f"r{counter}" in used:
                counter += 1
            rule_id = f"r{counter}"
        used.add(rule_id)
        out.append(rule.model_copy(update={"id": rule_id}))
    return out


def _config_version(credentials: list[dict[str, Any]]) -> str:
    digest = hashlib.sha256(json.dumps(credentials, sort_keys=True).encode()).hexdigest()
    return digest[:16]


def plain_error(exc: ValueError) -> str:
    """A validation error as one plain sentence (pydantic's own text is noisy)."""
    errors = getattr(exc, "errors", None)
    if callable(errors):
        try:
            messages = [str(e.get("msg", "")).removeprefix("Value error, ") for e in errors()]
            return " ".join(m.rstrip(".") + "." for m in messages if m)
        except Exception:  # noqa: BLE001 - fall back to the plain text
            pass
    return str(exc)


__all__ = [
    "BACKUP_PASSWORD_PATH",
    "CREDENTIALS_PATH",
    "CredentialService",
    "ProfilesChanged",
]
