"""The network route at run time (SPEC-709): settings, gateway, verification.

:class:`NetworkRouteService` is the hub's one :class:`RouteProvider`. It
keeps the owner's ``network:`` settings, turns them into the route
gateway's configuration (handed to the add-on supervisor, which runs the
gateway container), mints the per-component gateway credentials, and
answers "does the route work, and which address does each component leave
through?".

Secrets: the proxy password and the Tailscale auth key are read from the
secret store only to build the gateway's configuration; they appear in no
return value, status and log line of this module.

Consistency (SPEC-709 "Consistency", #1269): every change of the settings or
a route credential runs under one lock, from the first write to the add-ons
being put on their route, so two saves never interleave. A credential is
stored with the address it belongs to and found only through it
(:mod:`.credentials`), so a process end between the writes leaves the old
address with its credential or the new address with its own. The gateway's
address is withdrawn before a change and handed out again only when the
supervisor confirms, by
fingerprint, that the gateway runs exactly the configuration the owner
wants; an answer about an earlier configuration is dropped; a gateway that
does not run it is removed. Every component credential is bound to the
component's route (:func:`~palaia_hub.netroute.common.route_binding`).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx

from ..state import fs as state_fs
from .common import (
    ADDRESS_SERVICE_URL,
    AI_TOOLS,
    GATEWAY_ALIAS,
    GATEWAY_CONFIG_VERSION,
    GATEWAY_PORT,
    NO_PROXY,
    PROXY_PASSWORD_SECRET,
    ROUTE_SECRETS,
    TAILSCALE_AUTH_KEY_SECRET,
    RouteKind,
    gateway_password,
    gateway_user,
    proxy_env,
    proxy_url_for,
    route_binding,
    status_token,
)
from .credentials import (
    ConfigFileNotSaved,
    ConfigFileUnclear,
    CredentialStore,
    Move,
    RevisionNeeded,
    RouteCredentials,
    StaleSettings,
    address_key,
    network_section,
)
from .provider import AddonRouteMode, HubRoute, ProcessRoute, RouteUnavailable
from .settings import LEGACY_ID_FIELDS, NetworkSettings, render_network_section
from .transport import set_route_provider

logger = logging.getLogger(__name__)

#: Where the gateway credential key lives in the hub's home (0600).
KEY_FILENAME = "network-route.key"
#: The Tailscale device name of the gateway in the owner's tailnet.
GATEWAY_HOSTNAME = "palaia-route"
#: ``NO_PROXY`` of a routed add-on or script step: they have no other way
#: out, so local and tailnet destinations go to the gateway, which connects
#: them directly (never through the proxy or exit node).
CONTAINER_NO_PROXY = "localhost,127.0.0.1,::1"
STATUS_TIMEOUT_SECONDS = 5.0
PROBE_TIMEOUT_SECONDS = 45.0
#: How long a shutdown waits for a change that is being stored.
STORE_TIMEOUT_SECONDS = 10.0
CHECK_TIMEOUT_SECONDS = 30.0
_MAX_TEXT = 300
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_IP_LINE = re.compile(r"^ip=([0-9A-Fa-f:.]{2,45})$", re.M)

TOOL_LABELS = {
    "claude": "Claude Code",
    "codex": "Codex",
    "agy": "Antigravity",
    "grok": "Grok Build",
}


class GatewayRuntime(Protocol):
    """The add-on supervisor's route-gateway calls (``market.supervisor_client``)."""

    async def put_route(self, config: dict[str, Any] | None) -> Any: ...

    async def route_status(self) -> Any | None: ...


class AddonRoutes(Protocol):
    """What the network service needs of the add-on install service."""

    def route_components(self) -> list[Any]: ...

    async def apply_routes(self) -> None: ...

    async def recheck_routes(self) -> None:
        """Put add-ons on their route that were started outside palaia since."""
        ...

    def route_failures(self) -> dict[str, str]:
        """Add-ons whose container could not be put on its current route
        yet, by add-on key, with the reason in plain words."""
        ...

    def applied_routes(self) -> dict[str, str | None]:
        """Per add-on key, the route (its fingerprint, ``None`` for none) the
        supervisor last confirmed its running container has. An add-on not
        listed is not confirmed on any route."""
        ...


def config_fingerprint(config: dict[str, Any] | None) -> str | None:
    """The hash the supervisor labels a gateway running ``config`` with."""
    if config is None:
        return None
    from ..supervisor.policy import PolicyError, gateway_config_hash, gateway_config_json

    try:
        return gateway_config_hash(gateway_config_json(config))
    except PolicyError:
        return None


def _now_iso(at: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if at is None else at, UTC).isoformat(
        timespec="seconds"
    )


def clean_text(value: Any, limit: int = _MAX_TEXT) -> str | None:
    """Untrusted text (from the gateway or the helper) made safe to show."""
    if not isinstance(value, str):
        return None
    text = _CONTROL.sub(" ", value).strip()
    return text[:limit] or None


def parse_address(body: str) -> str | None:
    """The ``ip=`` line of the address service's answer."""
    match = _IP_LINE.search(body)
    return match.group(1) if match else None


@dataclass
class ComponentState:
    """The last verification of one component."""

    state: str = "unverified"
    address: str | None = None
    detail: str | None = None
    checked_at: str | None = None
    last_used_at: str | None = None
    enforced: bool | None = None


@dataclass
class _Gateway:
    state: str = "off"
    detail: str | None = None
    address: str | None = None


@dataclass
class _ToolEvidence:
    #: A tagged operation with network use left no connection at the gateway.
    ignores: bool = False
    detail: str | None = None
    last_used_at: str | None = None


@dataclass
class AddonComponent:
    addon_key: str
    name: str
    mode: AddonRouteMode = "env"


@dataclass
class _Checks:
    by_component: dict[str, ComponentState] = field(default_factory=dict)
    direct_address: str | None = None
    direct_checked_at: str | None = None


class NetworkRouteService:
    """The hub's network route: settings, gateway, provider and verification."""

    def __init__(
        self,
        *,
        settings: NetworkSettings,
        config_path: Path | None,
        home: Path,
        secret_store: CredentialStore | None = None,
        runtime: GatewayRuntime | None = None,
        helper: Any | None = None,
        http_factory: Callable[[], httpx.AsyncClient] | None = None,
        routed_http_factory: Callable[[], httpx.AsyncClient] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._settings = settings
        self._config_path = config_path
        self._home = home
        #: The credentials, each with its address; ``None``: this service
        #: has none and cannot store any.
        self._credentials = (
            RouteCredentials(secret_store, home) if secret_store is not None else None
        )
        #: Whether the stored credentials are in line with ``config.yaml``
        #: (:meth:`settle`); a change does that first.
        self._settled = False
        #: The last step of storing a change failed: ``config.yaml`` may not
        #: hold what is in use, so it is asked before a copy is written.
        self._unfinished = False
        self._saves: set[asyncio.Task[None]] = set()
        #: Clear while a change is between its first and its last write.
        self._stored = asyncio.Event()
        self._stored.set()
        self._closing = False
        self._runtime = runtime
        self._helper = helper
        self._http_factory = http_factory or (lambda: httpx.AsyncClient(trust_env=False))
        self._routed_http_factory = routed_http_factory
        self._clock = clock
        self._key = self._load_key()
        # Programs the hub starts itself (an external server's process) get
        # the hub's route in their environment once; they are restarted
        # whenever that route changes.
        self._hub_listeners: list[Callable[[], Awaitable[None]]] = []
        self._gateway = _Gateway()
        self._addons: AddonRoutes | None = None
        #: Every change of the settings, a credential or the gateway runs
        #: under this lock, from its first write to the add-ons being put on
        #: their route: two saves never interleave (#1269).
        self._lock = asyncio.Lock()
        #: Counts changes and applies started: an answer of the supervisor
        #: asked for before the count moved is about an earlier route.
        self._epoch = 0
        #: A change or apply is under way: the gateway's address stays
        #: withdrawn until it is confirmed.
        self._changing = False
        self._bindings: dict[str, str] | None = None
        #: The fingerprint of the configuration the gateway was last
        #: confirmed to run with an address; ``None`` when it is not.
        self._confirmed_fp: str | None = None
        self._tools: dict[str, _ToolEvidence] = {}
        self._checks = _Checks()
        self._applied_at = clock()
        #: The settings are not (or not confirmed) applied to the gateway or
        #: every add-on: :meth:`reapply_if_needed` applies them again.
        self._reapply = False
        self._last_hub_route = self.hub_route()

    # ------------------------------------------------------------ settings

    @property
    def settings(self) -> NetworkSettings:
        return self._settings

    @property
    def key(self) -> str:
        return self._key

    def set_addon_routes(self, addons: AddonRoutes | None) -> None:
        self._addons = addons

    def on_hub_route_change(self, listener: Callable[[], Awaitable[None]]) -> None:
        """Call ``listener`` whenever the hub's route (or the gateway's
        address in it) changes."""
        self._hub_listeners.append(listener)

    async def _notify_hub_route(self) -> None:
        current = self.hub_route()
        previous, self._last_hub_route = self._last_hub_route, current
        if (previous.kind, previous.proxy_url) == (current.kind, current.proxy_url):
            return
        for listener in self._hub_listeners:
            try:
                await listener()
            except Exception:  # noqa: BLE001 - one listener must not stop the others
                logger.exception("could not follow the hub's new network route")

    def set_helper(self, helper: Any | None) -> None:
        self._helper = helper

    def _load_key(self) -> str:
        path = self._home / KEY_FILENAME
        try:
            text = path.read_text(encoding="ascii").strip()
            if re.fullmatch(r"[0-9a-f]{64}", text):
                return text
            logger.warning("%s is not a route key; a new one is made", path)
        except FileNotFoundError:
            pass
        except OSError:
            logger.exception("cannot read %s; a new route key is made", path)
        key = secrets.token_hex(32)
        try:
            state_fs.write_file(path, (key + "\n").encode("ascii"), what="the route key")
        except OSError:
            logger.exception("cannot store the route key; it lasts until palaia restarts")
        return key

    @property
    def revision(self) -> str:
        """Names the settings and the credentials stored for their addresses
        as they are now: a form sends the one it was loaded with, so a save
        from an older one is refused."""
        settings = self._settings
        state = [settings.model_dump(mode="json"), *(self.credential(n) for n in ROUTE_SECRETS)]
        dumped = json.dumps(state, sort_keys=True).encode("utf-8")
        # Keyed: nobody who sees it can try out what the credentials are.
        return hmac.new(bytes.fromhex(self._key), dumped, hashlib.sha256).hexdigest()[:16]

    async def update(self, new: NetworkSettings) -> None:
        """Store ``new`` in ``config.yaml`` and apply it (the stored route
        credentials stay with their address)."""
        await self.change(new)

    async def change(
        self,
        new: NetworkSettings | None = None,
        credentials: Mapping[str, str | None] | None = None,
        *,
        owner_only: Mapping[str, bool] | None = None,
        revision: str | None = None,
    ) -> None:
        """Replace the settings (``None``: keep them) and the given route
        credentials (``None`` as a value: none from now on), store them and
        apply. ``revision``: the settings the caller's change starts from.

        Serialised with every other change, and not cut short when the
        caller goes away. A process end or an error at any step leaves the
        old address with its credential or the new one with its own
        (:mod:`.credentials`).

        Raises:
            RouteChangeRefused: the address changes and the change does not
                say what becomes of the credential stored for the old one,
                a credential has no address, ``revision`` is not the
                current one, or ``config.yaml`` cannot be changed so that it
                holds the new settings; nothing changed.
            SecretStoreError: a credential could not be stored; nothing
                changed.
            OSError and friends: ``config.yaml`` could not be written;
                nothing changed.
        """
        given = dict(credentials or {})
        held = dict(owner_only or {})
        unknown = sorted(set(given) - set(ROUTE_SECRETS))
        if unknown:
            raise ValueError(f"{unknown[0]} is not a route credential")
        if given and self._credentials is None:
            raise RuntimeError("route credentials cannot be changed without the secret store")
        save = asyncio.create_task(self._change(new, given, held, revision))
        self._saves.add(save)
        save.add_done_callback(self._saves.discard)
        await asyncio.shield(save)

    async def close(self) -> None:
        """Before the secret store closes: a change being stored gets
        through (a save outlives its caller), and none starts any more."""
        self._closing = True
        try:
            await asyncio.wait_for(self._stored.wait(), STORE_TIMEOUT_SECONDS)
        except TimeoutError:
            logger.warning("a network route change is cut off; the next start finishes it")

    async def _change(
        self,
        new: NetworkSettings | None,
        given: dict[str, str | None],
        held: dict[str, bool],
        revision: str | None,
    ) -> None:
        async with self._lock:
            if self._closing:
                # The secret store closes: nothing of this change is stored.
                raise asyncio.CancelledError
            self._stored.clear()
            try:
                await self._change_locked(new, given, held, revision)
            finally:
                self._stored.set()

    async def _change_locked(
        self,
        new: NetworkSettings | None,
        given: dict[str, str | None],
        held: dict[str, bool],
        revision: str | None,
    ) -> None:
        if revision is not None and revision != self.revision:
            raise StaleSettings
        if not self._settled:
            await self._settle_locked()
        old = self._settings
        # A credential on its own changes nothing else.
        target = old if new is None else self._pruned(new)
        moves = (
            [] if self._credentials is None else self._credentials.plan(old, target, given, held)
        )
        # The address of the gateway as it runs now is withdrawn before
        # anything changes; only a confirmed apply hands one out again.
        self._epoch += 1
        self._changing = True
        self._confirmed_fp = None
        self._gateway = _Gateway(
            state="unavailable",
            detail="palaia is applying a changed network route.",
        )
        try:
            await self._store_change(old, target, moves)
        except Exception:
            self._stored.set()
            # The settings did not change: the route they describe is
            # confirmed again before anything uses it.
            await self._apply_locked()
            raise
        except BaseException:
            # The process ends: the next start settles the rest.
            self._changing = False
            raise
        self._settings = target
        self._stored.set()
        self._bindings = None
        await self._apply_locked()

    async def _store_change(
        self, old: NetworkSettings, target: NetworkSettings, moves: list[Move]
    ) -> None:
        """Write ``target`` and its credentials, in the order
        :mod:`.credentials` describes. Raises with neither changed."""
        section = render_network_section(target)
        if self._config_path is None:
            if self._credentials is not None:
                self._credentials.finish(moves)
            return
        if section == render_network_section(old) and not self._unfinished:
            if self._credentials is None or not moves:
                return
            if await asyncio.to_thread(self._settings_on_disk) == target:
                self._credentials.finish(moves)
                return
            # Edited since the start: written again below, before the copy.
        await asyncio.to_thread(self._refuse_unclear_file, section, target)
        if self._credentials is not None:
            self._credentials.begin(moves)
        try:
            await self._write_section(section)
            failed: Exception | None = None
        except Exception as exc:  # noqa: BLE001 - what the file holds decides
            failed = exc
        on_disk = await asyncio.to_thread(self._settings_on_disk)
        if on_disk != target:
            self._undo(moves, verified=on_disk == old)
            raise failed or ConfigFileNotSaved()
        if failed is not None:
            # What the file holds is what counts, also after a restart.
            logger.error(
                "config.yaml holds the new network route, but its write failed", exc_info=failed
            )
        if self._credentials is None:
            return
        try:
            self._credentials.finish(moves)
            self._unfinished = False
        except Exception:  # noqa: BLE001 - the new address has its credential
            logger.exception("could not finish storing the route credentials; palaia tries again")
            self._settled, self._unfinished = False, True

    def _refuse_unclear_file(self, section: str, target: NetworkSettings) -> None:
        """Before anything is written: the file as the change would leave it
        must hold ``target`` for the loader, in one ``network`` section."""
        assert self._config_path is not None
        from ..config import network_in_config
        from ..modes.patch import config_with_section, top_level_count

        path = self._config_path
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        try:
            changed = config_with_section(text, "network", section)
            twice = top_level_count(changed, "network") > 1
            clear = not twice and network_in_config(path, changed) == target
        except Exception as exc:  # noqa: BLE001 - not YAML, or not the hub's settings
            logger.warning("cannot change the network section of %s: %s", path, exc)
            raise ConfigFileUnclear() from exc
        if not clear:
            raise ConfigFileUnclear(twice=twice)

    def _undo(self, moves: list[Move], *, verified: bool) -> None:
        """After a refused ``config.yaml`` write. Only once the file is known
        to hold the old address does an earlier version get its credential
        to read again."""
        if self._credentials is None:
            return
        try:
            if verified:
                self._credentials.undo(moves)
                return
        except Exception:  # noqa: BLE001 - the write's own error is what matters
            logger.exception("could not put the route credentials back; palaia tries again")
        self._settled, self._unfinished = False, True

    def _settings_on_disk(self) -> NetworkSettings | None:
        """What the hub's loader reads now; ``None`` when it cannot."""
        assert self._config_path is not None
        from ..config import network_in_config

        try:
            return network_in_config(self._config_path)
        except Exception:  # noqa: BLE001 - unknown is not the old address
            logger.exception("cannot read the network route in config.yaml")
            return None

    async def _write_section(self, section: str) -> None:
        assert self._config_path is not None
        from ..modes.patch import replace_config_section

        await asyncio.to_thread(replace_config_section, self._config_path, "network", section)

    def check_revision(self, revision: str | None) -> None:
        """Refuse a change that does not start from the settings and
        credentials as they are now. :meth:`change` checks again, under its
        lock; this one answers early."""
        if revision is None:
            raise RevisionNeeded
        if revision != self.revision:
            raise StaleSettings

    async def set_credential(
        self, name: str, value: str | None, *, owner_only: bool, revision: str | None
    ) -> None:
        """Store (or with ``None`` delete) the route credential ``name`` for
        the address in use and apply: the write path of
        ``PUT``/``DELETE /api/secrets/<name>`` for the two route secrets.
        ``revision``: the state its caller saw, which names the address the
        value is meant for; without it nothing is written."""
        if revision is None:
            raise RevisionNeeded
        await self.change(None, {name: value}, owner_only={name: owner_only}, revision=revision)

    def credential(self, name: str) -> str | None:
        """The route credential ``name`` stored for the address in use, or
        ``None``: another address's is never returned."""
        if self._credentials is None:
            return None
        return self._credentials.value(name, self._settings)

    def credential_asked(self, name: str) -> bool:
        """Whether the owner has to enter the route credential ``name``
        again: an earlier version of palaia, or a test build, left one here
        that is not known to belong to the address in use."""
        return self._credentials is not None and self._credentials.asked(name)

    async def _settle_locked(self) -> None:
        """Bring the stored credentials in line with ``config.yaml``
        (:meth:`.credentials.RouteCredentials.settle`). Nothing is taken
        for the address in use that may belong to another one."""
        if self._credentials is None:
            self._settled = True
            return
        self._settled = False
        if self._config_path is not None:
            on_disk = await asyncio.to_thread(self._settings_on_disk)
            if on_disk != self._settings:
                logger.warning("config.yaml does not hold the network route in use")
                self._unfinished = True
                return
        settled = self._credentials.settle(self._settings)
        self._bindings = None
        if settled:
            await self._forget_test_build()
        self._settled, self._unfinished = settled, False

    async def _forget_test_build(self) -> None:
        """Remove the ids an rc24 test build kept, now that every credential
        is stored with its address: out of ``config.yaml``, so an earlier
        version can read it (#1271), and their file."""
        assert self._credentials is not None
        try:
            if self._config_path is not None:
                section = await asyncio.to_thread(network_section, self._config_path)
                if any(field in section for field in LEGACY_ID_FIELDS):
                    await self._write_section(render_network_section(self._settings))
            await asyncio.to_thread(self._credentials.forget_test_build)
        except Exception:  # noqa: BLE001 - tried again at the next start
            logger.exception("could not remove the route credential ids of a test build")

    def _pruned(self, settings: NetworkSettings) -> NetworkSettings:
        """``settings`` without overrides of add-ons that are not installed;
        unchanged while the installed ones cannot be listed."""
        listed = self._listed_addons()
        if listed is None:
            return settings
        installed = {f"addon:{a.addon_key}" for a in listed}
        kept = {
            c: k
            for c, k in settings.overrides.items()
            if not c.startswith("addon:") or c in installed
        }
        if kept == settings.overrides:
            return settings
        return settings.model_copy(update={"overrides": kept})

    async def secret_changed(self, name: str) -> None:
        """The secret-store hook: a route credential changed, so re-apply."""
        if name in ROUTE_SECRETS:
            await self.apply()

    # ---------------------------------------------------------- components

    def _listed_addons(self) -> list[AddonComponent] | None:
        """The installed add-ons; ``None`` when they cannot be listed."""
        if self._addons is None:
            return None
        try:
            return [
                AddonComponent(
                    addon_key=str(info.addon_key),
                    name=str(getattr(info, "name", info.addon_key)),
                    mode=getattr(info, "mode", "env"),
                )
                for info in self._addons.route_components()
            ]
        except Exception:  # noqa: BLE001 - a broken store must not break the route
            logger.exception("cannot list the add-ons for the network route")
            return None

    def addon_components(self) -> list[AddonComponent]:
        """The installed add-ons. While they cannot be listed, those with a
        route of their own: neither the gateway nor a form forgets it."""
        if self._addons is None:
            return []
        listed = self._listed_addons()
        if listed is not None:
            return listed
        keys = [
            c.removeprefix("addon:") for c in self._settings.overrides if c.startswith("addon:")
        ]
        return [AddonComponent(addon_key=key, name=key) for key in keys]

    def component_ids(self) -> list[str]:
        return [
            "hub",
            *(f"aitool:{tool}" for tool in AI_TOOLS),
            *(f"addon:{a.addon_key}" for a in self.addon_components()),
        ]

    def kind_for(self, component: str) -> RouteKind:
        return self._settings.kind_for(component)

    def _kinds_in_use(self, components: Iterable[str]) -> set[RouteKind]:
        return {self.kind_for(c) for c in components}

    # ------------------------------------------------------------- gateway

    def _upstreams(self) -> dict[str, dict[str, Any] | None]:
        """The gateway configuration's ``proxy`` and ``tailscale`` sections:
        for every route a component uses, and for the server-wide route also
        while every component has an override. The gateway's configuration
        names that one as its ``default``, and a component added later uses
        it."""
        settings = self._settings
        used = {settings.route, *self._kinds_in_use(self.component_ids())}
        proxy = None
        if "proxy" in used and settings.proxy_url:
            proxy = {
                "url": settings.proxy_url,
                "username": settings.proxy_username,
                "password": self.credential(PROXY_PASSWORD_SECRET),
            }
        tailscale = None
        if "tailscale" in used and settings.tailscale_exit_node:
            tailscale = {
                "exit_node": settings.tailscale_exit_node,
                "auth_key": self.credential(TAILSCALE_AUTH_KEY_SECRET),
                "hostname": GATEWAY_HOSTNAME,
            }
        return {"proxy": proxy, "tailscale": tailscale}

    def gateway_config(self) -> dict[str, Any] | None:
        """The gateway's ``PALAIA_ROUTE_CONFIG``, or ``None`` when every
        component is on ``direct`` (then no gateway runs)."""
        components = self.component_ids()
        used = self._kinds_in_use(components)
        if used <= {"direct"}:
            return None
        default = self._settings.route
        routes = {
            gateway_user(c): kind for c in components if (kind := self.kind_for(c)) != default
        }
        return {
            "version": GATEWAY_CONFIG_VERSION,
            "key": self._key,
            "default": default,
            "routes": dict(sorted(routes.items())),
            **self._upstreams(),
        }

    def _binding(self, kind: RouteKind) -> str:
        """What a credential for route ``kind`` is bound to now: the route
        as the owner wants it (:func:`route_binding`), from the same
        sections :meth:`gateway_config` hands the gateway."""
        if self._bindings is None:
            sections = self._upstreams()
            self._bindings = {k: route_binding(sections, k) for k in ("direct", *sections)}
        return self._bindings[kind]

    async def settle(self) -> None:
        """Finish a credential change a process end cut off, and take over
        what an earlier version stored; idempotent."""
        async with self._lock:
            await self._settle_locked()

    async def start(self) -> None:
        """At hub start: finish a change a process end cut off, then apply
        the stored settings (the gateway's address is learnt from the
        supervisor)."""
        async with self._lock:
            try:
                await self._settle_locked()
            except Exception:  # noqa: BLE001 - tried again; no wrong credential is used
                logger.exception("could not settle the route credentials")
            await self._apply_locked()

    @property
    def needs_reapply(self) -> bool:
        """Whether the settings still wait to be applied (a failed or
        unconfirmed change)."""
        return self._reapply

    async def reapply_if_needed(self) -> None:
        """Apply the settings again if a change did not get through."""
        if self._reapply:
            await self.apply()

    async def finish_if_needed(self) -> None:
        """Finish storing a credential whose last step failed."""
        if self._unfinished:
            await self.settle()

    async def recheck_addons(self) -> None:
        """Put add-ons on their route that were started outside palaia
        (``docker start``) since the last apply."""
        if self._addons is None:
            return
        async with self._lock:
            await self._addons.recheck_routes()

    async def apply(self) -> None:
        """Bring the gateway and the add-ons in line with the settings."""
        async with self._lock:
            await self._apply_locked()

    async def _apply_locked(self) -> None:
        """:meth:`apply`, with the lock held.

        The gateway counts as applied only once the supervisor reports it
        runs exactly this configuration (its fingerprint). Until then
        nothing is handed its address, script steps get no route, and a
        gateway that still runs another configuration is removed, so
        nothing leaves through a route the owner no longer wants (fail
        closed); the status names the failure, and
        :meth:`reapply_if_needed` tries again.
        """
        self._epoch += 1
        config = self.gateway_config()
        # The address stays usable through an apply only when the gateway
        # was confirmed on exactly this configuration already (the minute's
        # retry of an add-on); any other one is withdrawn first.
        self._changing = config_fingerprint(config) != self._confirmed_fp or config is None
        try:
            self._bindings = None
            self._applied_at = self._clock()
            self._tools.clear()
            self._checks = _Checks()
            confirmed = True
            if self._runtime is None:
                self._confirmed_fp = None
                self._gateway = _Gateway(
                    state="off" if config is None else "unavailable",
                    detail=None
                    if config is None
                    else "palaia's add-on supervisor is not available, so the route cannot run.",
                )
            else:
                try:
                    status = await self._runtime.put_route(config)
                except Exception as exc:  # noqa: BLE001 - shown, never raised to the caller
                    logger.warning("could not apply the network route: %s", type(exc).__name__)
                    confirmed = False
                    self._confirmed_fp = None
                    self._gateway = _Gateway(
                        state="off" if config is None else "unavailable",
                        detail=None
                        if config is None
                        else "palaia's add-on supervisor did not apply the route; nothing uses "
                        "the route until it does, and palaia tries again. Check Settings › "
                        "Add-ons.",
                    )
                else:
                    confirmed = self._note_gateway(status, config)
                if not confirmed and config is not None:
                    await self._remove_unconfirmed_gateway()
            self._reapply = not confirmed
        finally:
            self._changing = False
        await self._notify_hub_route()
        if self._addons is not None:
            try:
                await self._addons.apply_routes()
            except Exception:  # noqa: BLE001 - the others still apply
                logger.exception("could not put every add-on on its network route")
                self._reapply = True

    async def _remove_unconfirmed_gateway(self) -> None:
        """A gateway that does not run the configuration the owner wants may
        still run an earlier one, which a container that was not put on its
        new route could still use: it is removed (fail closed)."""
        assert self._runtime is not None
        try:
            await self._runtime.put_route(None)
        except Exception as exc:  # noqa: BLE001 - shown; tried again with the next apply
            logger.warning(
                "could not remove the route gateway that runs an earlier route: %s",
                type(exc).__name__,
            )
        else:
            logger.info("removed the route gateway until it runs the current route")

    def _note_gateway(self, status: Any, config: dict[str, Any] | None) -> bool:
        """Take the supervisor's word on the gateway; ``False`` when it does
        not run ``config``: then nothing is handed its address, and the
        route is to be applied again."""
        self._confirmed_fp = None
        if config is None:
            self._gateway = _Gateway(state="off")
            return True
        if status is None:
            self._gateway = _Gateway(
                state="unavailable",
                detail="palaia's add-on supervisor is too old to run the route gateway; "
                "update palaia.",
            )
            return True
        state = str(getattr(status, "state", "missing"))
        address = getattr(status, "address", None)
        if state == "running" and getattr(status, "config", None) != config_fingerprint(config):
            self._gateway = _Gateway(
                state="unavailable",
                detail="The route gateway still runs an earlier route; nothing uses it until "
                "palaia has applied the current one.",
            )
            return False
        if state != "running":
            self._gateway = _Gateway(
                state="unavailable", detail="The route gateway is not running."
            )
            return False
        if address:
            self._gateway = _Gateway(state="running", address=str(address))
            self._confirmed_fp = config_fingerprint(config)
        else:
            self._gateway = _Gateway(state="starting")
        return True

    async def refresh_gateway(self) -> None:
        """Ask the supervisor where the gateway is (it gets a new address
        when Docker restarts it), and whether it runs the current route.

        An answer that arrives after a change or apply started is about an
        earlier route and is dropped (#1269): it never hands out an address
        the current settings did not confirm.
        """
        config = self.gateway_config()
        if config is None:
            if self._gateway.state != "off" and not self._changing:
                self._gateway = _Gateway(state="off")
                await self._notify_hub_route()
            return
        if self._runtime is None or self._changing:
            return
        epoch = self._epoch
        asked = config_fingerprint(config)
        try:
            status = await self._runtime.route_status()
        except Exception:  # noqa: BLE001
            logger.warning("could not read the route gateway's state")
            return
        current = self.gateway_config()
        if self._changing or self._epoch != epoch or config_fingerprint(current) != asked:
            logger.info("dropped an answer about the route gateway that came in after a change")
            return
        if not self._note_gateway(status, current):
            self._reapply = True
        await self._notify_hub_route()

    def _confirmed(self) -> bool:
        """Whether the gateway runs the configuration the owner wants."""
        return not self._changing and self._gateway.address is not None

    # ------------------------------------------------------------ provider

    def hub_route(self) -> HubRoute:
        kind = self.kind_for("hub")
        if kind == "direct":
            return HubRoute(kind="direct")
        address = self._gateway.address
        if address is None or self._changing:
            return HubRoute(kind=kind, error=self._unavailable_reason())
        return HubRoute(
            kind=kind,
            proxy_url=proxy_url_for(self._key, "hub", address, binding=self._binding(kind)),
        )

    def route_target(self, kind: str) -> str | None:
        """Where route ``kind`` leaves, in the gateway's words and without a
        credential: ``proxy socks5://host:1080``, ``exit node home-router``."""
        if kind == "proxy" and self._settings.proxy_url:
            return f"proxy {self._settings.proxy_url}"
        if kind == "tailscale" and self._settings.tailscale_exit_node:
            return f"exit node {self._settings.tailscale_exit_node}"
        return None

    def _unavailable_reason(self) -> str:
        detail = self._gateway.detail or "The route gateway is not running yet."
        return f"The network route cannot be used right now: {detail}"

    async def helper_route(self, tool: str, *, tag: str | None = None) -> ProcessRoute | None:
        component = f"aitool:{tool}"
        kind = self.kind_for(component)
        if kind == "direct":
            return None
        if self._gateway.address is None:
            await self.refresh_gateway()
        address = self._gateway.address
        if address is None or self._changing:
            raise RouteUnavailable(self._unavailable_reason())
        return ProcessRoute(
            proxy=proxy_url_for(
                self._key, component, address, binding=self._binding(kind), tag=tag
            ),
            no_proxy=NO_PROXY,
        )

    async def addon_route_env(self, addon_key: str, mode: AddonRouteMode) -> dict[str, str] | None:
        """The add-on's route, with a credential bound to the route the
        owner wants for it: a gateway that still runs another route refuses
        it, so the container never goes out through a route the owner no
        longer wants, also before the gateway confirmed the new one."""
        component = f"addon:{addon_key}"
        kind = self.kind_for(component)
        if kind == "direct":
            return None
        user = gateway_user(component)
        binding = self._binding(kind)
        if mode == "settings":
            return {
                "ROUTE": "proxy",
                "PROXY_URL": f"http://{GATEWAY_ALIAS}:{GATEWAY_PORT}",
                "PROXY_USERNAME": user,
                "PROXY_PASSWORD": gateway_password(self._key, user, binding),
            }
        env = proxy_env(proxy_url_for(self._key, component, GATEWAY_ALIAS, binding=binding))
        env["NO_PROXY"] = env["no_proxy"] = CONTAINER_NO_PROXY
        return env

    async def job_route_env(self) -> dict[str, str] | None:
        """A script step's route: only once the gateway runs the route the
        owner wants (#1269); until then a step with internet access does
        not run."""
        kind = self.kind_for("hub")
        if kind == "direct":
            return None
        if self._gateway.address is None:
            await self.refresh_gateway()
        if not self._confirmed():
            raise RouteUnavailable(self._unavailable_reason())
        env = proxy_env(
            proxy_url_for(self._key, "hub", GATEWAY_ALIAS, binding=self._binding(kind), tag="job")
        )
        env["NO_PROXY"] = env["no_proxy"] = CONTAINER_NO_PROXY
        return env

    async def tool_used(self, tool: str, tag: str | None, *, network_expected: bool) -> None:
        component = f"aitool:{tool}"
        if self.kind_for(component) == "direct" or tag is None:
            return
        status = await self.gateway_status()
        if status is None:
            return
        user = gateway_user(component, tag)
        seen = (status.get("users") or {}).get(user) or {}
        connections = seen.get("connections") if isinstance(seen, dict) else None
        evidence = self._tools.setdefault(tool, _ToolEvidence())
        if isinstance(connections, int) and connections > 0:
            evidence.ignores = False
            evidence.detail = None
            evidence.last_used_at = clean_text(seen.get("last_at"), 40) or _now_iso()
        elif network_expected:
            evidence.ignores = True
            evidence.detail = (
                f"{TOOL_LABELS.get(tool, tool)} worked without sending anything through the "
                "route, so it does not use the proxy settings palaia gives it."
            )
            logger.warning("%s did not use the network route in its last operation", tool)

    # ------------------------------------------------------------- status

    async def gateway_status(self, *, probe: bool = False) -> dict[str, Any] | None:
        """The gateway's own ``/status`` (or ``/probe``), or ``None``."""
        if self._gateway.address is None:
            await self.refresh_gateway()
        address = self._gateway.address
        if address is None:
            return None
        host = f"[{address}]" if ":" in address else address
        url = f"http://{host}:{GATEWAY_PORT}/{'probe' if probe else 'status'}"
        headers = {"Authorization": f"Bearer {status_token(self._key)}"}
        timeout = PROBE_TIMEOUT_SECONDS if probe else STATUS_TIMEOUT_SECONDS
        try:
            async with self._http_factory() as client:
                if probe:
                    response = await client.post(url, headers=headers, timeout=timeout)
                else:
                    response = await client.get(url, headers=headers, timeout=timeout)
            if response.status_code != 200:
                return None
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            return None
        return payload if isinstance(payload, dict) else None

    def _route_states(self, gateway: dict[str, Any] | None) -> dict[str, dict[str, Any] | None]:
        routes = (gateway or {}).get("routes") or {}
        out: dict[str, dict[str, Any] | None] = {"proxy": None, "tailscale": None}
        used = self._kinds_in_use(self.component_ids())
        for kind in ("proxy", "tailscale"):
            if kind not in used:
                continue
            raw = routes.get(kind) if isinstance(routes, dict) else None
            if not isinstance(raw, dict):
                out[kind] = {
                    # A gateway that cannot be used is no route starting up.
                    "state": "unreachable" if self._gateway.state == "unavailable" else "starting",
                    "target": self._target(kind),
                    "detail": self._gateway.detail,
                    "address": None,
                    "checked_at": None,
                    "last_ok_at": None,
                    "last_error_at": None,
                }
                continue
            state = raw.get("state")
            detail = clean_text(raw.get("detail"))
            if state == "unreachable" and (missing := self._missing_credential(kind)):
                detail = f"{detail} {missing}" if detail else missing
            out[kind] = {
                "state": state if state in ("starting", "reachable", "unreachable") else "starting",
                "target": self._target(kind),
                "detail": detail,
                "address": clean_text(raw.get("address"), 45),
                "checked_at": clean_text(raw.get("checked_at"), 40),
                "last_ok_at": clean_text(raw.get("last_ok_at"), 40),
                "last_error_at": clean_text(raw.get("last_error_at"), 40),
            }
        return out

    def _missing_credential(self, kind: str) -> str | None:
        """What to enter when a route that does not work has no credential."""
        if kind == "proxy" and self._settings.proxy_username:
            if self.credential(PROXY_PASSWORD_SECRET) is None:
                return (
                    "No password is saved for this proxy address and user name; if the proxy "
                    "needs one, enter it under Settings › Network route."
                )
        elif kind == "tailscale" and self.credential(TAILSCALE_AUTH_KEY_SECRET) is None:
            return (
                "No Tailscale auth key is saved for this exit node; if palaia's device is not "
                "in your tailnet yet, enter one under Settings › Network route."
            )
        return None

    def _target(self, kind: str) -> str:
        """The route's name as shown: never a credential."""
        if kind == "proxy":
            return f"proxy {self._settings.proxy_url or ''}".strip()
        return f"exit node {self._settings.tailscale_exit_node or ''}".strip()

    def _users(self, gateway: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
        users = (gateway or {}).get("users") or {}
        return users if isinstance(users, dict) else {}

    @staticmethod
    def _last_use(users: dict[str, dict[str, Any]], base: str) -> tuple[int, str | None]:
        """Connections and the latest use of ``base`` and its tagged names."""
        count = 0
        latest: str | None = None
        for name, entry in users.items():
            if not isinstance(entry, dict) or not (name == base or name.startswith(base + ".")):
                continue
            n = entry.get("connections")
            if isinstance(n, int) and n > 0:
                count += n
                at = clean_text(entry.get("last_at"), 40)
                if at and (latest is None or at > latest):
                    latest = at
        return count, latest

    async def status(self, *, check: bool = False) -> dict[str, Any]:
        """``GET /api/network/status`` (``check``: ``POST /api/network/check``)."""
        await self.refresh_gateway()
        epoch = self._epoch
        gateway = await self.gateway_status(probe=check)
        if self._epoch != epoch or self._changing:
            # The gateway answered about a route that changed meanwhile.
            gateway = None
        if check:
            await self._run_checks()
        routes = self._route_states(gateway)
        users = self._users(gateway)
        expected = await self._expected_addon_routes()
        components = [
            self._component_status(c, routes, users, expected) for c in self._visible_components()
        ]
        return {
            "gateway": {"state": self._gateway.state, "detail": self._gateway.detail},
            "routes": {
                **routes,
                "direct": {
                    "address": self._checks.direct_address,
                    "checked_at": self._checks.direct_checked_at,
                },
            },
            "components": components,
        }

    def installed_tools(self) -> list[str] | None:
        """The AI tools installed on the server, ``None`` when unknown."""
        detect = getattr(self._helper, "last_detect", None) if self._helper else None
        if detect is None:
            return None
        names = []
        for row in getattr(detect, "tools", []) or []:
            if getattr(row, "found", False):
                names.append(str(row.tool))
        return names

    def _visible_components(self) -> list[str]:
        installed = self.installed_tools()
        tools = [t for t in AI_TOOLS if installed is None or t in installed]
        return [
            "hub",
            *(f"aitool:{t}" for t in tools),
            *(f"addon:{a.addon_key}" for a in self.addon_components()),
        ]

    def _helper_enforcement(self) -> tuple[bool | None, str | None, bool]:
        """(enforced, reason, helper supports routes) from the last detect."""
        detect = getattr(self._helper, "last_detect", None) if self._helper else None
        info = getattr(detect, "helper", None)
        if info is None:
            return None, None, True
        version = str(getattr(info, "version", "0"))
        supports = _version_at_least(version, (1, 1, 0))
        enforcement = getattr(info, "route_enforcement", None)
        reason = getattr(info, "route_enforcement_reason", None)
        return (enforcement == "landlock"), clean_text(reason), supports

    async def _expected_addon_routes(self) -> dict[str, str | None]:
        """Per add-on, the fingerprint of the route its container must have
        now (``None``: none), as the supervisor labels it."""
        from ..supervisor.policy import AddonRoute

        out: dict[str, str | None] = {}
        for addon in self.addon_components():
            try:
                env = await self.addon_route_env(addon.addon_key, addon.mode)
                out[addon.addon_key] = None if env is None else AddonRoute(env=env).fingerprint()
            except Exception:  # noqa: BLE001 - unknown: never shown as applied
                logger.exception("cannot tell the route of the add-on %s", addon.addon_key)
        return out

    def _addon_applied(self) -> dict[str, str | None]:
        applied = getattr(self._addons, "applied_routes", None)
        if applied is None:
            return {}
        try:
            found = applied()
        except Exception:  # noqa: BLE001 - a broken store must not break the status
            logger.exception("cannot list the routes the add-ons' containers are on")
            return {}
        return found if isinstance(found, dict) else {}

    def _component_status(
        self,
        component: str,
        routes: dict[str, dict[str, Any] | None],
        users: dict[str, dict[str, Any]],
        expected: dict[str, str | None] | None = None,
    ) -> dict[str, Any]:
        kind = self.kind_for(component)
        last = self._checks.by_component.get(component, ComponentState())
        out = {
            "id": component,
            "effective": kind,
            "state": last.state,
            "address": last.address,
            "detail": last.detail,
            "checked_at": last.checked_at,
            "last_used_at": last.last_used_at,
            "enforced": last.enforced,
        }
        route = routes.get(kind) if kind != "direct" else None
        if kind != "direct" and route is not None and route.get("state") == "unreachable":
            out.update(state="failing", detail=route.get("detail") or out["detail"])
        if component.startswith("aitool:"):
            self._tool_status(component.split(":", 1)[1], kind, route, users, out)
        elif component.startswith("addon:"):
            self._addon_status(component.split(":", 1)[1], kind, route, users, out, expected or {})
        elif kind != "direct" and out["address"] is None and route:
            out["address"] = route.get("address")
        return out

    def _tool_status(
        self,
        tool: str,
        kind: RouteKind,
        route: dict[str, Any] | None,
        users: dict[str, dict[str, Any]],
        out: dict[str, Any],
    ) -> None:
        if kind == "direct":
            return
        enforced, reason, supports = self._helper_enforcement()
        count, latest = self._last_use(users, gateway_user(f"aitool:{tool}"))
        if latest:
            out["last_used_at"] = latest
        evidence = self._tools.get(tool)
        if evidence is not None and evidence.last_used_at:
            out["last_used_at"] = evidence.last_used_at
        if out["address"] is None and route:
            out["address"] = route.get("address")
        if not supports:
            out.update(
                state="ignores",
                detail="The helper for the AI tools on this server is too old to use the "
                "network route, so palaia does not start the tools; update palaia.",
            )
            return
        if evidence is not None and evidence.ignores:
            out.update(state="ignores", detail=evidence.detail)
            return
        if out["state"] == "failing":
            return
        if enforced is False:
            out.update(
                state="not_enforced",
                enforced=False,
                detail=reason
                or "This server's kernel cannot hold the AI tools to the route; a tool that "
                "ignores the proxy settings could go out directly.",
            )
            return
        if out["state"] == "unverified" and count > 0:
            out["state"] = "ok"

    def _addon_status(
        self,
        addon_key: str,
        kind: RouteKind,
        route: dict[str, Any] | None,
        users: dict[str, dict[str, Any]],
        out: dict[str, Any],
        expected: dict[str, str | None],
    ) -> None:
        """An add-on's row. It counts as on its route (``enforced``) only
        once the supervisor confirmed its running container has exactly the
        route the owner wants now and the gateway runs that route (#1269):
        a failure, a container on another route or one not checked yet is
        never shown as enforced."""
        failure = self._addon_failures().get(addon_key)
        applied = self._addon_applied()
        not_applied: str | None = None
        if failure is not None:
            reason = clean_text(failure)
            not_applied = "palaia could not put this add-on on its route yet; it tries again." + (
                f" {reason}" if reason else ""
            )
        known = addon_key in applied and addon_key in expected
        elsewhere = known and applied[addon_key] != expected[addon_key]
        if not_applied is None and elsewhere:
            not_applied = "This add-on's container is not on its route yet; palaia tries again."
        if kind == "direct":
            out.update(
                state="ok" if not_applied is None else "failing",
                address=self._checks.direct_address,
                detail=not_applied,
                checked_at=self._checks.direct_checked_at,
            )
            return
        mode = next((a.mode for a in self.addon_components() if a.addon_key == addon_key), "env")
        # Its container may still have its earlier way out, directly too:
        # enforced only when confirmed on this route, with the gateway
        # running it; unknown while it was not checked (it does not run).
        if not_applied is not None:
            out["enforced"] = False
        elif known:
            out["enforced"] = self._confirmed()
        else:
            out["enforced"] = None
        if route:
            out["address"] = route.get("address")
            out["checked_at"] = route.get("checked_at")
        count, latest = self._last_use(users, gateway_user(f"addon:{addon_key}"))
        out["last_used_at"] = latest
        if not_applied is not None:
            out.update(state="failing", detail=not_applied)
            return
        if mode == "ignored":
            out.update(
                state="ignores",
                detail="This add-on does not use proxy settings, so on a route it cannot reach "
                "the internet at all.",
            )
            return
        if out["state"] == "failing":
            return
        out["state"] = "ok" if count > 0 else "no_traffic"

    def _addon_failures(self) -> dict[str, str]:
        failures = getattr(self._addons, "route_failures", None)
        if failures is None:
            return {}
        try:
            found = failures()
        except Exception:  # noqa: BLE001 - a broken store must not break the status
            logger.exception("cannot list the add-ons that are not on their route")
            return {}
        return found if isinstance(found, dict) else {}

    async def _run_checks(self) -> None:
        """Measure the hub's and every AI tool's egress now."""
        now = _now_iso()
        self._checks.direct_address, error = await self._fetch_address(self._http_factory)
        self._checks.direct_checked_at = now
        if error:
            logger.info("the direct address check failed: %s", error)
        hub = ComponentState(checked_at=now)
        if self.kind_for("hub") == "direct":
            hub.address = self._checks.direct_address
            hub.state = "ok" if hub.address else "failing"
            hub.detail = None if hub.address else error
        elif self._routed_http_factory is None:
            hub.state = "unverified"
        else:
            hub.address, hub_error = await self._fetch_address(self._routed_http_factory)
            hub.state = "ok" if hub.address else "failing"
            hub.detail = hub_error
            hub.last_used_at = now if hub.address else None
        self._checks.by_component["hub"] = hub
        installed = self.installed_tools() or []
        for tool in installed:
            self._checks.by_component[f"aitool:{tool}"] = await self._check_tool(tool, now)

    async def _fetch_address(
        self, factory: Callable[[], httpx.AsyncClient]
    ) -> tuple[str | None, str | None]:
        try:
            async with factory() as client:
                response = await client.get(ADDRESS_SERVICE_URL, timeout=CHECK_TIMEOUT_SECONDS)
            if response.status_code != 200:
                return None, f"the address service answered {response.status_code}"
            address = parse_address(response.text[:4096])
            if address is None:
                return None, "the address service gave no address"
            return address, None
        except httpx.HTTPError as exc:
            return None, clean_text(str(exc)) or type(exc).__name__

    async def _check_tool(self, tool: str, now: str) -> ComponentState:
        state = ComponentState(checked_at=now)
        helper = self._helper
        if helper is None or not hasattr(helper, "route_check"):
            state.detail = "The helper for the AI tools is not available."
            return state
        try:
            route = await self.helper_route(tool)
        except RouteUnavailable as exc:
            state.state, state.detail = "failing", str(exc)
            return state
        try:
            result = await helper.route_check(tool, route)
        except Exception as exc:  # noqa: BLE001 - shown, not raised
            state.state = "failing"
            state.detail = clean_text(str(exc)) or "The check could not run."
            return state
        via = getattr(result, "via_route", None)
        ok = bool(getattr(via, "ok", False))
        state.address = clean_text(getattr(via, "address", None), 45)
        state.enforced = getattr(result, "enforced", None)
        direct_blocked = getattr(result, "direct_blocked", None)
        if not ok:
            state.state = "failing"
            state.detail = clean_text(getattr(via, "error", None)) or "The route did not answer."
        elif route is not None and direct_blocked is False and state.enforced:
            state.state = "failing"
            state.detail = "A direct connection was still possible; the route is not enforced."
        else:
            state.state = "ok"
        return state


def _version_at_least(version: str, wanted: tuple[int, ...]) -> bool:
    parts: list[int] = []
    for piece in version.split(".")[: len(wanted)]:
        digits = re.match(r"\d+", piece)
        parts.append(int(digits.group(0)) if digits else 0)
    while len(parts) < len(wanted):
        parts.append(0)
    return tuple(parts) >= wanted


def adopt_settings(
    current: NetworkSettings,
    *,
    addon_key: str,
    route: RouteKind,
    proxy_url: str | None,
    proxy_username: str | None,
    tailscale_exit_node: str | None,
) -> NetworkSettings:
    """``current`` with an add-on's former own route adopted as its override
    (SPEC-709 "Migration"): empty server fields are filled from it.

    A ``direct`` one gets no override (it follows the server's route, as
    before); it fills empty fields of both routes, so the credentials it
    still has stored find the route they belong to.
    """
    update: dict[str, Any] = {}
    if route in ("proxy", "direct") and not current.proxy_url and proxy_url:
        update["proxy_url"] = proxy_url
        update["proxy_username"] = proxy_username
    if route in ("tailscale", "direct") and not current.tailscale_exit_node and tailscale_exit_node:
        update["tailscale_exit_node"] = tailscale_exit_node
    if route != "direct":
        update["overrides"] = {**current.overrides, f"addon:{addon_key}": route}
    return NetworkSettings.model_validate({**current.model_dump(), **update})


def _same_field(settings: NetworkSettings, name: str, value: str | None) -> bool:
    """Whether ``value``, as the settings would store it, is ``settings``'
    field ``name``."""
    try:
        written = getattr(NetworkSettings.model_validate({name: value}), name)
    except ValueError:
        return False
    return bool(written == getattr(settings, name))


def _credential_belongs(new: NetworkSettings, item: Any, source_attr: str) -> bool:
    """Whether an add-on's stored credential belongs to the route's: its
    proxy password to the same proxy and user name, its auth key to the
    same exit node. One that does not is never copied, so never deleted
    either."""
    if source_attr == "proxy_password_secret":
        fields: tuple[str, ...] = ("proxy_url", "proxy_username")
    else:
        fields = ("tailscale_exit_node",)
    return getattr(new, fields[0]) is not None and all(
        _same_field(new, name, getattr(item, name, None)) for name in fields
    )


async def _migrate_addon_route(
    service: NetworkRouteService,
    item: Any,
    route: RouteKind,
    drop: Callable[[str, bool], Awaitable[None]],
    secrets_get: Callable[[str], str | None],
) -> bool:
    """:func:`migrate_addon_routes` for one add-on: whether it was adopted."""
    try:
        new = adopt_settings(
            service.settings,
            addon_key=item.addon_key,
            route=route,
            proxy_url=getattr(item, "proxy_url", None),
            proxy_username=getattr(item, "proxy_username", None),
            tailscale_exit_node=getattr(item, "tailscale_exit_node", None),
        )
    except ValueError:
        # Its own route settings stay: dropped, the add-on would go out
        # directly. It keeps its own route, and the next start tries
        # again (an owner may correct the settings meanwhile).
        logger.warning(
            "the add-on %s has a %s route palaia cannot adopt; it keeps its own route "
            "settings until they are corrected",
            item.addon_key,
            route,
        )
        return False
    copied = True
    credentials: dict[str, str | None] = {}
    expected: dict[str, str] = {}
    for source_attr, target in (
        ("proxy_password_secret", PROXY_PASSWORD_SECRET),
        ("tailscale_auth_key_secret", TAILSCALE_AUTH_KEY_SECRET),
    ):
        moved = address_key(target, new) != address_key(target, service.settings)
        if moved:
            # An empty address is filled: one stored without an address
            # does not become this one's.
            credentials[target] = None
        source = getattr(item, source_attr, None)
        if not source:
            continue
        value = secrets_get(source)
        if value is None:
            continue
        if not _credential_belongs(new, item, source_attr):
            copied = False
            continue
        if moved or service.credential(target) is None:
            credentials[target] = value
        expected[target] = value
    await service.change(new, credentials)
    # The add-on's own secret is deleted only once its copy reads back
    # as the route's (#1242); one that differs stays.
    for target, value in expected.items():
        if service.credential(target) != value:
            copied = False
    await drop(item.addon_key, copied)
    logger.info("the add-on %s now uses the network route (%s)", item.addon_key, route)
    return True


async def migrate_addon_routes(
    service: NetworkRouteService,
    take: Callable[[], Awaitable[list[Any]]],
    drop: Callable[[str, bool], Awaitable[None]],
    secrets_get: Callable[[str], str | None],
) -> int:
    """Adopt add-ons' own route settings into the network route, once.

    ``take`` lists them (add-on key, route, fields and the secret names of
    the password and auth key); each one becomes its add-on's override (a
    ``direct`` one none), its credentials move to the route's secrets when
    those are still empty and belong to the same proxy or exit node (stored
    by the service together with the settings they belong to), and
    ``drop(addon_key, copied)`` removes the old fields from the add-on.
    ``copied`` is true only when every credential reads back unchanged as
    the route's; only then may the add-on's own ones be deleted, so a
    process end at any step leaves the old or the new ones in the store.
    Returns how many add-ons were adopted.
    """
    found = await take()
    adopted = 0
    for item in found:
        route = getattr(item, "route", None)
        if route not in ("direct", "proxy", "tailscale"):
            continue
        try:
            adopted += await _migrate_addon_route(service, item, route, drop, secrets_get)
        except Exception:  # noqa: BLE001 - the others still move; tried again at the next start
            logger.exception("could not move the route settings of the add-on %s", item.addon_key)
    return adopted


__all__ = [
    "CONTAINER_NO_PROXY",
    "KEY_FILENAME",
    "ComponentState",
    "NetworkRouteRuntime",
    "NetworkRouteService",
    "adopt_settings",
    "clean_text",
    "config_fingerprint",
    "migrate_addon_routes",
    "parse_address",
]


class NetworkRouteRuntime:
    """The network route's background work in the hub's lifespan.

    At start: adopt add-ons' own former route settings (once), apply the
    settings, then every :data:`REFRESH_SECONDS` ask the supervisor for the
    gateway's address (Docker gives a restarted gateway a new one) and put
    add-ons started outside palaia on their route.
    """

    REFRESH_SECONDS = 60.0

    def __init__(
        self,
        service: NetworkRouteService,
        *,
        migrate: Callable[[], Awaitable[int]] | None = None,
    ) -> None:
        self.service = service
        self._migrate = migrate
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="palaia-network-route")

    async def _run(self) -> None:
        try:
            await self.service.settle()
        except Exception:  # noqa: BLE001 - start() tries again
            logger.exception("could not settle the route credentials")
        if self._migrate is not None:
            try:
                await self._migrate()
            except Exception:  # noqa: BLE001 - the route still applies
                logger.exception("could not adopt the add-ons' own route settings")
        try:
            await self.service.start()
        except Exception:  # noqa: BLE001
            logger.exception("could not apply the network route at start")
        while True:
            await asyncio.sleep(self.REFRESH_SECONDS)
            try:
                if self.service.needs_reapply:
                    # A change that did not get through is applied again.
                    await self.service.reapply_if_needed()
                else:
                    await self.service.refresh_gateway()
            except Exception:  # noqa: BLE001
                logger.exception("could not refresh the route gateway's state")
            try:
                await self.service.finish_if_needed()
            except Exception:  # noqa: BLE001
                logger.exception("could not finish storing the route credentials")
            try:
                # Whatever became of the gateway: no add-on goes out another way.
                await self.service.recheck_addons()
            except Exception:  # noqa: BLE001
                logger.exception("could not check the add-ons' network route")

    async def secret_changed(self, name: str) -> None:
        await self.service.secret_changed(name)

    async def aclose(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._task
            self._task = None
        await self.service.close()
        # The hub is shutting down: nothing asks this service any more.
        set_route_provider(None)
