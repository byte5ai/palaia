"""Dynamic gateway mounting (SPEC-210 deliverable #1).

:func:`~palaia_hub.gateway.build.build_gateway` builds the gateway's whole
mountable surface once, at hub-startup time, from a :class:`GatewayConfig`
known in advance. That is fine for the profiles/vaults ``config.yaml``
names before the hub starts, but a vault created later — through the
dashboard wizard's ``POST /api/vaults``, at runtime, while the hub keeps
serving other requests — has nowhere to go: Starlette's own route table
(``app.router.routes``) is built once when :class:`~fastapi.FastAPI` is
constructed, and a mounted :class:`~fastmcp.FastMCP` profile's ASGI lifespan
(its streamable-HTTP session manager) must run for the whole time that
profile is reachable, started before the first request and stopped after
the last — see ``gateway/build.py``'s module docstring for why skipping
that hangs a request rather than erroring.

:class:`DynamicGateway` is the seam that lets a profile be **rebuilt and
swapped** while the hub's own top-level ASGI lifespan keeps running,
without ever touching :class:`~fastapi.FastAPI`'s own (immutable-after-
construction) route list, and without violating anyio's cancel-scope
ownership rule (the concurrency finding this module is built around — see
below):

- The gateway is mounted **once**, at ``/mcp``, as a single
  :class:`starlette.routing.Router` (``self.router`` /
  :attr:`DynamicGateway.asgi_app`) — not as one ``app.mount()`` per profile
  path. Everything below this ``/mcp`` mount is this class's own business.
- Each profile is one entry in ``self.router.routes`` (a
  :class:`~palaia_hub.gateway.mounts.McpMount`, which also answers the
  profile's bare ``/mcp/<profile>`` address). Adding or replacing a profile builds a
  **new list** (``[*kept, new_mount]``) and assigns it to
  ``self.router.routes`` in one statement — never ``.append()``/``.pop()``
  in place. Starlette's own request dispatch (``Router.app``) does
  ``for route in self.routes: ...`` with no ``await`` between reading
  ``self.routes`` and finishing that scan, and this process runs one
  coroutine at a time on asyncio's event loop, so a request that started
  its route scan a microsecond before a swap always sees one fully-formed
  generation of the list — the old one or the new one, never a half-built
  mix. No lock is needed for *readers*; the internal ``asyncio.Lock`` this
  class uses only serializes *writers* (concurrent ``add_vault`` calls)
  against each other.

- **The cancel-scope finding.** A mounted FastMCP app's ASGI lifespan
  (``app.lifespan(app)``, confirmed against the installed fastmcp to
  already be an ``@asynccontextmanager``-wrapped callable — the same one
  :func:`~palaia_hub.gateway.build.build_gateway` hands to
  ``combine_lifespans``) opens an anyio cancel scope/task group *bound to
  the asyncio task that enters it*. Entering it from a short-lived request-
  handling task (e.g. the coroutine running the wizard's ``POST
  /api/vaults`` handler) and only exiting it later from a *different* task
  (the hub's own top-level lifespan, at shutdown) is exactly the mistake
  anyio refuses: the first attempt to actually use the mounted app raises
  ``RuntimeError: Attempted to exit a cancel scope that isn't the current
  task's current cancel scope`` — found empirically while building this
  class; there is no public fastmcp/anyio flag to opt out of it, because
  the rule is correct. The fix is structural: **every mounted generation of
  a profile has its own small owner task** (:class:`_Generation`) that
  enters the lifespan, waits, and exits it — the same task both times.
  :meth:`add_vault` only builds the new FastMCP app/server (plain object
  construction — no anyio scope) in the caller's own task, then starts that
  owner task and awaits its "entered" signal before swapping the route.
- The **old** generation of a rebuilt profile is not torn down at swap time
  either: a request already dispatched to it, or an open streamable-HTTP/SSE
  session against it, keeps running against the old session manager for as
  long as it naturally takes — tearing down a live session out from under
  an in-flight request would be strictly worse. Requests are counted on the
  way through each generation, and a retired generation closes itself the
  moment its last in-flight request finishes (or immediately, when none
  was) — issue #352. The previous design kept every retired generation
  open until :meth:`aclose`, which was fine for the rare human-paced
  rebuild it assumed but not for the rebuild-per-transition an upstream
  flapping in and out of reach causes through
  :class:`~palaia_hub.upstream.monitor.UpstreamHealthMonitor`. What a
  retired generation holds is exactly its FastMCP session-manager task group
  — no vault engine or database handle, those are the caller's — and it is
  held only while a client is still using it.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from fastmcp import FastMCP
from fastmcp.server.auth import TokenVerifier
from fastmcp.server.http import StarletteWithLifespan
from fastmcp.server.middleware import Middleware
from starlette.routing import Router
from starlette.types import ASGIApp, Receive, Scope, Send

from ..agent_rules.service import AgentRulesService
from ..auth.policy import AuthPolicyError, check_gateway_auth_policy
from ..auth.usage import ClientUsageStore
from ..credentials.service import CredentialService
from ..directory.service import DirectoryService
from ..i18n import define_messages
from ..messenger.service import MessengerService
from ..stash.service import StashService
from ..state import Transaction
from ..telegram.service import TelegramService
from ..upstream.models import UpstreamConfig
from ..upstream.service import UpstreamCredentialError, UpstreamService
from .build import (
    GatewayConfigError,
    ToolServers,
    UpstreamMount,
    _build_profile_server,
    _build_vault_servers,
)
from .config import GatewayConfig, ProfileConfig, VaultMountConfig, profile_scopes
from .generations import Generation, ProfileGenerations
from .mounts import McpMount
from .vault_protocol import VaultService

logger = logging.getLogger("palaia_hub.gateway.dynamic")


class _Generation:
    """One mounted build of a profile: its ASGI app plus the task that owns
    that app's lifespan (issue #352).

    The lifespan (FastMCP's streamable-HTTP session manager) is an anyio
    task group and must be exited by the very task that entered it. One
    owner task per generation is what lets a *retired* generation be closed
    on its own: the earlier single exit stack could only unwind everything
    at once, at shutdown, and therefore kept every retired generation alive
    until then. Requests are counted on the way through :meth:`__call__`; a
    retired generation closes itself once the last one has finished.
    """

    def __init__(self, profile_path: str, server: FastMCP, asgi_app: StarletteWithLifespan) -> None:
        self.profile_path = profile_path
        self.server = server
        self._app = asgi_app
        self.in_flight = 0
        self.retired = False
        self.closed = asyncio.Event()
        self._close_requested = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.in_flight += 1
        try:
            await self._app(scope, receive, send)
        finally:
            self.in_flight -= 1
            if self.retired and self.in_flight == 0:
                self._close_requested.set()

    async def start(self) -> None:
        """Enter the lifespan in this generation's own task; raises whatever
        the lifespan's start-up raised, leaving nothing behind."""
        started: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._task = asyncio.create_task(
            self._own_lifespan(started), name=f"palaia-gateway-profile-{self.profile_path}"
        )
        await started

    async def _own_lifespan(self, started: asyncio.Future[None]) -> None:
        try:
            async with self._app.lifespan(self._app):
                started.set_result(None)
                await self._close_requested.wait()
        except asyncio.CancelledError:
            if not started.done():
                started.cancel()
            raise
        except Exception as exc:
            if not started.done():
                started.set_exception(exc)
            else:
                logger.exception(
                    "closing a retired generation of tool set %r failed", self.profile_path
                )
        finally:
            self.closed.set()

    def retire(self) -> None:
        """The route is gone: close as soon as no request is in flight."""
        self.retired = True
        if self.in_flight == 0:
            self._close_requested.set()

    async def close(self) -> None:
        """Close now, in flight or not — gateway shutdown."""
        self.retired = True
        self._close_requested.set()
        if self._task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await self._task


class OAuthProfiles(Protocol):
    """The sign-in server's side of the profiles (issue #971).

    :class:`palaia_hub.oauth.service.AuthorizationServer` implements it. The
    gateway keeps it in step with its own profiles: a profile it creates is
    served, one it deletes withdrawn, and a step that fails puts back what
    was served before. Every method works in memory only.
    """

    def served_profiles(self) -> Any: ...

    def restore_served_profiles(self, served: Any) -> None: ...

    def serve_profile(self, profile: str, scopes: Sequence[str]) -> None: ...

    def withdraw_profile(self, profile: str) -> None: ...

    def grantable_scopes(self) -> dict[str, tuple[str, ...]]: ...


#: Writes ``config.yaml``'s ``gateway:`` section for a new gateway shape,
#: as one part of a change (SPEC-707): the caller that owns the file
#: passes it, so the file changes together with everything else.
PersistGateway = Callable[[Transaction, GatewayConfig], None]


_T = define_messages(
    "gateway_dynamic",
    {
        "en": {
            "vault_mounted": "vault key {key!r} is already mounted at this gateway",
            "prefix_taken": (
                "vault {key!r} would use the tool prefix {prefix!r}, which the connected "
                "external server {server!r} ({name}) already uses. Fix: name the vault "
                "differently, or give that server another namespace."
            ),
            "profile_needs_vaults": (
                "cannot mount tool set {path!r}: vault key(s) {missing} are not mounted at "
                "this gateway. Fix: create the vault first."
            ),
            "profile_exists": (
                "a tool set at path {path!r} already exists. Fix: PATCH it instead, or choose "
                "a different path."
            ),
            "profile_of_agent": (
                "the path {path!r} belongs to a palaia agent. Fix: choose a different path."
            ),
            "profile_not_agents": (
                "a tool set of your own is already called {path!r}; a palaia agent's tool set "
                "never replaces it. Fix: give the agent another name."
            ),
            "profile_needs_servers": (
                "cannot mount tool set {path!r}: no external server is configured under "
                "{missing}. Fix: connect the server first."
            ),
            "no_profile": (
                "there is no tool set at path {path!r}. Fix: create the tool set first, then "
                "connect the external server to it."
            ),
            "identity_vault_unknown": (
                "cannot update vault identity: {key!r} is not mounted at this gateway."
            ),
            "remove_vault_unknown": (
                "cannot remove vault {key!r}: it is not mounted at this gateway."
            ),
        },
        "de": {
            "vault_mounted": (
                "Der Gedächtnis-Schlüssel {key!r} ist an diesem Gateway schon eingebunden."
            ),
            "prefix_taken": (
                "Das Gedächtnis {key!r} würde das Tool-Präfix {prefix!r} nutzen, das der "
                "verbundene externe Server {server!r} ({name}) schon nutzt. Lösung: Nenn das "
                "Gedächtnis anders oder gib dem Server einen anderen Namensraum."
            ),
            "profile_needs_vaults": (
                "Das Tool-Set {path!r} lässt sich nicht einbinden: Die Gedächtnis-Schlüssel "
                "{missing} sind an diesem Gateway nicht eingebunden. Lösung: Leg zuerst das "
                "Gedächtnis an."
            ),
            "profile_exists": (
                "Unter dem Pfad {path!r} gibt es schon ein Tool-Set. Lösung: Ändere es per "
                "PATCH oder wähl einen anderen Pfad."
            ),
            "profile_of_agent": (
                "Der Pfad {path!r} gehört einem palaia-Agenten. Lösung: Wähl einen anderen Pfad."
            ),
            "profile_not_agents": (
                "Ein eigenes Tool-Set heißt schon {path!r}; das Tool-Set eines palaia-Agenten "
                "ersetzt es nie. Lösung: Gib dem Agenten einen anderen Namen."
            ),
            "profile_needs_servers": (
                "Das Tool-Set {path!r} lässt sich nicht einbinden: Unter {missing} ist kein "
                "externer Server eingerichtet. Lösung: Verbinde zuerst den Server."
            ),
            "no_profile": (
                "Unter dem Pfad {path!r} gibt es kein Tool-Set. Lösung: Leg zuerst das Tool-Set "
                "an und verbinde dann den externen Server damit."
            ),
            "identity_vault_unknown": (
                "Die Identität des Gedächtnisses lässt sich nicht ändern: {key!r} ist an "
                "diesem Gateway nicht eingebunden."
            ),
            "remove_vault_unknown": (
                "Das Gedächtnis {key!r} lässt sich nicht entfernen: Es ist an diesem Gateway "
                "nicht eingebunden."
            ),
        },
        "es": {
            "vault_mounted": "La clave de memoria {key!r} ya está montada en este gateway.",
            "prefix_taken": (
                "La memoria {key!r} usaría el prefijo de herramientas {prefix!r}, que el "
                "servidor externo conectado {server!r} ({name}) ya usa. Solución: ponle otro "
                "nombre a la memoria o dale otro espacio de nombres a ese servidor."
            ),
            "profile_needs_vaults": (
                "No se puede montar el conjunto de herramientas {path!r}: las claves de "
                "memoria {missing} no están montadas en este gateway. Solución: crea primero "
                "la memoria."
            ),
            "profile_exists": (
                "Ya existe un conjunto de herramientas en la ruta {path!r}. Solución: "
                "modifícalo con PATCH o elige otra ruta."
            ),
            "profile_of_agent": (
                "La ruta {path!r} pertenece a un agente de palaia. Solución: elige otra ruta."
            ),
            "profile_not_agents": (
                "Ya tienes un conjunto de herramientas propio llamado {path!r}; el conjunto "
                "de herramientas de un agente de palaia nunca "
                "lo sustituye. Solución: dale otro nombre al agente."
            ),
            "profile_needs_servers": (
                "No se puede montar el conjunto de herramientas {path!r}: no hay ningún "
                "servidor externo configurado bajo {missing}. Solución: conecta primero el "
                "servidor."
            ),
            "no_profile": (
                "No hay ningún conjunto de herramientas en la ruta {path!r}. Solución: crea "
                "primero el conjunto de herramientas y conecta después el servidor externo a "
                "él."
            ),
            "identity_vault_unknown": (
                "No se puede cambiar la identidad de la memoria: {key!r} no está montada en "
                "este gateway."
            ),
            "remove_vault_unknown": (
                "No se puede quitar la memoria {key!r}: no está montada en este gateway."
            ),
        },
        "fr": {
            "vault_mounted": "La clé de mémoire {key!r} est déjà montée sur cette passerelle.",
            "prefix_taken": (
                "La mémoire {key!r} utiliserait le préfixe d'outils {prefix!r}, que le serveur "
                "externe connecté {server!r} ({name}) utilise déjà. Solution : donne un autre "
                "nom à la mémoire ou un autre espace de noms à ce serveur."
            ),
            "profile_needs_vaults": (
                "Impossible de monter le jeu d'outils {path!r} : les clés de mémoire {missing} "
                "ne sont pas montées sur cette passerelle. Solution : crée d'abord la mémoire."
            ),
            "profile_exists": (
                "Un jeu d'outils existe déjà au chemin {path!r}. Solution : modifie-le avec "
                "PATCH ou choisis un autre chemin."
            ),
            "profile_of_agent": (
                "Le chemin {path!r} appartient à un agent palaia. Solution : choisis un autre "
                "chemin."
            ),
            "profile_not_agents": (
                "Un jeu d'outils à toi s'appelle déjà {path!r} ; le jeu d'outils d'un agent "
                "palaia ne le remplace "
                "jamais. Solution : donne un autre nom à l'agent."
            ),
            "profile_needs_servers": (
                "Impossible de monter le jeu d'outils {path!r} : aucun serveur externe n'est "
                "configuré sous {missing}. Solution : connecte d'abord le serveur."
            ),
            "no_profile": (
                "Aucun jeu d'outils au chemin {path!r}. Solution : crée d'abord le jeu "
                "d'outils, puis connecte-lui le serveur externe."
            ),
            "identity_vault_unknown": (
                "Impossible de modifier l'identité de la mémoire : {key!r} n'est pas montée "
                "sur cette passerelle."
            ),
            "remove_vault_unknown": (
                "Impossible de retirer la mémoire {key!r} : elle n'est pas montée sur cette "
                "passerelle."
            ),
        },
        "it": {
            "vault_mounted": "La chiave di memoria {key!r} è già montata su questo gateway.",
            "prefix_taken": (
                "La memoria {key!r} userebbe il prefisso degli strumenti {prefix!r}, che il "
                "server esterno collegato {server!r} ({name}) usa già. Soluzione: dai un altro "
                "nome alla memoria o un altro spazio dei nomi a quel server."
            ),
            "profile_needs_vaults": (
                "Impossibile montare il set di strumenti {path!r}: le chiavi di memoria "
                "{missing} non sono montate su questo gateway. Soluzione: crea prima la "
                "memoria."
            ),
            "profile_exists": (
                "Esiste già un set di strumenti al percorso {path!r}. Soluzione: modificalo "
                "con PATCH oppure scegli un altro percorso."
            ),
            "profile_of_agent": (
                "Il percorso {path!r} appartiene a un agente palaia. Soluzione: scegli un altro "
                "percorso."
            ),
            "profile_not_agents": (
                "Un tuo set di strumenti si chiama già {path!r}; il set di strumenti di un "
                "agente palaia non lo sostituisce mai. Soluzione: dai un altro nome "
                "all'agente."
            ),
            "profile_needs_servers": (
                "Impossibile montare il set di strumenti {path!r}: nessun server esterno è "
                "configurato con {missing}. Soluzione: collega prima il server."
            ),
            "no_profile": (
                "Nessun set di strumenti al percorso {path!r}. Soluzione: crea prima il set di "
                "strumenti, poi collegagli il server esterno."
            ),
            "identity_vault_unknown": (
                "Impossibile modificare l'identità della memoria: {key!r} non è montata su "
                "questo gateway."
            ),
            "remove_vault_unknown": (
                "Impossibile rimuovere la memoria {key!r}: non è montata su questo gateway."
            ),
        },
    },
)


class ProfileExistsError(GatewayConfigError):
    """A profile is created at a path that has one already (#991)."""


@dataclass
class _Prepared:
    """A profile's new build, started but not yet serving (SPEC-707)."""

    profile: ProfileConfig
    server: FastMCP
    generation: _Generation


@dataclass
class _Plan:
    """The gateway shape a change builds against, before it is taken."""

    config: GatewayConfig
    verifiers: dict[str, TokenVerifier]
    vault_servers: dict[str, FastMCP] = field(default_factory=dict)
    vault_services: dict[str, VaultService] = field(default_factory=dict)


class DynamicGateway:
    """The gateway's mountable surface, rebuildable after the hub has started.

    Args:
        config: the gateway shape known at construction time (may be
            empty — a hub with no vaults yet still starts).
        vault_services: backing service per vault in ``config.vaults``.
        mode: the hub's operating mode (``HubConfig.mode``) — checked
            against every profile, at :meth:`start` and again at every
            :meth:`add_vault`, the same way
            :func:`~palaia_hub.auth.policy.check_gateway_auth_policy`
            already checks a static :class:`~.build.GatewayASGI` (SPEC-108):
            a profile added at runtime in ``cloud``/``open`` mode still
            needs a token verifier, exactly like one named in
            ``config.yaml`` at startup does.
        token_verifiers: optional per-profile-path verifier, same contract
            as :func:`~.build.build_gateway`.
        auth_provider_factory: SPEC-504 first-run funnel audit fix. Given,
            :meth:`add_vault` calls it for any profile path it is about to
            mount for the first time and no verifier already covers (a
            brand-new path — the common "hub had zero vaults, wizard just
            created the first one" case ``token_verifiers`` above cannot
            cover, because that path did not exist yet when this gateway
            was constructed). Its result, when not ``None``, is cached into
            ``self._token_verifiers`` exactly like an entry that had been
            in the constructor's own ``token_verifiers`` all along — every
            later rebuild of that path reuses the same verifier, never
            calls the factory again. Omitted, a genuinely new path mounts
            with whatever ``token_verifiers`` already had for it (``None``
            if nothing did) — the pre-SPEC-504 behavior, which is how a
            hub with no auth configured at all (``auth_enabled: false``)
            is meant to keep working: the factory itself is what decides
            "nothing to verify with" versus "a verifier exists", not this
            class.
        profile_middleware: optional per-profile-path fastmcp middleware,
            same contract as :func:`~.build.build_gateway` — re-applied on
            every rebuild of that profile (SPEC-206: the curator profile's
            policy must survive a vault being added at runtime).
        stash_service: the hub-wide stash (SPEC-202), mounted into any
            profile whose ``stash`` flag is set (SPEC-301) — same contract
            as :func:`~.build.build_gateway`.
        directory_service: the hub-wide session directory (SPEC-402),
            mounted into any profile whose ``directory`` flag is set — same
            "flag ahead of the service" contract as ``stash_service``.
        messenger_service: the hub-wide messenger (SPEC-403), mounted into
            any profile whose ``messenger`` flag is set — same contract
            again, and never onto the curator profile (refused by
            ``ProfileConfig`` and again at mount time).
        telegram_service: the hub-wide Telegram connector (issue #411),
            mounted into any profile whose ``telegram`` flag is set — same
            contract as :func:`~.build.build_gateway`, and never onto the
            curator. Kept here rather than passed per rebuild, which is what
            makes a profile rebuilt at runtime (a vault added, an upstream
            connected, a profile edited) come back with its Telegram tools
            instead of silently without them (issue #439).
        upstream_service: the external-server registry (SPEC-302). Given,
            a profile's ``upstreams`` entries are mounted **only while the
            upstream's last probe said it was reachable** — a down or
            switched-off server contributes no tools and, crucially, no
            wait: nothing in a profile build or a ``tools/list`` reaches
            for an unreachable endpoint. :meth:`start` deliberately does
            **not** probe (SPEC-302 deliverable #4: "the mount must not
            block hub startup"), so a freshly started hub mounts no
            upstream at all until
            :class:`palaia_hub.upstream.monitor.UpstreamHealthMonitor`'s
            first pass reports one up and calls
            :meth:`refresh_upstreams`.
    """

    def __init__(
        self,
        config: GatewayConfig,
        vault_services: Mapping[str, VaultService],
        *,
        mode: str = "locked",
        token_verifiers: Mapping[str, TokenVerifier] | None = None,
        auth_provider_factory: Callable[[str], TokenVerifier | None] | None = None,
        profile_middleware: Mapping[str, Sequence[Middleware]] | None = None,
        stash_service: StashService | None = None,
        upstream_service: UpstreamService | None = None,
        directory_service: DirectoryService | None = None,
        messenger_service: MessengerService | None = None,
        telegram_service: TelegramService | None = None,
        client_usage: ClientUsageStore | None = None,
        admin_server: FastMCP | None = None,
        credential_service: CredentialService | None = None,
        agent_rules_service: AgentRulesService | None = None,
        profile_generations: ProfileGenerations | None = None,
        oauth_profiles: OAuthProfiles | None = None,
        state_root: Path | None = None,
    ) -> None:
        self._config = config
        #: SPEC-707: the hub home, where a change's journal is kept; ``None``
        #: keeps changes in memory only (tests without a home).
        self._state_root = (
            state_root
            if state_root is not None
            else (profile_generations.home if profile_generations is not None else None)
        )
        #: Issue #971: the sign-in server, kept in step with the profiles
        #: this gateway adds and removes. ``None`` when sign-in is off.
        self._oauth_profiles = oauth_profiles
        #: SPEC-705: which generation of each profile path is current. In
        #: memory when the caller keeps none (tests); the hub keeps it in its
        #: home. The profiles ``config.yaml`` names now are adopted: one
        #: that is new there is a new connection, one gone from it ended.
        self._profile_generations = profile_generations or ProfileGenerations(None)
        #: The paths whose generation ended at this start (removed from
        #: ``config.yaml``), for the hub to revoke what was issued to them.
        self.ended_at_start: list[str] = self._profile_generations.adopt(
            p.path for p in config.profiles
        )
        self._upstream_service = upstream_service
        self._vault_services: dict[str, VaultService] = dict(vault_services)
        self._vault_servers: dict[str, FastMCP] = _build_vault_servers(config, self._vault_services)
        self._mode = mode
        self._token_verifiers: dict[str, TokenVerifier] = dict(token_verifiers or {})
        self._auth_provider_factory = auth_provider_factory
        self._profile_middleware: dict[str, Sequence[Middleware]] = dict(profile_middleware or {})
        #: SPEC-704: the profiles palaia agents own (:meth:`mark_agent_profile`).
        self._agent_profiles: set[str] = set()
        #: The stash, directory, messenger and Telegram tool servers, built
        #: once and mounted into every rebuild (issue #850: a rebuild must
        #: not hand FastMCP new tool functions — see ``ToolServers``).
        self._tool_servers = ToolServers(
            stash_service=stash_service,
            directory_service=directory_service,
            messenger_service=messenger_service,
            telegram_service=telegram_service,
            credential_service=credential_service,
            agent_rules_service=agent_rules_service,
        )
        #: Issue #524: memory lookups/saves per client, counted on every
        #: profile this gateway builds (and rebuilds).
        self._client_usage = client_usage
        #: SPEC-703: the admin tools, mounted into every profile built here.
        self._admin_server = admin_server
        # No `redirect_slashes`: every profile is an `McpMount`, which answers
        # its bare address itself (issue #705), so a slash redirect could only
        # ever bounce an unregistered path to another 404. Below `/mcp` a
        # request either reaches a profile or gets a 404, never a 307.
        self.router = Router(routes=[], redirect_slashes=False)
        self._profile_servers: dict[str, FastMCP] = {}
        self._lock = asyncio.Lock()
        # See the class docstring's "cancel-scope finding": every lifespan
        # is entered and exited by its own generation's owner task, never
        # directly in the caller's own task.
        self._generations: dict[str, _Generation] = {}
        #: Generations swapped out or unmounted while a request was still in
        #: flight against them; each closes itself when idle (issue #352).
        self._retired: set[_Generation] = set()

    def mark_agent_profile(self, path: str, owned: bool) -> None:
        """Say whether profile ``path`` belongs to a palaia agent (SPEC-704).

        Ownership is what the agent service registered, never the path's
        spelling: a person's own profile that happens to be called
        ``palaia-agent-…`` stays theirs (saved to ``config.yaml``, editable,
        with the admin tools where its token allows them).
        """
        if owned:
            self._agent_profiles.add(path)
        else:
            self._agent_profiles.discard(path)

    def is_agent_profile(self, path: str) -> bool:
        """Whether ``path`` is a palaia agent's own profile (SPEC-704)."""
        return path in self._agent_profiles

    def set_profile_middleware(self, path: str, middleware: Sequence[Middleware]) -> None:
        """Attach ``middleware`` to every future build of profile ``path``.

        SPEC-704: a palaia agent's profile carries its run guard. Set before
        the profile is first mounted (:meth:`upsert_profile`), so no build of
        it is ever served without the guard.
        """
        if middleware:
            self._profile_middleware[path] = list(middleware)
        else:
            self._profile_middleware.pop(path, None)

    def use_state_root(self, home: Path) -> None:
        """Keep change journals in ``home`` when no home was given (the
        profile editor writes ``config.yaml`` there, SPEC-707)."""
        if self._state_root is None:
            self._state_root = home

    @property
    def asgi_app(self) -> ASGIApp:
        """The single ASGI app to mount once, at a fixed parent path (``/mcp``)."""
        return self.router

    @property
    def profile_servers(self) -> Mapping[str, FastMCP]:
        """Snapshot of every currently-mounted profile's :class:`FastMCP` server."""
        return dict(self._profile_servers)

    @property
    def vault_services(self) -> Mapping[str, VaultService]:
        """The memories served right now; another mapping after each change."""
        return self._vault_services

    @property
    def config(self) -> GatewayConfig:
        """The gateway's current shape — a snapshot, safe to read from
        anywhere (SPEC-301's ``GET /api/gateway/profiles`` reads this)."""
        return self._config

    async def start(self) -> None:
        """Mount every configured profile."""
        async with self._lock:
            for profile in self._config.profiles:
                await self._request_mount(profile)
        check_gateway_auth_policy(self._mode, self._profile_servers)

    async def add_vault(
        self,
        vault: VaultMountConfig,
        service: VaultService,
        *,
        profile_paths: list[str],
        persist: PersistGateway | None = None,
    ) -> None:
        """Register a new vault and rebuild-and-swap every profile that mounts it.

        ``profile_paths`` names the profile(s) the new vault should be
        reachable under — an existing profile gets the vault key appended
        to its ``vaults`` list (rebuilt from scratch with the new set); a
        profile path not yet in the config becomes a brand-new one-vault
        profile. Either way, only the named profiles are rebuilt — every
        other already-mounted profile is untouched.

        SPEC-707 (#1004): every new build is prepared first while the old
        ones keep serving; only when all of them started, and the
        generation record (and ``config.yaml``, with ``persist``) is
        committed, do they switch together. Any failure or cancellation
        before that leaves every endpoint, the sign-in server and the
        record exactly as they were.
        """
        async with self._lock:
            if vault.key in self._vault_services:
                raise GatewayConfigError(_T.later("vault_mounted", key=vault.key))
            # SPEC-302 deliverable #5, the other direction: a *vault* created
            # at runtime must not silently shadow an already-connected
            # external server's tool prefix either. `model_copy` below does
            # not re-run GatewayConfig's validators, so the check is explicit.
            clashing = [u for u in self._config.upstreams if u.mount_namespace == vault.namespace]
            if clashing:
                raise GatewayConfigError(
                    _T.later(
                        "prefix_taken",
                        key=vault.key,
                        prefix=vault.namespace,
                        server=clashing[0].key,
                        name=clashing[0].display_name,
                    )
                )
            # SPEC-504 first-run funnel audit fix: a profile path never
            # mounted before has no verifier yet; ask the factory once per
            # path, so it is not mounted unauthenticated (see the class doc).
            verifiers = dict(self._token_verifiers)
            if self._auth_provider_factory is not None:
                for path in profile_paths:
                    if path not in verifiers:
                        verifier = self._auth_provider_factory(path)
                        if verifier is not None:
                            verifiers[path] = verifier
            # Issue #315: refuse *before* anything changes.
            self._refuse_unauthenticated(profile_paths, verifiers)
            previous_by_path = {p.path: p for p in self._config.profiles}
            profiles_by_path = dict(previous_by_path)
            for path in profile_paths:
                existing = profiles_by_path.get(path)
                profiles_by_path[path] = (
                    ProfileConfig(path=path, vaults=[vault.key])
                    if existing is None
                    else existing.model_copy(update={"vaults": [*existing.vaults, vault.key]})
                )
            plan = _Plan(
                config=self._config.model_copy(
                    update={
                        "vaults": [*self._config.vaults, vault],
                        "profiles": list(profiles_by_path.values()),
                    }
                ),
                verifiers=verifiers,
                vault_servers={
                    **self._vault_servers,
                    vault.key: _build_vault_servers(
                        GatewayConfig(vaults=[vault]), {vault.key: service}
                    )[vault.key],
                },
                vault_services={**self._vault_services, vault.key: service},
            )
            with Transaction(self._state_root, f"add the memory {vault.key!r}") as tx:
                for path in profile_paths:
                    if path not in previous_by_path:
                        # SPEC-705: a profile this creates is a new connection.
                        self._profile_generations.begin(path, tx)
                if persist is not None:
                    persist(tx, plan.config)
                prepared = await self._prepare_all(
                    [profiles_by_path[path] for path in profile_paths], plan, tx
                )
                tx.on_commit(lambda: self._take(plan, prepared))
        check_gateway_auth_policy(self._mode, self._profile_servers)

    async def _prepare_all(
        self, profiles: Sequence[ProfileConfig], plan: _Plan, tx: Transaction
    ) -> list[_Prepared]:
        """Build and start every profile of a change without serving any.

        A failure or a cancellation part-way closes the builds made so far;
        a later rollback of ``tx`` closes them all.
        """
        prepared: list[_Prepared] = []

        def discard() -> None:
            for item in prepared:
                self._discard(item)

        tx.on_rollback(discard)
        for profile in profiles:
            prepared.append(await self._prepare_mount(profile, plan))
        return prepared

    def _take(
        self, plan: _Plan, prepared: Sequence[_Prepared], *, gone: Sequence[str] = ()
    ) -> None:
        """Commit a change in memory: the new shape, the sign-in server's
        profiles and scopes, and every endpoint switched together."""
        self._config = plan.config
        self._token_verifiers = plan.verifiers
        if plan.vault_servers:
            self._vault_servers = plan.vault_servers
        if plan.vault_services:
            self._vault_services = plan.vault_services
        for path in gone:
            if self._oauth_profiles is not None:
                self._oauth_profiles.withdraw_profile(path)
            self._unmount(path)
        for item in prepared:
            self._oauth_serve(item.profile)
            self._switch(item)

    def _oauth_serve(self, profile: ProfileConfig) -> None:
        """The sign-in server issues tokens for ``profile`` as it is now.

        Its ceiling is what the profile carries now, plus the memory scopes
        config.yaml reserved for memories not created yet (#273) — nothing
        it carried before and no longer does (#1001).
        """
        if self._oauth_profiles is None or self.is_agent_profile(profile.path):
            # SPEC-704: an agent's profile is reached only with the
            # short-lived token of one of its runs; no app signs in to it.
            return
        mounted = {v.key for v in self._config.vaults}
        before = self._oauth_profiles.grantable_scopes().get(profile.path, ())
        reserved = [
            scope
            for scope in before
            if scope.startswith("vault:") and scope.split(":")[1] not in mounted
        ]
        self._oauth_profiles.serve_profile(profile.path, [*profile_scopes(profile), *reserved])

    async def refresh_upstreams(self, keys: Sequence[str] | None = None) -> list[str]:
        """Rebuild every profile that mounts one of ``keys`` (SPEC-302).

        Called whenever an external server's *mountability* changed — it
        came up, went down, was switched off, had its renames edited, or was
        just added. ``None`` refreshes every profile that mounts any
        upstream at all.

        Returns the profile paths that were actually rebuilt, so a caller
        can log or report it. A profile that mounts no affected upstream is
        left completely alone (no rebuild, no retired session manager).
        """
        async with self._lock:
            affected = [
                profile
                for profile in self._config.profiles
                if profile.upstreams
                and (keys is None or any(key in profile.upstreams for key in keys))
            ]
            for profile in affected:
                await self._request_mount(profile)
        return [profile.path for profile in affected]

    async def upsert_profile(
        self,
        path: str,
        vault_keys: Sequence[str],
        *,
        label: str | None = None,
        stash: bool = False,
        directory: bool = False,
        messenger: bool = False,
        telegram: bool = False,
        hidden_tools: Sequence[str] = (),
        semantic_routing: bool = False,
        upstreams: Sequence[str] | None = None,
        auth: TokenVerifier | None = None,
        persist: PersistGateway | None = None,
        create: bool = False,
        agent_middleware: Sequence[Middleware] | None = None,
    ) -> None:
        """Create a new profile, or fully replace an existing one's shape.

        The runtime profile-editor's create/edit operations (SPEC-301
        deliverable #2) — unlike :meth:`add_vault` (adds one vault to
        already-relevant profiles), this replaces the *whole* vault set,
        label and stash flag for one profile path. ``path`` itself is never
        edited this way (see :class:`~.config.ProfileConfig`'s docstring
        for why) — a caller wanting a new URL creates a new profile.

        Args:
            path: the profile to create, or the existing one to rebuild.
            vault_keys: every vault this profile should mount, replacing
                whatever it mounted before (an edit that only adds one
                vault to an existing list must pass the whole new list).
            label: the display name; ``None`` clears it back to "use the
                path".
            stash: whether this profile also carries the stash tool family.
            directory: whether this profile also carries the session
                directory tool family (SPEC-402).
            messenger: whether this profile also carries the messenger tool
                family (SPEC-403). Never valid on the curator profile.
            telegram: whether this profile also carries the Telegram tool
                family (issue #411). Never valid on the curator profile.
                Same "whole shape" contract as every flag here: a caller
                that means "keep it" passes the current value — see
                :meth:`set_profile_upstreams` and the profile editor's
                ``PATCH`` for the two that do (issue #439).
            hidden_tools: final (post-namespace) tool names this profile
                should hide (SPEC-305 deliverable #3) — replaces whatever
                it hid before, same "whole list, not a delta" contract as
                ``vault_keys``.
            semantic_routing: whether this profile should expose
                ``find_tool``/``invoke_tool`` instead of its full surface
                (SPEC-305 deliverable #4).
            upstreams: every external server (SPEC-302) this profile should
                mount, by key — replacing whatever it mounted before, the
                same whole-list contract ``vault_keys`` follows. ``None``
                keeps an existing profile's list untouched (and means "none"
                for a brand-new one), so a caller editing only the vault
                list never silently unmounts a connected server.
            auth: the verifier this path should use for every future
                rebuild, recorded into ``self._token_verifiers``. Pass this
                for a genuinely new path if the hub's mode requires auth
                (:func:`~palaia_hub.auth.policy.check_gateway_auth_policy`
                refuses an unauthenticated profile in cloud/open, same as
                at startup). ``None`` leaves an existing path's verifier
                untouched — the normal case for editing only the vault
                list of an already-authenticated profile.
            persist: writes ``config.yaml`` as part of the same change.
            create: refuse with :class:`ProfileExistsError` if ``path``
                has a profile already (decided under the change's lock).
            agent_middleware: given, the profile is a palaia agent's
                (SPEC-704), built with this middleware and without the
                admin tools. Who owns ``path`` is decided under the
                change's lock: an agent never takes a person's profile, a
                person's new profile never takes an agent's path (#1090).

        Raises:
            GatewayConfigError: a vault key in ``vault_keys`` is not
                mounted at this gateway at all (create the vault first).
            palaia_hub.auth.policy.AuthPolicyError: the resulting profile
                would be unauthenticated in cloud/open mode.
        """
        async with self._lock:
            missing = [k for k in vault_keys if k not in self._vault_services]
            if missing:
                raise GatewayConfigError(
                    _T.later("profile_needs_vaults", path=path, missing=missing)
                )
            profiles_by_path = {p.path: p for p in self._config.profiles}
            if create and path in profiles_by_path:
                # #991: checked under the lock the whole change holds, so two
                # creations of one path cannot both pass it.
                raise ProfileExistsError(_T.later("profile_exists", path=path))
            owned_by_agent = path in self._agent_profiles
            if create and owned_by_agent:
                raise ProfileExistsError(_T.later("profile_of_agent", path=path))
            if agent_middleware is not None and path in profiles_by_path and not owned_by_agent:
                raise ProfileExistsError(_T.later("profile_not_agents", path=path))
            verifiers = dict(self._token_verifiers)
            if auth is not None:
                verifiers[path] = auth
            # Issue #315: refuse *before* anything changes.
            self._refuse_unauthenticated([path], verifiers)
            if upstreams is None:
                previous = profiles_by_path.get(path)
                resolved_upstreams = list(previous.upstreams) if previous is not None else []
            else:
                resolved_upstreams = list(upstreams)
            unknown_upstreams = [
                key
                for key in resolved_upstreams
                if key not in {u.key for u in self._config.upstreams}
            ]
            if unknown_upstreams:
                raise GatewayConfigError(
                    _T.later("profile_needs_servers", path=path, missing=unknown_upstreams)
                )
            is_new = path not in profiles_by_path
            new_profile = ProfileConfig(
                path=path,
                label=label,
                vaults=list(vault_keys),
                stash=stash,
                directory=directory,
                messenger=messenger,
                telegram=telegram,
                hidden_tools=list(hidden_tools),
                semantic_routing=semantic_routing,
                upstreams=resolved_upstreams,
            )
            profiles_by_path[path] = new_profile
            plan = _Plan(
                config=self._config.model_copy(
                    update={"profiles": list(profiles_by_path.values())}
                ),
                verifiers=verifiers,
            )
            # SPEC-707 (#991, #1002): the generation, config.yaml, the mount
            # and the sign-in server's rights are one change. The new build
            # is prepared while the old one serves; it switches, and the
            # rights change, only once the files are committed. A failure
            # or cancellation before leaves everything as it was.
            if agent_middleware is not None:
                # Marked before the first build, so it never carries the
                # admin tools and never runs without its guard.
                self._agent_profiles.add(path)
                self._profile_middleware[path] = list(agent_middleware)
            try:
                await self._commit_profile(path, new_profile, plan, persist, is_new=is_new)
            except BaseException:
                if agent_middleware is not None and not owned_by_agent:
                    self._agent_profiles.discard(path)
                    self._profile_middleware.pop(path, None)
                raise
        check_gateway_auth_policy(self._mode, self._profile_servers)

    async def _commit_profile(
        self,
        path: str,
        new_profile: ProfileConfig,
        plan: _Plan,
        persist: PersistGateway | None,
        *,
        is_new: bool,
    ) -> None:
        """The one change of :meth:`upsert_profile`. Caller holds ``self._lock``."""
        with Transaction(self._state_root, f"save the AI-app connection {path!r}") as tx:
            if is_new:
                # A new connection, even under a path used before:
                # nothing issued or granted to an earlier one reaches it.
                self._profile_generations.begin(path, tx)
            if persist is not None:
                persist(tx, plan.config)
            prepared = await self._prepare_all([new_profile], plan, tx)
            tx.on_commit(lambda: self._take(plan, prepared))

    async def set_profile_upstreams(self, path: str, upstreams: Sequence[str]) -> None:
        """Replace one existing profile's ``upstreams`` and nothing else.

        The external-server REST surface and the marketplace install flow
        used to rebuild the whole profile through :meth:`upsert_profile`
        with only the fields they happened to know about, silently resetting
        ``hidden_tools``, ``messenger``, ``directory`` and
        ``semantic_routing`` to their defaults — live and, via the
        settings snapshot, in ``config.yaml`` (issue #324). This carries
        every other field of the current profile through unchanged —
        ``telegram`` included, which the first version of this method missed
        the same way (issue #439).

        Raises:
            GatewayConfigError: no profile is mounted at ``path``.
        """
        current = next((p for p in self._config.profiles if p.path == path), None)
        if current is None:
            raise GatewayConfigError(_T.later("no_profile", path=path))
        await self.upsert_profile(
            path,
            list(current.vaults),
            label=current.label,
            stash=current.stash,
            directory=current.directory,
            messenger=current.messenger,
            telegram=current.telegram,
            hidden_tools=list(current.hidden_tools),
            semantic_routing=current.semantic_routing,
            upstreams=list(upstreams),
        )

    def verifies(self, path: str) -> bool:
        """Whether the profile at ``path`` exists and checks its callers' access tokens.

        SPEC-705: a credential is granted only to a profile that does — its
        tools call as the profile, so the profile must know who is calling.
        """
        return self._configured(path) and path in self._token_verifiers

    def generation(self, path: str) -> Generation | None:
        """The current generation of the profile at ``path``.

        ``None`` if there is no profile there, or when the generation record
        is damaged (every connection is closed then).
        """
        if not self._configured(path):
            return None
        return self._profile_generations.current(path)

    @property
    def generations_problem(self) -> str | None:
        """Why every connection is closed, ``None`` when none is."""
        return self._profile_generations.problem

    def ended_generations(self) -> list[str]:
        """Every path whose generation ended (deleted, or gone from ``config.yaml``)."""
        return self._profile_generations.ended()

    def history_of(self, path: str) -> str:
        """What the generation record says of ``path`` (#988): ``current``,
        ``ended``, ``none`` (never a profile) or ``locked`` (damaged)."""
        if self._profile_generations.problem is not None:
            return "locked"
        if self.generation(path) is not None:
            return "current"
        return "ended" if path in self._profile_generations.ended() else "none"

    def generation_id(self, path: str) -> str | None:
        """:meth:`generation`'s id: what a credential grant to ``path`` is bound to."""
        generation = self.generation(path)
        return generation.id if generation is not None else None

    def _configured(self, path: str) -> bool:
        return any(p.path == path for p in self._config.profiles)

    async def rebuild_profiles(self, paths: Iterable[str]) -> None:
        """Rebuild existing profiles whose tool set changed outside their config.

        SPEC-705: granting a credential to an AI-app connection (or taking
        the last grant away) adds or removes its credential tools; the
        profile's own configuration is unchanged. Unknown paths are skipped.
        """
        async with self._lock:
            by_path = {p.path: p for p in self._config.profiles}
            for path in sorted(set(paths)):
                profile = by_path.get(path)
                if profile is not None:
                    await self._request_mount(profile)

    async def update_vault_identity(self, vault: VaultMountConfig) -> None:
        """Replace one already-mounted vault's identity (SPEC-305
        deliverable #1's inline rename): its display ``name``, ``purpose``,
        and/or ``tool_renames``, rebuilding that vault's own tool server
        plus every profile that mounts it — live, no restart.

        ``vault.key`` must already be mounted at this gateway (created via
        :meth:`add_vault` — this method only ever changes an existing
        vault's *identity*, never its key or backing service).

        Raises:
            GatewayConfigError: ``vault.key`` is not mounted at this gateway.
        """
        async with self._lock:
            if vault.key not in self._vault_services:
                raise GatewayConfigError(_T.later("identity_vault_unknown", key=vault.key))
            self._config = self._config.model_copy(
                update={"vaults": [vault if v.key == vault.key else v for v in self._config.vaults]}
            )
            self._vault_servers[vault.key] = _build_vault_servers(
                GatewayConfig(vaults=[vault]), {vault.key: self._vault_services[vault.key]}
            )[vault.key]

            affected = [p for p in self._config.profiles if vault.key in p.vaults]
            for profile in affected:
                await self._request_mount(profile)
        check_gateway_auth_policy(self._mode, self._profile_servers)

    async def remove_vault(self, key: str) -> list[str]:
        """Unmount one vault's tool family from every profile, live (issue #168).

        The runtime counterpart of :meth:`add_vault`, used when an ephemeral
        vault is closed: the vault leaves the config and its tool server is
        dropped, and every profile that mounted it is rebuilt without it —
        a profile left with no vault stays mounted (its other tools, and its
        clients' connections, keep working). Returns the rebuilt profile
        paths.

        Raises:
            GatewayConfigError: ``key`` is not mounted at this gateway.
        """
        async with self._lock:
            if key not in self._vault_services:
                raise GatewayConfigError(_T.later("remove_vault_unknown", key=key))
            affected: list[ProfileConfig] = []
            profiles: list[ProfileConfig] = []
            for profile in self._config.profiles:
                if key in profile.vaults:
                    profile = profile.model_copy(
                        update={"vaults": [v for v in profile.vaults if v != key]}
                    )
                    affected.append(profile)
                profiles.append(profile)
            self._config = self._config.model_copy(
                update={
                    "vaults": [v for v in self._config.vaults if v.key != key],
                    "profiles": profiles,
                }
            )
            self._vault_services.pop(key, None)
            self._vault_servers.pop(key, None)
            for profile in affected:
                await self._request_mount(profile)
        check_gateway_auth_policy(self._mode, self._profile_servers)
        return [p.path for p in affected]

    async def remove_profile(self, path: str, *, persist: PersistGateway | None = None) -> None:
        """Unmount ``path`` (SPEC-301's ``DELETE /api/gateway/profiles/{path}``).

        SPEC-705/707 (#992): ending the profile's generation, removing it
        from ``config.yaml`` (with ``persist``) and taking it off the
        sign-in server and the router are one change: the files commit
        together, and only then does anything in memory change. Cut off
        before the commit — an error, a cancellation, a process end — the
        profile stays exactly as it was, with its generation, so nothing
        issued to it is lost and no new connection takes its place. Its
        credential grants are forgotten with :meth:`forget_profile_grants`
        once the deletion is saved.

        Raises:
            KeyError: no profile named ``path`` is currently mounted.
            OSError: a file could not be written; nothing changed.
        """
        async with self._lock:
            profile = next((p for p in self._config.profiles if p.path == path), None)
            if profile is None:
                raise KeyError(f"no tool set {path!r} mounted at this gateway")
            verifiers = {k: v for k, v in self._token_verifiers.items() if k != path}
            plan = _Plan(
                config=self._config.model_copy(
                    update={"profiles": [p for p in self._config.profiles if p.path != path]}
                ),
                verifiers=verifiers,
            )
            with Transaction(self._state_root, f"delete the AI-app connection {path!r}") as tx:
                self._profile_generations.end(path, tx)
                if persist is not None:
                    persist(tx, plan.config)
                tx.on_commit(lambda: self._take(plan, [], gone=[path]))
            # Gone for good: the path is nobody's agent profile any more,
            # decided under the same lock as a new profile at it (#1090).
            self._agent_profiles.discard(path)
            self._profile_middleware.pop(path, None)

    def forget_profile_grants(self, path: str) -> None:
        """Drop the credential grants to the deleted profile at ``path``."""
        self._tool_servers.forget_profile(path)

    async def register_upstream(self, upstream: UpstreamConfig) -> None:
        """Add or replace an external server in this gateway's own config.

        Only the *registry* changes here — no profile mounts it until a
        caller names it in :meth:`upsert_profile`'s ``upstreams``. The
        replacement is validated by :class:`~.config.GatewayConfig` itself,
        so a namespace that collides with a vault or another upstream is
        refused here rather than at mount time (SPEC-302 deliverable #5).
        """
        async with self._lock:
            others = [u for u in self._config.upstreams if u.key != upstream.key]
            # A fresh `GatewayConfig(...)` rather than `model_copy(update=...)`:
            # only the constructor re-runs the model validators, which is
            # where the namespace-conflict refusal lives.
            self._config = GatewayConfig(
                vaults=list(self._config.vaults),
                profiles=list(self._config.profiles),
                upstreams=[*others, upstream],
            )

    async def check_upstream(self, upstream: UpstreamConfig) -> None:
        """Raise what :meth:`register_upstream` would raise, without
        registering anything.

        An install checks this before it starts a container, so a
        namespace clash is refused before any add-on is touched (#807).
        """
        async with self._lock:
            others = [u for u in self._config.upstreams if u.key != upstream.key]
            GatewayConfig(
                vaults=list(self._config.vaults),
                profiles=list(self._config.profiles),
                upstreams=[*others, upstream],
            )

    async def remove_upstream(self, key: str) -> list[str]:
        """Drop an external server and rebuild every profile that mounted it.

        Returns the profile paths rebuilt. Raises :class:`KeyError` when no
        such upstream is configured.
        """
        async with self._lock:
            if key not in {u.key for u in self._config.upstreams}:
                raise KeyError(f"no external server configured under {key!r}")
            profiles = [
                profile.model_copy(update={"upstreams": [k for k in profile.upstreams if k != key]})
                if key in profile.upstreams
                else profile
                for profile in self._config.profiles
            ]
            affected = [
                profile.path
                for profile, before in zip(profiles, self._config.profiles, strict=True)
                if profile.upstreams != before.upstreams
            ]
            self._config = GatewayConfig(
                vaults=list(self._config.vaults),
                profiles=profiles,
                upstreams=[u for u in self._config.upstreams if u.key != key],
            )
            for profile in profiles:
                if profile.path in affected:
                    await self._request_mount(profile)
        return affected

    async def _upstream_mounts_for(self, profile: ProfileConfig) -> dict[str, UpstreamMount]:
        """The subset of ``profile.upstreams`` that is actually mountable now.

        An upstream is mounted only when it is enabled *and* its last probe
        found it reachable — see the class docstring's ``upstream_service``
        note for why an unreachable one is left out entirely rather than
        mounted and allowed to time out on every ``tools/list``.
        """
        service = self._upstream_service
        if service is None or not profile.upstreams:
            return {}
        mounts: dict[str, UpstreamMount] = {}
        for key in profile.upstreams:
            config = service.configs.get(key)
            if config is None or not config.enabled or not service.is_up(key):
                continue
            try:
                proxy = await service.proxy_for(key)
            except UpstreamCredentialError as exc:
                logger.warning(
                    "not mounting external server %r on tool set %r: %s",
                    key,
                    profile.path,
                    exc,
                )
                continue
            mounts[key] = UpstreamMount(config=config, server=proxy)
        return mounts

    def _refuse_unauthenticated(
        self, paths: Sequence[str], verifiers: Mapping[str, TokenVerifier] | None = None
    ) -> None:
        """Issue #315: the operating-mode auth rule, applied *before* any
        config mutation or mount. ``check_gateway_auth_policy`` after the
        fact used to be the only check, which left an unauthenticated
        profile live (and the config already changed) when it raised.
        Every mount below passes ``self._token_verifiers.get(path)`` as the
        server's ``auth``, so "no verifier known for this path" is exactly
        "would be mounted unauthenticated"."""
        if self._mode not in ("cloud", "open"):
            return
        known = self._token_verifiers if verifiers is None else verifiers
        missing = sorted(p for p in paths if p not in known)
        if missing:
            raise AuthPolicyError(
                f"mode {self._mode!r} requires every mounted tool set to have a "
                f"token verifier attached, but {missing} would be mounted without "
                f"one. Nothing was changed. Fix: pass `auth=` (or an "
                f"`auth_provider_factory` that covers this path), or set `mode: "
                f"locked` in config.yaml if these tool sets are meant to stay "
                f"VPN/tailnet-only."
            )

    async def _request_mount(self, profile: ProfileConfig) -> None:
        """Build one profile, start it, and swap the route to it.
        Caller holds ``self._lock``."""
        self._switch(await self._prepare_mount(profile))

    async def _prepare_mount(self, profile: ProfileConfig, plan: _Plan | None = None) -> _Prepared:
        """Build one profile's FastMCP app (plain construction — safe in the
        caller's own task) and start its generation's owner task, without
        serving it: the previous build keeps serving until :meth:`_switch`.
        ``plan`` is the shape of a change not yet taken. Caller holds
        ``self._lock``."""
        config = plan.config if plan is not None else self._config
        verifiers = plan.verifiers if plan is not None else self._token_verifiers
        vault_servers = (
            plan.vault_servers if plan is not None and plan.vault_servers else self._vault_servers
        )
        vault_services = (
            plan.vault_services
            if plan is not None and plan.vault_services
            else self._vault_services
        )
        auth = verifiers.get(profile.path)
        bind = getattr(auth, "bind_generation", None)
        if callable(bind):
            path = profile.path
            bind(lambda: self.generation(path))
        middleware = self._profile_middleware.get(profile.path, ())
        upstream_mounts = await self._upstream_mounts_for(profile)
        # The optional services by keyword: this call once passed them
        # positionally, and a service appended to the builder's signature
        # without being appended here too was simply never mounted on a
        # rebuilt profile — no error, just missing tools (issue #439).
        server = _build_profile_server(
            profile,
            config,
            vault_servers,
            auth,
            middleware,
            tool_servers=self._tool_servers,
            upstream_mounts=upstream_mounts,
            vault_services=vault_services,
            client_usage=self._client_usage,
            # SPEC-704: an agent never manages palaia, so its profile carries
            # no admin tool at all, whatever its token says.
            admin_server=None if self.is_agent_profile(profile.path) else self._admin_server,
        )
        # Belt and braces for issue #315: whatever `_build_profile_server`
        # returned (a semantic-routing router included) is what gets served,
        # so it — not some intermediate — must carry the verifier. Raising
        # here leaves the previous generation mounted and untouched.
        check_gateway_auth_policy(self._mode, {profile.path: server})
        asgi_app = server.http_app(path="/")
        generation = _Generation(profile.path, server, asgi_app)
        # A lifespan that fails to start raises here, and nothing changed:
        # the previous generation (if any) is still the one being served.
        await generation.start()
        return _Prepared(profile=profile, server=server, generation=generation)

    def _switch(self, prepared: _Prepared) -> None:
        """Serve a prepared build; the previous one closes once idle."""
        path = prepared.profile.path
        new_mount = McpMount(f"/{path}", app=prepared.generation)
        kept = [
            route for route in self.router.routes if getattr(route, "path", None) != new_mount.path
        ]
        self.router.routes = [*kept, new_mount]  # atomic swap — see class docstring
        previous = self._generations.get(path)
        self._generations[path] = prepared.generation
        self._profile_servers[path] = prepared.server
        if previous is not None:
            self._retire(previous)

    def _discard(self, prepared: _Prepared) -> None:
        """Close a prepared build that never served (its change failed)."""
        self._retire(prepared.generation)

    async def _request_unmount(self, path: str) -> None:
        """Drop ``path`` from the router. Caller holds ``self._lock``."""
        self._unmount(path)

    def _unmount(self, path: str) -> None:
        """Drop ``path`` from the router; its generation closes once idle."""
        target = f"/{path}"
        self.router.routes = [
            route for route in self.router.routes if getattr(route, "path", None) != target
        ]
        self._profile_servers.pop(path, None)
        generation = self._generations.pop(path, None)
        if generation is not None:
            self._retire(generation)

    def _retire(self, generation: _Generation) -> None:
        """No new request reaches ``generation`` any more; it closes itself
        the moment its in-flight ones (if any) have finished."""
        self._retired = {g for g in self._retired if not g.closed.is_set()}
        self._retired.add(generation)
        generation.retire()

    @property
    def retired_generations(self) -> int:
        """How many swapped-out generations are still open, waiting for an
        in-flight request to finish (issue #352). Zero on an idle gateway."""
        return sum(1 for g in self._retired if not g.closed.is_set())

    async def aclose(self) -> None:
        """Close every generation — live or retired — each from its own owner task."""
        generations = [*self._generations.values(), *self._retired]
        self._generations.clear()
        self._retired.clear()
        if generations:
            await asyncio.gather(*(generation.close() for generation in generations))


__all__ = ["DynamicGateway", "OAuthProfiles", "PersistGateway", "ProfileExistsError"]
