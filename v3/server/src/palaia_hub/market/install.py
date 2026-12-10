"""Install flows for marketplace entries (SPEC-304 deliverables #1/#3/#4).

Every install lands in *existing* machinery rather than reinventing it: a
successful plan is exactly one :class:`~palaia_hub.upstream.models.
UpstreamConfig`, handed to the same
:meth:`~palaia_hub.gateway.dynamic.DynamicGateway.register_upstream` /
:meth:`~palaia_hub.upstream.service.UpstreamService.register` /
``config.yaml`` write-back sequence SPEC-302's own
``POST /api/gateway/upstreams`` uses (see
:mod:`palaia_hub.gateway.settings_bridge`'s ``snapshot_gateway_settings``,
shared by both). This module's only real job is *resolving* that config
from a marketplace entry's ``kind``/``source``/``config_schema`` — plus the
consent gate deliverable #3 requires, and the small amount of bookkeeping
(:mod:`palaia_hub.market.installed_store`) the update surface needs.

**The four install shapes** (deliverable #1):

- ``remote`` with ``source.type == "url"`` — a straight ``http`` upstream.
- ``remote`` with ``source.type == "registry_ref"`` — the official
  registry's ``server.json`` for that id is fetched (never cached from the
  merged entry, which never carries ``remotes``/``packages`` — see
  :mod:`palaia_hub.market.service`); a ``remotes[]`` entry there resolves to
  ``http`` the same as above, otherwise its first ``packages[]`` entry (an
  npm/pypi/nuget package — the "stdio command entries" the SPEC names) is
  resolved to a ``stdio`` upstream running ``npx``/``uvx``/``dnx``. Any
  other package kind is refused with a plain-language reason rather than a
  guess.
- ``container`` — the add-on supervisor (ADR-008, :mod:`palaia_hub.supervisor`)
  pins the declared image to its registry digest, which the consent screen
  shows, then runs it as a long-running MCP server under its fixed rules;
  the hub connects to it as an ``http`` upstream. The hub itself never
  touches Docker (:mod:`palaia_hub.market.supervisor_client`).
- ``skill`` / ``mcpb`` / ``plugin`` — refused here, by design: "the
  marketplace lists them, it does not reinvent their delivery" (the SPEC's
  own words). The dashboard hides the install button for these kinds and
  offers the connect page instead.

**Config fields → env / mounts / secrets.** A ``config_schema`` property is
one of three things, from its own JSON Schema keywords (deliverable #2's
fixed subset): ``"type": "secret"`` writes the submitted value into the
secret store, named ``market.<entry id>.<field>``, and is never handed
back — decrypted only at connect/spawn time, exactly like every other
upstream secret (:mod:`palaia_hub.upstream.secrets`'s never-return-values
rule, unchanged, reused). A string property with ``"format": "path"`` asks
for a folder on the server, which ADR-008 rules out: a container add-on
gets only its own named volume at ``/data``, so such an entry is refused.
Everything else becomes a plain environment variable / header, named by
the field's own key, upper-cased; a container add-on also receives its
secrets as environment variables, handed to the supervisor at start.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import secrets as secrets_module
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, WebSocket
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..config import HubConfig, config_file_path
from ..events import EventBus
from ..events.schema import Envelope
from ..gateway.build import GatewayConfigError
from ..gateway.config import CURATOR_PROFILE_PATH
from ..gateway.dynamic import DynamicGateway
from ..gateway.settings_bridge import persist_gateway_settings, snapshot_gateway_settings
from ..registry.client import RegistryOfflineError
from ..supervisor.policy import AddonSpec
from ..supervisor.service import AddonStatus
from ..upstream.models import UpstreamAuthConfig, UpstreamConfig, UpstreamConflictError
from ..upstream.secrets import SecretStore, SecretStoreError
from ..upstream.service import UpstreamNotConfiguredError, UpstreamService
from .curated import CuratedIndexResult
from .installed_store import InstalledAddonRecord, InstalledAddonStore
from .models import ContainerRuntime, EntryKind, MarketEntry
from .registry_compat import (
    RegistryTargetError,
    check_listing,
    choose_remote,
    declared_env,
    server_body,
    stdio_command,
)
from .screen import (
    CLOSE_NO_SCREEN,
    CLOSE_UNREACHABLE,
    ScreenUnavailable,
    relay_screen,
    websockify_url,
)
from .service import MarketService
from .supervisor_client import (
    AddonRuntime,
    SupervisorClient,
    SupervisorRequestError,
    SupervisorUnavailable,
)

logger = logging.getLogger("palaia_hub.market.install")

#: How long a consent token lives before it must be re-issued (deliverable
#: #3): long enough to fill in a config form, short enough that a leaked
#: token (e.g. in a shared screen recording) is not useful for long.
CONSENT_TTL_SECONDS = 600.0

#: How long an installed container add-on may take to become ready.
READY_TIMEOUT_SECONDS = 120.0
READY_POLL_SECONDS = 1.0
#: Retries for reconnecting container add-ons at startup (supervisor not up yet).
RECONCILE_ATTEMPTS = 24
RECONCILE_RETRY_SECONDS = 5.0

_KIND_LABELS: dict[str, str] = {
    "skill": "a skill",
    "mcpb": "a downloadable bundle",
    "plugin": "a plugin",
}


class MarketInstallError(RuntimeError):
    """An install/update/consent request cannot be honored.

    The message is plain language, safe to return to the dashboard
    verbatim — it never interpolates a secret value (every place a secret
    could appear instead names the secret by field/name only, the same
    rule :mod:`palaia_hub.upstream.secrets` already holds to).
    """


# --------------------------------------------------------------- consent


@dataclass
class _ConsentEntry:
    entry_id: str
    expires_at: float
    #: Issue #349: the hash of what the owner was shown — command, address
    #: or image. The install re-derives it and refuses a mismatch.
    plan_hash: str = ""
    used: bool = False


def _problems(exc: Exception) -> str:
    """An error's text for the owner, without the values that were checked.

    Pydantic's own text repeats the input, and an add-on's input carries
    its secret settings (#807). Each problem keeps where it is and what is
    wrong; the validators name fields, never their values.
    """
    if not isinstance(exc, ValidationError):
        return str(exc)
    parts = []
    for error in exc.errors(include_url=False, include_input=False, include_context=False):
        where = ".".join(str(part) for part in error["loc"])
        parts.append(f"{where}: {error['msg']}" if where else error["msg"])
    return "; ".join(parts) or "the settings are not valid"


def _upstream_config(**fields: Any) -> UpstreamConfig:
    """Build the upstream config, turning a schema refusal into the install
    error the caller already maps to a 400 (issue #397): a config field
    named `api-key` becomes an env var `API-KEY`, which the upstream
    schema rejects — that used to surface as a 500 after the secret was
    already stored."""
    try:
        return UpstreamConfig(**fields)
    except ValidationError as exc:
        raise MarketInstallError(
            "this add-on's settings cannot be turned into a server configuration: "
            f"{_problems(exc)}. "
            "Fix: the entry's config_schema field names must be usable as environment "
            "variable names (letters, digits, underscores)."
        ) from exc


def _reads_the_internet(entry: MarketEntry) -> bool:
    """An add-on with the ``network`` permission hands the AI what it read
    on the internet, so palaia marks its tool results as untrusted content
    (:mod:`palaia_hub.upstream.untrusted`, #493)."""
    return "network" in entry.permissions


class ConsentStore:
    """Short-lived, single-use consent tokens (deliverable #3).

    The dashboard's consent screen itself is just ``GET
    /api/market/entry/{id}`` (already carries kind/source/verified/
    permissions) rendered with a confirm button; this store is what makes
    skipping that screen structurally impossible rather than a UI
    convention — ``install`` refuses without a token this store issued
    for the *same* entry, unused, unexpired.
    """

    def __init__(self, *, ttl_seconds: float = CONSENT_TTL_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._tokens: dict[str, _ConsentEntry] = {}

    def issue(self, entry_id: str, *, plan_hash: str = "") -> tuple[str, float]:
        self._prune()
        token = secrets_module.token_urlsafe(24)
        expires_at = time.time() + self._ttl
        self._tokens[token] = _ConsentEntry(
            entry_id=entry_id, expires_at=expires_at, plan_hash=plan_hash
        )
        return token, expires_at

    def _prune(self) -> None:
        """Drop expired and used tokens (issue #397: nothing pruned them, so
        every consent screen ever opened stayed in memory)."""
        now = time.time()
        for key in [k for k, entry in self._tokens.items() if entry.used or entry.expires_at < now]:
            del self._tokens[key]

    def consume(self, token: str, entry_id: str) -> str:
        """Raise :class:`MarketInstallError` unless ``token`` was issued for
        ``entry_id``, is unused and unexpired — then mark it used and return
        the plan hash it was bound to (issue #349)."""
        entry = self._tokens.pop(token, None)
        if (
            entry is None
            or entry.used
            or entry.expires_at < time.time()
            or entry.entry_id != entry_id
        ):
            raise MarketInstallError(
                "This install link is missing, already used, expired, or was "
                "issued for a different entry. Fix: open the entry again and "
                "confirm the consent screen before installing."
            )
        return entry.plan_hash


# ----------------------------------------------------------- config split


def _secret_name(entry_id: str, field_name: str) -> str:
    slug = entry_id.replace(".", "_").replace("/", "_")
    return f"market.{slug}.{field_name}"


def _split_config(
    config_schema: dict[str, Any] | None, config: dict[str, Any]
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Split submitted ``config`` values into ``(plain, secret, mounts)`` —
    each ``{field name: string value}`` — per the module docstring's
    "config fields → env / mounts / secrets" rule. A field absent from
    ``config_schema`` (or with no schema at all) is treated as plain."""
    properties = (config_schema or {}).get("properties", {})
    if not isinstance(properties, dict):
        properties = {}
    plain: dict[str, str] = {}
    secret: dict[str, str] = {}
    mounts: dict[str, str] = {}
    for key, value in config.items():
        prop = properties.get(key, {})
        raw = "" if value is None else str(value)
        if isinstance(prop, dict) and prop.get("type") == "secret":
            secret[key] = raw
        elif isinstance(prop, dict) and prop.get("format") == "path":
            mounts[key] = raw
        else:
            plain[key] = raw
    return plain, secret, mounts


# -------------------------------------------------------------- planning


@dataclass(frozen=True, slots=True)
class InstallPlan:
    """What :func:`_build_plan` resolved: the upstream to connect, plus the
    bookkeeping :class:`~palaia_hub.market.installed_store.
    InstalledAddonRecord` needs that an :class:`UpstreamConfig` alone
    cannot carry."""

    upstream: UpstreamConfig
    #: For a container: the digest-pinned image it runs.
    image: str | None = None
    #: For a container: the key the supervisor knows it by.
    addon_key: str | None = None
    #: For a container: its plain settings and ``{ENV NAME: secret name}``,
    #: persisted so an update starts the new image with the same settings.
    plain_env: dict[str, str] = field(default_factory=dict)
    secret_env: dict[str, str] = field(default_factory=dict)
    #: For a registry package: the environment its listing sets, part of
    #: what the owner consented to (rc16 review). What the owner types is
    #: not part of it; it is theirs and wins over the listing's value.
    declared_env: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _RegistryTarget:
    """What a ``registry_ref`` resolves to: a remote address, or a command."""

    url: str | None = None
    command: str | None = None
    args: tuple[str, ...] = ()
    #: Variables the listing declares with a value or default.
    env: tuple[tuple[str, str], ...] = ()


async def _resolve_registry_target(
    entry: MarketEntry, *, market_service: MarketService
) -> _RegistryTarget:
    """Fetch the registry's ``server.json`` and derive what would run.

    Shared by the consent preview and the install itself (issue #349), so
    what the owner is shown is derived by the very code that installs it.
    """
    registry_id = entry.source.value
    try:
        server = await market_service.registry_client.detail(registry_id)
    except RegistryOfflineError as exc:
        raise MarketInstallError(
            f"could not reach the registry to resolve {registry_id!r}: {exc}"
        ) from exc
    if server is None:
        raise MarketInstallError(f"the registry no longer lists {registry_id!r}.")
    # Issue #735: the same check that decides whether the marketplace lists
    # this entry decides whether it installs, and picks the same target.
    verdict = check_listing(server.raw, have_runner=market_service.have_runner)
    if verdict.blocker:
        raise MarketInstallError(f"{entry.name!r} cannot be installed: {verdict.blocker}")
    body = server_body(server.raw)
    remote = choose_remote(body)
    if remote is not None:
        return _RegistryTarget(url=str(remote["url"]))
    package = (body.get("packages") or [])[0]
    try:
        command, args = stdio_command(package)
        env = declared_env(package)
    except RegistryTargetError as exc:
        raise MarketInstallError(str(exc)) from exc
    return _RegistryTarget(command=command, args=tuple(args), env=tuple(env.items()))


async def _resolve_registry_ref_plan(
    entry: MarketEntry,
    config: dict[str, Any],
    *,
    key: str,
    display_name: str,
    market_service: MarketService,
    secret_store: SecretStore,
) -> InstallPlan:
    target = await _resolve_registry_target(entry, market_service=market_service)
    if target.url is not None:
        return _build_http_plan(
            entry,
            config,
            key=key,
            display_name=display_name,
            url=target.url,
            secret_store=secret_store,
        )
    command, args = target.command or "", list(target.args)
    plain, secret_values, _mounts = _split_config(entry.config_schema, config)
    # What the person typed wins over what the listing declares.
    env = {**dict(target.env), **{k.upper(): v for k, v in plain.items()}}
    env_secrets = {
        field_name.upper(): _secret_name(entry.id, field_name) for field_name in secret_values
    }
    upstream = _upstream_config(
        key=key,
        kind="stdio",
        display_name=display_name,
        command=command,
        args=args,
        env=env,
        env_secrets=env_secrets,
        untrusted_content=_reads_the_internet(entry),
    )
    # Only a config that validated stores anything (issue #397).
    for field_name, value in secret_values.items():
        secret_store.put(_secret_name(entry.id, field_name), value)
    return InstallPlan(upstream=upstream, declared_env=dict(target.env))


def _build_http_plan(
    entry: MarketEntry,
    config: dict[str, Any],
    *,
    key: str,
    display_name: str,
    url: str,
    secret_store: SecretStore,
) -> InstallPlan:
    plain, secret_values, _mounts = _split_config(entry.config_schema, config)
    headers = {k.upper(): v for k, v in plain.items()}
    auth: UpstreamAuthConfig | None = None
    if secret_values:
        # The first declared secret field is the bearer/API-key token — the
        # overwhelmingly common case for a `remote` entry's `config_schema`
        # (one credential). Any *additional* secret field still gets stored
        # (never lost), just not wired into `auth` — a `remote` upstream has
        # exactly one auth slot (`UpstreamAuthConfig`); a second credential
        # is a shape this SPEC's fixed config_schema subset does not
        # anticipate, and silently dropping it would be worse than storing
        # it unused.
        first_field = next(iter(secret_values))
        auth = UpstreamAuthConfig(secret_name=_secret_name(entry.id, first_field))
    upstream = _upstream_config(
        key=key,
        kind="http",
        display_name=display_name,
        url=url,
        headers=headers,
        auth=auth,
        untrusted_content=_reads_the_internet(entry),
    )
    # Only a config that validated stores anything (issue #397).
    for field_name, value in secret_values.items():
        secret_store.put(_secret_name(entry.id, field_name), value)
    return InstallPlan(upstream=upstream)


def _container_runtime_of(entry: MarketEntry) -> ContainerRuntime:
    if entry.container is None:
        raise MarketInstallError(
            f"{entry.name!r} does not say which port its MCP server listens on, "
            "so palaia cannot connect to it."
        )
    return entry.container


def _refuse_host_folders(entry: MarketEntry) -> None:
    """ADR-008 rule 3: an add-on gets its own volume, never a server folder."""
    properties = (entry.config_schema or {}).get("properties", {})
    folders = sorted(
        name
        for name, prop in (properties.items() if isinstance(properties, dict) else [])
        if isinstance(prop, dict) and prop.get("format") == "path"
    )
    if folders:
        raise MarketInstallError(
            f"{entry.name!r} asks for a folder on this server ({', '.join(folders)}). "
            "Add-ons get only their own storage; palaia does not share server folders "
            "with them."
        )


def _addon_key(upstream_key: str) -> str:
    """The supervisor's key for an upstream key: lowercase, digits and '-'.

    The supervisor allows fewer characters than an upstream key has, so
    two upstream keys can clean to the same text (``palaia.browser`` and
    ``palaia_browser`` both to ``palaia-browser``). Whenever cleaning
    changed the key, a short hash of the original keeps the result apart
    (#807): the supervisor key names the add-on's container and its
    storage, so a clash would hand one add-on another's data. Installs
    also refuse a key another add-on already uses, which covers a crafted
    key that spells out a hashed one.
    """
    cleaned = "".join(ch if ch.isalnum() or ch == "-" else "-" for ch in upstream_key.lower())
    short = cleaned.strip("-")[:48].strip("-") or "addon"
    if short == upstream_key:
        return short
    digest = hashlib.sha256(upstream_key.encode("utf-8")).hexdigest()[:8]
    return f"{short[:39].rstrip('-')}-{digest}"


async def _pin_image(entry: MarketEntry, runtime: AddonRuntime) -> str:
    image = entry.source.value
    if not image:
        raise MarketInstallError(f"{entry.name!r} has no image declared to install.")
    try:
        return await runtime.resolve(image)
    except (SupervisorUnavailable, SupervisorRequestError) as exc:
        raise MarketInstallError(f"cannot look up {image!r}: {exc}") from exc


def _addon_spec(
    entry: MarketEntry, image: str, env: dict[str, str], secret_values: dict[str, str]
) -> AddonSpec:
    runtime_info = _container_runtime_of(entry)
    try:
        return AddonSpec(
            image=image,
            port=runtime_info.port,
            web_port=runtime_info.web_port,
            env={**env, **secret_values},
            network="network" in entry.permissions,
            writable_root="filesystem" in entry.permissions,
        )
    except ValidationError as exc:
        raise MarketInstallError(f"{entry.name!r} cannot be started: {_problems(exc)}") from exc


async def _start_and_wait(
    runtime: AddonRuntime, addon_key: str, spec: AddonSpec, *, name: str
) -> AddonStatus:
    """Apply ``spec`` and wait until the add-on is running (and healthy, if it checks)."""
    try:
        status = await runtime.apply(addon_key, spec)
    except (SupervisorUnavailable, SupervisorRequestError) as exc:
        raise MarketInstallError(f"{name!r} could not be started: {exc}") from exc
    deadline = time.monotonic() + READY_TIMEOUT_SECONDS
    while True:
        if status.state in {"exited", "dead"}:
            raise MarketInstallError(
                f"{name!r} stopped right after starting (exit code {status.exit_code})."
            )
        ready = (
            status.state == "running"
            and status.address is not None
            and status.health in (None, "healthy")
        )
        if ready:
            return status
        if time.monotonic() >= deadline:
            raise MarketInstallError(
                f"{name!r} did not become ready within {READY_TIMEOUT_SECONDS:.0f} seconds "
                f"(state: {status.state}, health: {status.health or 'none'})."
            )
        await asyncio.sleep(READY_POLL_SECONDS)
        try:
            status = await runtime.status(addon_key)
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            raise MarketInstallError(f"{name!r} could not be started: {exc}") from exc


def _addon_url(status: AddonStatus, runtime_info: ContainerRuntime) -> str:
    return f"http://{status.address}:{runtime_info.port}{runtime_info.path}"


async def _resolve_container_plan(
    entry: MarketEntry,
    config: dict[str, Any],
    *,
    key: str,
    display_name: str,
    secret_store: SecretStore,
    runtime: AddonRuntime,
    pinned_image: str,
) -> InstallPlan:
    _refuse_host_folders(entry)
    plain, secret_values, _folders = _split_config(entry.config_schema, config)
    env = {k.upper(): v for k, v in plain.items()}
    secret_env = {name.upper(): _secret_name(entry.id, name) for name in secret_values}
    spec = _addon_spec(entry, pinned_image, env, {k.upper(): v for k, v in secret_values.items()})
    addon_key = _addon_key(key)
    try:
        status = await _start_and_wait(runtime, addon_key, spec, name=entry.name)
    except MarketInstallError:
        # A fresh install that did not come up leaves nothing behind.
        with contextlib.suppress(Exception):
            await runtime.remove(addon_key)
        raise
    upstream = _upstream_config(
        key=key,
        kind="http",
        display_name=display_name,
        url=_addon_url(status, _container_runtime_of(entry)),
        # A container add-on is a long-running server that may keep state
        # per session (the browser's open page): each client keeps its own
        # session to it (#493).
        stateful=True,
        untrusted_content=_reads_the_internet(entry),
    )
    # Only a config that validated stores anything (issue #397).
    for field_name, value in secret_values.items():
        secret_store.put(_secret_name(entry.id, field_name), value)
    return InstallPlan(
        upstream=upstream,
        image=pinned_image,
        addon_key=addon_key,
        plain_env=env,
        secret_env=secret_env,
    )


async def _build_plan(
    entry: MarketEntry,
    config: dict[str, Any],
    *,
    key: str,
    display_name: str,
    market_service: MarketService,
    secret_store: SecretStore,
    runtime: AddonRuntime,
    pinned_image: str | None = None,
) -> InstallPlan:
    if entry.kind == "remote":
        if entry.source.type == "url":
            return _build_http_plan(
                entry,
                config,
                key=key,
                display_name=display_name,
                url=entry.source.value,
                secret_store=secret_store,
            )
        if entry.source.type == "registry_ref":
            return await _resolve_registry_ref_plan(
                entry,
                config,
                key=key,
                display_name=display_name,
                market_service=market_service,
                secret_store=secret_store,
            )
        raise MarketInstallError(
            f"a 'remote' entry cannot install from a {entry.source.type!r} source."
        )
    if entry.kind == "container":
        return await _resolve_container_plan(
            entry,
            config,
            key=key,
            display_name=display_name,
            secret_store=secret_store,
            runtime=runtime,
            pinned_image=pinned_image or await _pin_image(entry, runtime),
        )
    label = _KIND_LABELS.get(entry.kind, entry.kind)
    raise MarketInstallError(
        f"{entry.name!r} is {label} — install it from the connect page instead; "
        "the marketplace only lists it here."
    )


def _derive_upstream_key(entry_id: str) -> str:
    lowered = entry_id.lower()
    cleaned = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in lowered)
    cleaned = cleaned.strip("-_") or "addon"
    if not (cleaned[0].isalnum()):
        cleaned = f"a{cleaned}"
    return cleaned[:64]


# ------------------------------------------------------------------- REST


class PlanPreview(BaseModel):
    """What installing an entry would actually run or connect to (issue #349).

    ``GET /api/market/entry/{id}/plan`` renders it on the consent screen;
    the consent token is bound to ``plan_hash``, and the install re-derives
    the same hash from the plan it built — a registry listing that changed
    between the two is refused rather than run.
    """

    model_config = ConfigDict(extra="forbid")

    kind: Literal["stdio", "http", "container"]
    #: For ``stdio``: the exact executable and arguments, e.g. ``npx`` and
    #: ``["-y", "@acme/tool@1.2.0"]``.
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    #: For ``stdio``: the environment values the listing sets for the
    #: program (rc16 review). Values the owner types into the add-on's own
    #: form come on top and win; they are the owner's, not the listing's.
    env: dict[str, str] = Field(default_factory=dict)
    #: For ``http``: the address the hub will connect to.
    url: str | None = None
    #: For ``container``: the image that will be pulled and run, pinned
    #: to the digest the registry reports now.
    image: str | None = None
    plan_hash: str


def _plan_hash(
    kind: str,
    *,
    command: str | None,
    args: Sequence[str],
    url: str | None,
    image: str | None,
    env: Mapping[str, str],
) -> str:
    canonical = json.dumps(
        {
            "kind": kind,
            "command": command,
            "args": list(args),
            "url": url,
            "image": image,
            "env": dict(env),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def _preview(kind: str, **fields: Any) -> PlanPreview:
    command = fields.get("command")
    args = list(fields.get("args") or [])
    url = fields.get("url")
    image = fields.get("image")
    env = dict(fields.get("env") or {})
    return PlanPreview(
        kind=kind,  # type: ignore[arg-type]
        command=command,
        args=args,
        env=env,
        url=url,
        image=image,
        plan_hash=_plan_hash(kind, command=command, args=args, url=url, image=image, env=env),
    )


def _container_hash(image: str) -> str:
    return _plan_hash("container", command=None, args=(), url=None, image=image, env={})


def _plan_identity(plan: InstallPlan) -> str:
    """The hash of what ``plan`` runs — the same function the preview used."""
    if plan.image is not None:
        return _container_hash(plan.image)
    upstream = plan.upstream
    if upstream.kind == "stdio":
        return _plan_hash(
            "stdio",
            command=upstream.command,
            args=upstream.args,
            url=None,
            image=None,
            env=plan.declared_env,
        )
    return _plan_hash("http", command=None, args=(), url=upstream.url, image=None, env={})


class ConsentTokenOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str
    expires_at: float
    #: Issue #349: what this token consents to — shown once more to the
    #: owner, and the thing the install must still match.
    preview: PlanPreview


class InstallRequest(BaseModel):
    """``POST /api/market/entry/{id}/install`` — the consent token proves
    the consent screen (deliverable #3) was actually shown; without a valid
    one this endpoint always refuses (see :class:`ConsentStore`)."""

    model_config = ConfigDict(extra="forbid")

    consent_token: str
    config: dict[str, Any] = Field(default_factory=dict)
    profiles: list[str] = Field(default_factory=list)
    display_name: str | None = None


class UpdateRequest(BaseModel):
    """``POST /api/market/installed/{key}/update`` — the consent token for
    the entry's newly pinned image (ADR-008 Decision 7)."""

    model_config = ConfigDict(extra="forbid")

    consent_token: str


class SupervisorStateOut(BaseModel):
    """``GET /api/market/supervisor`` — whether container add-ons can run."""

    model_config = ConfigDict(extra="forbid")

    available: bool
    detail: str
    docker_version: str | None = None
    hub_network: str | None = None


class InstalledAddonOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upstream_key: str
    entry_id: str
    name: str
    kind: EntryKind
    provenance: str
    installed_ref: str
    current_ref: str | None
    update_available: bool
    up: bool
    status: str
    profiles: list[str]
    installed_at: float
    #: Whether the add-on has a screen the dashboard can show (issue #493):
    #: a container add-on whose listing declares ``web_port``.
    screen: bool = False


class InstallService:
    """Ties entry resolution to the existing upstream/gateway machinery.

    Args:
        market_service: where an entry (and, for a ``registry_ref``, the
            official registry's raw ``server.json``) comes from.
        dynamic_gateway: the live gateway an install connects to and a
            profile is mounted on — the exact same instance SPEC-302's
            ``/api/gateway/upstreams`` router uses.
        upstream_service: the registry/health side of the same servers.
        secret_store: where a ``config_schema`` ``secret`` field's value
            goes. ``None`` refuses any entry whose config declares one.
        home: where ``config.yaml`` lives, for the write-back.
        config: the running :class:`~palaia_hub.config.HubConfig` (read
            only, for its ``gateway.vaults`` identity overrides — see
            :func:`~palaia_hub.gateway.settings_bridge.
            snapshot_gateway_settings`).
        installed_store: persisted install records backing the update
            surface and ``GET /api/market/installed``.
        publish: optional ``(event, data)`` sink for ``addon.*`` events.
        addon_runtime: the add-on supervisor client container installs go
            through; defaults to :class:`SupervisorClient` on the shared
            control socket.
    """

    def __init__(
        self,
        *,
        market_service: MarketService,
        dynamic_gateway: DynamicGateway,
        upstream_service: UpstreamService,
        secret_store: SecretStore,
        home: Path,
        config: HubConfig,
        installed_store: InstalledAddonStore | None = None,
        publish: Callable[[str, dict[str, Any]], None] | None = None,
        addon_runtime: AddonRuntime | None = None,
    ) -> None:
        self.market_service = market_service
        self.dynamic_gateway = dynamic_gateway
        self.upstream_service = upstream_service
        self.secret_store = secret_store
        self.config_path = config_file_path(home)
        self.config = config
        self.installed_store = installed_store or InstalledAddonStore(
            home / "market_installed.json"
        )
        self.consent = ConsentStore()
        #: The add-on supervisor (ADR-008); a fake in tests.
        self.runtime: AddonRuntime = addon_runtime or SupervisorClient()
        self._reconcile_task: asyncio.Task[None] | None = None
        self._publish = publish or (lambda event, data: None)
        #: Upstream keys whose `addon.update_available` already fired (#397).
        self._update_announced: set[str] = set()

    # ---------------------------------------------------------- consent

    async def _preview_for(self, entry: MarketEntry) -> PlanPreview:
        """What installing ``entry`` would run — without installing, pulling
        or storing anything (issue #349)."""
        if entry.kind == "remote" and entry.source.type == "url":
            # Issue #735: a public-registry server that wants a sign-in
            # cannot work (no OAuth client for upstreams yet). Checked here,
            # when the owner opens the entry, and so again before consent.
            reach = await self.market_service.check_remote(entry)
            if not reach.usable:
                raise MarketInstallError(f"{entry.name!r} cannot be installed: {reach.reason}")
            return _preview("http", url=entry.source.value)
        if entry.kind == "remote" and entry.source.type == "registry_ref":
            target = await _resolve_registry_target(entry, market_service=self.market_service)
            if target.url is not None:
                return _preview("http", url=target.url)
            return _preview("stdio", command=target.command, args=target.args, env=dict(target.env))
        if entry.kind == "container":
            _container_runtime_of(entry)
            _refuse_host_folders(entry)
            return _preview("container", image=await _pin_image(entry, self.runtime))
        if entry.kind == "remote":
            raise MarketInstallError(
                f"a 'remote' entry cannot install from a {entry.source.type!r} source."
            )
        label = _KIND_LABELS.get(entry.kind, entry.kind)
        raise MarketInstallError(
            f"{entry.name!r} is {label} — install it from the connect page instead; "
            "the marketplace only lists it here."
        )

    async def preview(self, entry_id: str) -> PlanPreview:
        entry = await self.market_service.get_entry(entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"no marketplace entry {entry_id!r}")
        try:
            return await self._preview_for(entry)
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    async def issue_consent(self, entry_id: str) -> ConsentTokenOut:
        preview = await self.preview(entry_id)
        token, expires_at = self.consent.issue(entry_id, plan_hash=preview.plan_hash)
        return ConsentTokenOut(token=token, expires_at=expires_at, preview=preview)

    # ---------------------------------------------------------- install

    async def install(self, entry_id: str, request: InstallRequest) -> InstalledAddonOut:
        entry = await self.market_service.get_entry(entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"no marketplace entry {entry_id!r}")
        try:
            consented_hash = self.consent.consume(request.consent_token, entry_id)
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        key = _derive_upstream_key(entry_id)
        if key in self.upstream_service.configs:
            raise HTTPException(
                status_code=400,
                detail=f"{entry.name!r} is already installed. Uninstall it first, or update it.",
            )
        display_name = request.display_name or entry.name
        # Issue #351: a bad profile path used to surface only after the
        # upstream was registered, leaving an orphan behind. Check first.
        self._check_profiles(request.profiles)
        if entry.kind == "container":
            await self._check_container_identity(key, display_name, entry.name)
        changed = HTTPException(
            status_code=409,
            detail=f"what {entry.name!r} would install changed since you reviewed it. "
            "Fix: open the entry again, read the consent screen, and confirm again.",
        )

        pinned_image: str | None = None
        if entry.kind == "container":
            # ADR-008 Decision 7: the digest the owner consented to is the one
            # that runs. Checked before anything starts.
            try:
                pinned_image = await _pin_image(entry, self.runtime)
            except MarketInstallError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if _container_hash(pinned_image) != consented_hash:
                raise changed

        try:
            plan = await _build_plan(
                entry,
                request.config,
                key=key,
                display_name=display_name,
                market_service=self.market_service,
                secret_store=self.secret_store,
                runtime=self.runtime,
                pinned_image=pinned_image,
            )
        except (MarketInstallError, SecretStoreError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if _plan_identity(plan) != consented_hash:
            # Issue #349: the registry (or the entry) now says something
            # else than what the owner reviewed and consented to.
            await self._remove_addon(plan)
            raise changed

        try:
            await self.dynamic_gateway.register_upstream(plan.upstream)
        except (UpstreamConflictError, ValidationError, ValueError) as exc:
            await self._remove_addon(plan)
            raise HTTPException(status_code=400, detail=_problems(exc)) from exc
        try:
            await self.upstream_service.register(plan.upstream)
            await self._mount_on(key, request.profiles)
            await self.dynamic_gateway.refresh_upstreams([key])
            self._persist()
        except BaseException as exc:
            # Issue #351: nothing about this install has been persisted yet,
            # so nothing about it may stay in memory either — otherwise a
            # retry answers "already installed" for an add-on the installed
            # list does not show.
            await self._forget_registration(key)
            await self._remove_addon(plan)
            if isinstance(exc, GatewayConfigError):
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            raise

        record = InstalledAddonRecord(
            upstream_key=key,
            entry_id=entry_id,
            name=entry.name,
            kind=entry.kind,
            provenance=entry.provenance,
            installed_ref=entry.source.value,
            image=plan.image,
            container_name=None,
            installed_at=time.time(),
            addon_key=plan.addon_key,
            plain_env=plan.plain_env,
            secret_env=plan.secret_env,
        )
        self.installed_store.put(record)
        self._publish(
            "addon.installed",
            {"entry_id": entry_id, "upstream_key": key, "kind": entry.kind, "name": entry.name},
        )
        return await self._out(record)

    async def _check_container_identity(self, key: str, display_name: str, name: str) -> None:
        """Refuse a container install that would clash with what is there,
        before any container is started or replaced (#807)."""
        addon_key = _addon_key(key)
        for other in self.installed_store.list():
            if other.addon_key == addon_key and other.upstream_key != key:
                raise HTTPException(
                    status_code=400,
                    detail=f"{name!r} would run under the same name as the installed add-on "
                    f"{other.name!r}. Uninstall that one first.",
                )
        provisional = UpstreamConfig(
            key=key, kind="http", display_name=display_name, url="http://addon.invalid/mcp"
        )
        try:
            await self.dynamic_gateway.check_upstream(provisional)
        except (UpstreamConflictError, ValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=_problems(exc)) from exc

    def _check_profiles(self, profile_paths: list[str]) -> None:
        """Refuse a profile list :meth:`_mount_on` would refuse — before
        anything has been registered (issue #351)."""
        for path in profile_paths:
            if path == CURATOR_PROFILE_PATH:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "the curator profile never mounts an external server: it "
                        "runs a model over your own notes, and an outside tool in "
                        "that session could exfiltrate them."
                    ),
                )
            if not any(p.path == path for p in self.dynamic_gateway.config.profiles):
                raise HTTPException(status_code=404, detail=f"no profile at path {path!r}")

    async def _remove_addon(self, plan: InstallPlan) -> None:
        """Remove a container add-on whose install did not complete."""
        if plan.addon_key is None:
            return
        try:
            await self.runtime.remove(plan.addon_key)
        except Exception:  # noqa: BLE001 - best effort, the original error is what matters
            logger.exception("could not remove the add-on container %s", plan.addon_key)

    async def _forget_registration(self, key: str) -> None:
        """Undo an in-memory registration whose install did not complete."""
        try:
            await self.dynamic_gateway.remove_upstream(key)
        except KeyError:
            pass
        except Exception:  # noqa: BLE001 - best effort, the original error is what matters
            logger.exception("could not roll back the gateway registration of %s", key)
        try:
            await self.upstream_service.unregister(key)
        except Exception:  # noqa: BLE001 - best effort
            logger.exception("could not roll back the upstream registration of %s", key)

    async def _mount_on(self, key: str, profile_paths: list[str]) -> None:
        self._check_profiles(profile_paths)
        for path in profile_paths:
            current = next(
                (p for p in self.dynamic_gateway.config.profiles if p.path == path), None
            )
            if current is None:  # pragma: no cover - _check_profiles ran first
                raise HTTPException(status_code=404, detail=f"no profile at path {path!r}")
            if key in current.upstreams:
                continue
            # Issue #324: only the upstream list changes; every other profile
            # field (hidden_tools, messenger, semantic_routing, ...) is kept.
            await self.dynamic_gateway.set_profile_upstreams(path, [*current.upstreams, key])

    def _persist(self) -> None:
        persist_gateway_settings(
            self.config_path, snapshot_gateway_settings(self.dynamic_gateway, self.config)
        )

    # -------------------------------------------------------- installed

    async def _out(
        self, record: InstalledAddonRecord, *, curated: CuratedIndexResult | None = None
    ) -> InstalledAddonOut:
        """One record's REST shape. ``curated`` is the index fetched once
        for a whole listing (see :meth:`list_installed`); left ``None`` for
        a single-record answer such as an install's own response."""
        try:
            status = self.upstream_service.status(record.upstream_key)
            up, detail = status.up, status.detail
        except UpstreamNotConfiguredError:
            # The generic `/api/gateway/upstreams` surface can disconnect a
            # server this store still remembers installing (it is a
            # separate write path — see the module docstring). Reported
            # honestly rather than a 500: this entry needs reinstalling or
            # removing from the list, not a crash.
            up, detail = False, "No longer connected — reinstall it, or remove it below."
        current_ref: str | None = None
        entry = await self.market_service.get_entry(record.entry_id, curated=curated)
        if entry is not None:
            current_ref = entry.source.value
        screen = (
            record.addon_key is not None
            and entry is not None
            and entry.container is not None
            and entry.container.web_port is not None
        )
        profiles = sorted(
            p.path
            for p in self.dynamic_gateway.config.profiles
            if record.upstream_key in p.upstreams
        )
        return InstalledAddonOut(
            upstream_key=record.upstream_key,
            entry_id=record.entry_id,
            name=record.name,
            kind=record.kind,  # type: ignore[arg-type]
            provenance=record.provenance,
            installed_ref=record.installed_ref,
            current_ref=current_ref,
            update_available=(
                current_ref is not None
                and current_ref != record.installed_ref
                and record.kind == "container"
            ),
            up=up,
            status=detail,
            profiles=profiles,
            installed_at=record.installed_at,
            screen=screen,
        )

    async def _outs(self) -> list[InstalledAddonOut]:
        """Every installed record's REST shape, resolving all of them
        against **one** curated-index fetch rather than one per record
        (issue #321: ``GET /api/market/installed`` used to pay a full
        index round-trip — up to its 8 s timeout — per installed add-on)."""
        records = self.installed_store.list()
        if not records:
            return []
        curated = await self.market_service.curated_client.fetch()
        return [await self._out(record, curated=curated) for record in records]

    async def list_installed(self) -> list[InstalledAddonOut]:
        return await self._outs()

    async def update(self, upstream_key: str, request: UpdateRequest) -> InstalledAddonOut:
        """Start the image the marketplace lists now, with the same settings.

        ADR-008 Decision 7: the new digest runs only after the owner
        consented to it — the dashboard opens the entry's consent screen
        (``POST /api/market/entry/{id}/consent``), which shows the newly
        pinned image, and passes that token here.
        """
        record = self.installed_store.get(upstream_key)
        if record is None:
            raise HTTPException(
                status_code=404, detail=f"no add-on installed under {upstream_key!r}"
            )
        if record.kind != "container":
            raise HTTPException(
                status_code=400,
                detail="only a container add-on can be updated one-click — reconnect a "
                "remote/stdio server through its own edit form instead.",
            )
        if record.addon_key is None:
            raise HTTPException(
                status_code=400,
                detail=f"{record.name!r} was installed by an older palaia that ran add-ons "
                "differently. Uninstall it and install it again.",
            )
        entry = await self.market_service.get_entry(record.entry_id)
        if entry is None:
            raise HTTPException(
                status_code=404,
                detail=f"the marketplace no longer lists {record.entry_id!r} — cannot update.",
            )
        try:
            consented_hash = self.consent.consume(request.consent_token, record.entry_id)
            pinned_image = await _pin_image(entry, self.runtime)
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if _container_hash(pinned_image) != consented_hash:
            raise HTTPException(
                status_code=409,
                detail=f"what {entry.name!r} would update to changed since you reviewed it. "
                "Fix: review the update again and confirm again.",
            )
        try:
            current = self.upstream_service.config(upstream_key)
        except UpstreamNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        try:
            secret_values: dict[str, str] = {}
            for env_name, secret_name in record.secret_env.items():
                value = self.secret_store.get(secret_name)
                if value is None:
                    raise MarketInstallError(
                        f"the stored setting {env_name} of {record.name!r} is gone; "
                        "uninstall it and install it again."
                    )
                secret_values[env_name] = value
            spec = _addon_spec(entry, pinned_image, record.plain_env, secret_values)
        except (MarketInstallError, SecretStoreError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        try:
            status = await _start_and_wait(self.runtime, record.addon_key, spec, name=entry.name)
        except MarketInstallError as exc:
            # The old container is gone by now (#807): start the version
            # that worked again, so a failed update leaves the add-on as
            # it was rather than broken.
            if await self._restore(record, entry, secret_values, current):
                outcome = "palaia started the previous version again."
            else:
                outcome = (
                    "palaia could not start the previous version again either; "
                    "see the add-on's log."
                )
            raise HTTPException(status_code=400, detail=f"{exc} {outcome}") from exc
        await self._point_upstream_at(current, _addon_url(status, _container_runtime_of(entry)))

        new_record = replace(record, installed_ref=entry.source.value, image=pinned_image)
        self.installed_store.put(new_record)
        self._publish(
            "addon.updated",
            {
                "entry_id": record.entry_id,
                "upstream_key": upstream_key,
                "installed_ref": entry.source.value,
            },
        )
        return await self._out(new_record)

    async def _restore(
        self,
        record: InstalledAddonRecord,
        entry: MarketEntry,
        secret_values: dict[str, str],
        current: UpstreamConfig,
    ) -> bool:
        """Run the version ``record`` names again; True if it came up."""
        if record.image is None or record.addon_key is None:
            return False
        try:
            spec = _addon_spec(entry, record.image, record.plain_env, secret_values)
            status = await _start_and_wait(self.runtime, record.addon_key, spec, name=entry.name)
            await self._point_upstream_at(current, _addon_url(status, _container_runtime_of(entry)))
        except Exception:  # noqa: BLE001 - the failed update is what the owner is told
            logger.exception("could not start the previous version of %s again", record.name)
            return False
        return True

    async def _point_upstream_at(self, current: UpstreamConfig, url: str) -> None:
        """Reconnect an upstream at ``url`` (a container add-on's address changed)."""
        if current.url != url:
            # `model_copy` skips validators (same caveat SPEC-302's own
            # `PATCH /api/gateway/upstreams/{key}` documents) — re-construct.
            updated = UpstreamConfig.model_validate(
                current.model_copy(update={"url": url}).model_dump()
            )
            await self.dynamic_gateway.register_upstream(updated)
            await self.upstream_service.register(updated)
            self._persist()
        await self.dynamic_gateway.refresh_upstreams([current.key])

    async def uninstall(self, upstream_key: str) -> None:
        record = self.installed_store.get(upstream_key)
        if record is None:
            raise HTTPException(
                status_code=404, detail=f"no add-on installed under {upstream_key!r}"
            )
        if record.addon_key is not None:
            # The container goes first: an add-on palaia forgot but that
            # still runs would be invisible to the owner.
            try:
                await self.runtime.remove(record.addon_key)
            except (SupervisorUnavailable, SupervisorRequestError) as exc:
                raise HTTPException(
                    status_code=503, detail=f"cannot remove {record.name!r} now: {exc}"
                ) from exc
        try:
            await self.dynamic_gateway.remove_upstream(upstream_key)
        except KeyError:
            pass
        await self.upstream_service.unregister(upstream_key)
        self._persist()
        self.installed_store.delete(upstream_key)
        self._publish(
            "addon.uninstalled", {"entry_id": record.entry_id, "upstream_key": upstream_key}
        )

    async def screen_url(self, upstream_key: str) -> str:
        """Where the add-on's screen answers, for :func:`relay_screen`.

        The port comes from the running container (the supervisor's label,
        set from the listing the owner consented to), not from today's
        listing.
        """
        record = self.installed_store.get(upstream_key)
        if record is None or record.addon_key is None:
            raise ScreenUnavailable(
                f"No container add-on is installed under {upstream_key!r}.",
                code=CLOSE_NO_SCREEN,
            )
        try:
            status = await self.runtime.status(record.addon_key)
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            raise ScreenUnavailable(
                f"palaia cannot reach its add-on supervisor: {exc}", code=CLOSE_UNREACHABLE
            ) from exc
        if status.web_port is None:
            raise ScreenUnavailable(f"{record.name} has no screen.", code=CLOSE_NO_SCREEN)
        if status.state != "running" or status.address is None:
            raise ScreenUnavailable(
                f"{record.name} is not running (state: {status.state}).",
                code=CLOSE_UNREACHABLE,
            )
        return websockify_url(status.address, status.web_port)

    # ------------------------------------------------------- supervisor

    async def supervisor_state(self) -> SupervisorStateOut:
        try:
            info = await self.runtime.info()
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            return SupervisorStateOut(available=False, detail=str(exc))
        return SupervisorStateOut(
            available=True,
            detail="running",
            docker_version=info.docker_version,
            hub_network=info.hub_network,
        )

    async def reconcile_containers(self) -> int:
        """Reconnect every container add-on where the supervisor says it is now.

        After a hub update the new hub container is joined to nothing, and
        an add-on restarted by Docker may have a new address. Returns how
        many upstreams were pointed somewhere new.
        """
        records = [r for r in self.installed_store.list() if r.addon_key is not None]
        if not records:
            return 0
        await self.runtime.attach_hub()
        moved = 0
        for record in records:
            assert record.addon_key is not None
            entry = await self.market_service.get_entry(record.entry_id)
            status = await self.runtime.status(record.addon_key)
            if entry is None or entry.container is None or status.address is None:
                continue
            try:
                current = self.upstream_service.config(record.upstream_key)
            except UpstreamNotConfiguredError:
                continue
            url = _addon_url(status, entry.container)
            if current.url != url:
                moved += 1
            await self._point_upstream_at(current, url)
        return moved

    def start_reconcile(self) -> None:
        """Run :meth:`reconcile_containers` in the background at startup.

        The supervisor may start after the hub; it is retried for a while
        before giving up (the health monitor reports the add-on as down).
        """
        if self._reconcile_task is not None or not any(
            r.addon_key for r in self.installed_store.list()
        ):
            return

        async def _run() -> None:
            for attempt in range(RECONCILE_ATTEMPTS):
                try:
                    moved = await self.reconcile_containers()
                    logger.info("container add-ons reconnected (%d moved)", moved)
                    return
                except (SupervisorUnavailable, SupervisorRequestError) as exc:
                    logger.warning(
                        "add-on supervisor not ready (%s); retry %d/%d",
                        exc,
                        attempt + 1,
                        RECONCILE_ATTEMPTS,
                    )
                except Exception:  # noqa: BLE001 - never crash the hub over this
                    logger.exception("reconnecting container add-ons failed")
                    return
                await asyncio.sleep(RECONCILE_RETRY_SECONDS)

        self._reconcile_task = asyncio.create_task(_run())

    async def aclose(self) -> None:
        if self._reconcile_task is not None:
            self._reconcile_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reconcile_task
            self._reconcile_task = None

    async def check_updates(self) -> list[InstalledAddonOut]:
        """Recompute every installed container's update status and publish
        ``addon.update_available`` for one whose availability just turned
        on — called after the curated index refreshes (deliverable #4)."""
        changed: list[InstalledAddonOut] = []
        for out in await self._outs():
            if not out.update_available:
                self._update_announced.discard(out.upstream_key)
                continue
            changed.append(out)
            if out.upstream_key not in self._update_announced:
                # Issue #397: the event fires when availability *turns on*,
                # not on every index refresh while it stays on.
                self._update_announced.add(out.upstream_key)
                self._publish(
                    "addon.update_available",
                    {
                        "entry_id": out.entry_id,
                        "upstream_key": out.upstream_key,
                        "installed_ref": out.installed_ref,
                        "available_ref": out.current_ref,
                    },
                )
        return changed


def build_market_install_router(service: InstallService) -> APIRouter:
    router = APIRouter(prefix="/api/market", tags=["market"])

    @router.get("/entry/{entry_id:path}/plan", response_model=PlanPreview)
    async def plan_preview(entry_id: str) -> PlanPreview:
        """What installing this entry would run — for the consent screen (#349)."""
        return await service.preview(entry_id)

    @router.post("/entry/{entry_id:path}/consent", response_model=ConsentTokenOut)
    async def issue_consent(entry_id: str) -> ConsentTokenOut:
        return await service.issue_consent(entry_id)

    @router.post("/entry/{entry_id:path}/install", response_model=InstalledAddonOut)
    async def install_entry(entry_id: str, body: InstallRequest) -> InstalledAddonOut:
        return await service.install(entry_id, body)

    @router.get("/installed", response_model=list[InstalledAddonOut])
    async def list_installed() -> list[InstalledAddonOut]:
        return await service.list_installed()

    @router.post("/installed/{upstream_key}/update", response_model=InstalledAddonOut)
    async def update_installed(upstream_key: str, body: UpdateRequest) -> InstalledAddonOut:
        return await service.update(upstream_key, body)

    @router.get("/supervisor", response_model=SupervisorStateOut)
    async def supervisor_state() -> SupervisorStateOut:
        """Whether the add-on supervisor runs, for the dashboard (ADR-008)."""
        return await service.supervisor_state()

    @router.post("/installed/check_updates", response_model=list[InstalledAddonOut])
    async def check_updates() -> list[InstalledAddonOut]:
        return await service.check_updates()

    @router.delete("/installed/{upstream_key}", status_code=204)
    async def uninstall_installed(upstream_key: str) -> None:
        await service.uninstall(upstream_key)

    @router.websocket("/installed/{upstream_key}/screen")
    async def screen(websocket: WebSocket, upstream_key: str) -> None:
        """The add-on's screen as VNC over this WebSocket (issue #493)."""
        await relay_screen(websocket, service, upstream_key)

    return router


def wire_market_index_updates(event_bus: EventBus, service: InstallService) -> Callable[[], None]:
    """Subscribe ``service.check_updates()`` onto ``market.index.updated``
    (deliverable #4: "addon.update_available event, curated index version
    vs installed"). ``EventBus.on`` callbacks are synchronous, so the
    actual (async) check is scheduled as a background task — a failure in
    it is logged, never raised into the publisher (same posture every
    other bus subscriber in this codebase takes)."""

    _pending_checks: set[asyncio.Task[None]] = set()

    def _on_event(envelope: Envelope) -> None:
        if envelope.event != "market.index.updated":
            return

        async def _run() -> None:
            try:
                await service.check_updates()
            except Exception:  # noqa: BLE001 - a failed check must not break the bus
                logger.exception("checking for marketplace add-on updates failed")

        task = asyncio.create_task(_run())
        # Issue #397: a bare create_task can be garbage-collected mid-flight.
        _pending_checks.add(task)
        task.add_done_callback(_pending_checks.discard)

    return event_bus.on(_on_event)


__all__ = [
    "CONSENT_TTL_SECONDS",
    "ConsentStore",
    "ConsentTokenOut",
    "InstallPlan",
    "InstallRequest",
    "InstallService",
    "InstalledAddonOut",
    "MarketInstallError",
    "SupervisorStateOut",
    "UpdateRequest",
    "build_market_install_router",
    "wire_market_index_updates",
]
