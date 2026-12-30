"""``/api/setup`` — where first-run setup stands, and ``/api/hub/restart``.

Issues #559 and #561. The first-run wizard used to keep its progress in the
browser: a reload started it at step 1 again, and its rail ticked a step off
because the wizard had moved past it, not because the hub had it. This
router answers from the hub itself:

* what exists — the owner account, memories (vaults) and the profiles AI
  tools connect to;
* what the running hub uses — operating mode, whether its sign-in server
  runs and under which address — next to what ``config.yaml`` says it will
  use after a restart, and whether a restart is therefore due;
* what the owner chose — the goal (cloud or private), and whether setup was
  finished or skipped. Only these two are stored (``setup.json`` in the hub
  home); everything else is read live, so the answer cannot drift from the
  hub's real state.

A hub that already has memories but no ``setup.json`` (one installed before
this file existed) counts as set up, so updating never sends its owner back
into the wizard.

``POST /api/hub/restart`` lets the browser apply a change that needs a
restart. It ends the hub process gracefully; whatever runs it starts it
again — the packaged container's restart policy. It is offered only where
the installer says such a supervisor exists (``PALAIA_SELF_RESTART=1``),
because elsewhere it would just stop the hub. Like every change under
``/api/*``, it answers only a JSON request that no other site's page sent
(:mod:`palaia_hub.security.cross_site`, issue #587) — it takes no input and is
reachable without the admin session gate in ``locked`` mode by default.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Literal, get_args

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from .admin_session import (
    owner_account_exists,
    sign_in_available,
    sign_in_configured,
    sign_in_required,
)
from .config import HubConfig, config_file_path
from .events import EventBus, publish_event
from .funnel import FunnelStore
from .gateway.config import MODEL_SESSION_PROFILE_PATHS
from .i18n import define_messages
from .modes.tunnel import default_local_port
from .security.files import harden_file
from .startup import Problem
from .update import cloud_port_commands
from .vault import VaultRegistry
from .vault.atomic import atomic_write_text

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .oauth import AuthorizationServer

logger = logging.getLogger("palaia_hub.setup_api")

_T = define_messages(
    "setup_api",
    {
        "en": {
            "cannot_restart": "this hub cannot restart itself here. Fix: restart it "
            "where it runs (for the container: `docker restart palaia`).",
            "consolidation_unanswered": "setup is not finished: nobody chose yet whether "
            "palaia tidies up the memory {memories}. Fix: answer the step “When to tidy "
            "up” (“Don't tidy up” is an answer too).",
        },
        "de": {
            "cannot_restart": "Dieser Hub kann sich hier nicht selbst neu starten. "
            "Lösung: starte ihn dort neu, wo er läuft (beim Container: `docker restart "
            "palaia`).",
            "consolidation_unanswered": "Die Einrichtung ist nicht fertig: Für das "
            "Gedächtnis {memories} hat noch niemand gewählt, ob palaia aufräumt. Lösung: "
            "beantworte den Schritt „Wann aufräumen“ („Nicht aufräumen“ ist auch eine "
            "Antwort).",
        },
        "es": {
            "cannot_restart": "Este hub no puede reiniciarse a sí mismo aquí. "
            "Solución: reinícialo donde se ejecuta (en el contenedor: `docker restart "
            "palaia`).",
            "consolidation_unanswered": "La configuración no ha terminado: nadie ha elegido "
            "aún si palaia ordena la memoria {memories}. Solución: responde el paso "
            "«Cuándo ordenar» («No ordenar» también es una respuesta).",
        },
        "fr": {
            "cannot_restart": "Ce hub ne peut pas se redémarrer lui-même ici. Solution "
            ": redémarre-le là où il tourne (pour le conteneur : `docker restart "
            "palaia`).",
            "consolidation_unanswered": "La configuration n'est pas terminée : personne "
            "n'a encore choisi si palaia range la mémoire {memories}. Solution : réponds à "
            "l'étape « Quand ranger » (« Ne pas ranger » est aussi une réponse).",
        },
        "it": {
            "cannot_restart": "Questo hub non può riavviarsi da solo qui. Soluzione: "
            "riavvialo dove gira (per il container: `docker restart palaia`).",
            "consolidation_unanswered": "La configurazione non è finita: nessuno ha ancora "
            "scelto se palaia riordina la memoria {memories}. Soluzione: rispondi al passo "
            "«Quando riordinare» («Non riordinare» è anche una risposta).",
        },
    },
)

SETUP_FILE = "setup.json"

#: Set by the installer and the compose file, where a restart policy brings
#: the container back after the hub exits.
SELF_RESTART_ENV = "PALAIA_SELF_RESTART"
#: The public https address the installer set up for cloud access (Tailscale
#: Funnel), if any. A suggestion for the wizard — never configuration.
CLOUD_URL_HINT_ENV = "PALAIA_CLOUD_URL_HINT"

Goal = Literal["cloud", "private"]
#: Wizard steps the owner may leave out on purpose: an account on a private
#: hub, cloud access, connecting an AI app now, and the model step answered
#: with "no model" (SPEC-701).
SkippableStep = Literal["account", "cloud", "client", "model"]


class SetupStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Finished or skipped — the dashboard then opens on Home.
    completed: bool
    goal: Goal | None
    #: Steps the owner chose to leave out (so the wizard does not ask again).
    skipped: list[SkippableStep]
    owner_configured: bool
    vaults: list[str]
    profiles: list[str]
    #: The running hub.
    mode: Literal["locked", "cloud", "open"]
    sign_in_active: bool
    issuer: str | None
    #: config.yaml, which the next start uses.
    configured_mode: Literal["locked", "cloud", "open"]
    configured_sign_in: bool
    configured_issuer: str | None
    #: Whether the dashboard asks for the account: now, and after the next
    #: start. A running sign-in server alone does not mean it does (issue #1364).
    dashboard_sign_in: bool
    configured_dashboard_sign_in: bool
    public_url: str | None
    cloud_url_hint: str | None
    #: Docker Desktop, started without the port a tunnel needs: what starts
    #: palaia again with it (issue #1395), as steps, each only once the one
    #: before worked (issue #1431). ``None`` everywhere else.
    cloud_port_commands: tuple[str, ...] | None = None
    #: The cloud entry's port on this server, where a tunnel points at.
    cloud_port: int
    #: The running hub uses something else than config.yaml says — or its
    #: sign-in server cannot grant access to a memory created since it started.
    restart_required: bool
    restart_supported: bool
    #: Cloud access is live: cloud mode, sign-in under an https address,
    #: an owner, and a profile for AI tools to connect to.
    cloud_ready: bool
    #: The hub's last self-test of its public address (the configured one)
    #: passed every check.
    cloud_verified: bool
    client_connected: bool
    first_memory_saved: bool
    #: Plain-language problems the hub found while starting.
    problems: list[str]
    #: The dashboard page each of ``problems`` is fixed on, by its message;
    #: a problem with no page there is fixed outside the dashboard.
    problem_pages: dict[str, str]
    #: Memories nobody has answered the consolidation question for yet
    #: (SPEC-702): setup cannot be finished while any is left.
    consolidation_unanswered: list[str] = []


class SetupUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal: Goal | None = None
    completed: bool | None = None
    skipped: list[SkippableStep] | None = None


class RestartOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restarting: bool


def _read_choices(home: Path) -> dict[str, object] | None:
    path = home / SETUP_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        logger.warning("could not read %s; treating setup as not started", path)
        return {}
    return data if isinstance(data, dict) else {}


def _write_choices(home: Path, choices: dict[str, object]) -> None:
    path = home / SETUP_FILE
    atomic_write_text(path, json.dumps(choices, indent=2) + "\n")
    harden_file(path)


#: Every read-modify-write of ``setup.json`` — the wizard's choices and the
#: self-test's result — holds this, so neither overwrites what the other
#: stored a moment before.
_CHOICES_LOCK = threading.Lock()


def _update_choices(
    home: Path,
    change: Callable[[dict[str, object]], None],
    *,
    has_memories: Callable[[], bool],
) -> None:
    """Read ``setup.json``, apply ``change`` and write it back, as one step.

    A hub installed before the file existed counts as set up when it has
    memories; the write that first creates the file keeps that answer
    instead of turning it into "not set up".
    """
    with _CHOICES_LOCK:
        choices = _read_choices(home)
        if choices is None:
            choices = {"completed": has_memories()}
        change(choices)
        _write_choices(home, choices)


def record_cloud_check(home: Path, url: str, passed: bool) -> None:
    """Remember the last public-address self-test (``/api/exposure/selftest``).

    The wizard ticks cloud access only once the hub itself has reached its
    public address and found every check passing — configuration alone does
    not prove a tunnel leads here (issue #561).
    """

    def change(choices: dict[str, object]) -> None:
        choices["cloud_check"] = {"url": url.rstrip("/"), "passed": passed}

    _update_choices(home, change, has_memories=lambda: bool(VaultRegistry(home).names()))


def clear_skipped(home: Path, step: SkippableStep) -> None:
    """Forget that ``step`` was skipped, once it was answered another way.

    Issue #1225: "Don't tidy up" stores ``model`` as skipped; once a model is
    chosen after all, that answer no longer holds, so a later return to no
    model (``config.yaml``, ``palaia_model_set``) asks again on the
    Overview. Nothing is written when the step was not skipped.
    """

    with _CHOICES_LOCK:
        choices = _read_choices(home)
        if not choices:
            return
        skipped = choices.get("skipped")
        if not isinstance(skipped, list) or step not in skipped:
            return
        choices["skipped"] = [item for item in skipped if item != step]
        _write_choices(home, choices)


def build_setup_router(
    config: HubConfig,
    *,
    home: Path,
    vault_keys: Callable[[], Sequence[str]],
    oauth_server: AuthorizationServer | None,
    funnel_store: FunnelStore | None = None,
    event_bus: EventBus | None = None,
    problems: Sequence[Problem] = (),
    problem_pages: Mapping[Problem, str] | None = None,
    consolidation_unanswered: Callable[[Sequence[str]], list[str]] | None = None,
) -> APIRouter:
    """Build the setup-status router.

    Args:
        config: the running configuration.
        vault_keys: the memories that exist right now.
        oauth_server: the running sign-in server, if any.
        problems: start-up problems worth showing the owner (for example a
            sign-in server that could not start).
        problem_pages: the dashboard page each problem is fixed on.
        consolidation_unanswered: the memories (of those given) whose
            consolidation setting nobody chose yet (SPEC-702). Given, setup
            cannot be marked finished while it names any.
    """
    router = APIRouter(tags=["setup"])
    pages: Mapping[Problem, str] = problem_pages if problem_pages is not None else {}
    # Polled by the wizard: re-read config.yaml only when it changed (#348).
    from .modes.api import _ConfiguredConfig

    configured_cache = _ConfiguredConfig(home)

    def _client_profiles(scopes: dict[str, list[str]]) -> dict[str, list[str]]:
        # The curator's own profile is mounted on every hub with a memory
        # (SPEC-701), but no AI app connects to it: curation sessions sign in
        # with the hub's own short-lived tokens, never through the sign-in
        # server. It is neither a profile to list nor one to wait a restart for.
        return {
            name: value for name, value in scopes.items() if name not in MODEL_SESSION_PROFILE_PATHS
        }

    def _profiles(configured: HubConfig, keys: list[str]) -> list[str]:
        # Lazy: palaia_hub.cli imports the app that mounts this router.
        from .cli import _gateway_profiles_for_oauth, _profile_scopes

        try:
            resolved = _gateway_profiles_for_oauth(configured, keys)
        except SystemExit:
            return []
        return sorted(_client_profiles(_profile_scopes(resolved)))

    def _scopes_missing(configured: HubConfig, keys: list[str]) -> bool:
        if oauth_server is None:
            return False
        from .cli import _gateway_profiles_for_oauth, _profile_scopes

        try:
            wanted = _client_profiles(
                _profile_scopes(_gateway_profiles_for_oauth(configured, keys))
            )
        except SystemExit:
            return False
        granted = oauth_server.grantable_scopes()
        return any(
            not set(scopes) <= set(granted.get(profile, ())) for profile, scopes in wanted.items()
        )

    def _status() -> SetupStatus:
        from .modes.api import _restart_required

        configured = configured_cache.get() if config_file_path(home).exists() else config
        keys = sorted(vault_keys())
        choices = _read_choices(home)
        skipped: list[SkippableStep] = []
        check = (choices or {}).get("cloud_check")
        public = (configured.exposure.public_url or configured.oauth.issuer or "").rstrip("/")
        cloud_verified = (
            isinstance(check, dict)
            and bool(check.get("passed"))
            and bool(public)
            and check.get("url") == public
        )
        if choices is None:
            completed = bool(keys)
            goal: Goal | None = None
        else:
            raw_skipped = choices.get("skipped")
            if isinstance(raw_skipped, list):
                skipped = [step for step in get_args(SkippableStep) if step in raw_skipped]
            completed = bool(choices.get("completed", False))
            raw_goal = choices.get("goal")
            goal = "cloud" if raw_goal == "cloud" else "private" if raw_goal == "private" else None
        owner = (
            oauth_server.store.get_owner() is not None
            if oauth_server is not None
            else owner_account_exists(home)
        )
        issuer = oauth_server.issuer if oauth_server is not None else None
        profiles = _profiles(configured, keys)
        funnel = funnel_store.status() if funnel_store is not None else None
        return SetupStatus(
            completed=completed,
            goal=goal,
            skipped=skipped,
            owner_configured=owner,
            vaults=keys,
            profiles=profiles,
            mode=config.mode,
            sign_in_active=oauth_server is not None,
            issuer=issuer,
            configured_mode=configured.mode,
            configured_sign_in=configured.oauth.enabled,
            configured_issuer=configured.oauth.issuer,
            dashboard_sign_in=sign_in_required(config)
            and (
                sign_in_available(oauth_server, config)
                if oauth_server is not None
                else sign_in_configured(config, home)
            ),
            configured_dashboard_sign_in=sign_in_required(configured)
            and configured.oauth.enabled
            and bool(configured.oauth.issuer),
            public_url=configured.exposure.public_url,
            cloud_url_hint=os.environ.get(CLOUD_URL_HINT_ENV, "").strip() or None,
            cloud_port_commands=(
                cloud_port_commands(config.channel, os.environ)
                if config.deployment == "docker"
                else None
            ),
            cloud_port=default_local_port("cloud"),
            restart_required=_restart_required(config, configured)
            or _scopes_missing(configured, keys),
            restart_supported=os.environ.get(SELF_RESTART_ENV) == "1",
            cloud_ready=(
                config.mode == "cloud"
                and oauth_server is not None
                and bool(issuer)
                and str(issuer).startswith("https://")
                and owner
                and bool(profiles)
            ),
            cloud_verified=cloud_verified,
            client_connected=bool(funnel and funnel.client_connected_at),
            first_memory_saved=bool(funnel and funnel.first_memory_at),
            # In the language of the request asking (issue 718).
            problems=[str(problem) for problem in problems],
            problem_pages={str(p): pages[p] for p in problems if p in pages},
            consolidation_unanswered=(
                consolidation_unanswered(keys) if consolidation_unanswered is not None else []
            ),
        )

    @router.get("/api/setup", response_model=SetupStatus)
    async def get_setup() -> SetupStatus:
        return await asyncio.to_thread(_status)

    @router.put("/api/setup", response_model=SetupStatus)
    async def put_setup(body: SetupUpdate) -> SetupStatus:
        if body.completed and consolidation_unanswered is not None:
            # SPEC-702 "Asked at setup": the step cannot be passed without
            # an answer ("don't tidy up" is one).
            open_memories = consolidation_unanswered(sorted(vault_keys()))
            if open_memories:
                raise HTTPException(
                    status_code=409,
                    detail=_T(
                        "consolidation_unanswered",
                        memories=", ".join(repr(m) for m in open_memories),
                    ),
                )

        def change(choices: dict[str, object]) -> None:
            if body.goal is not None:
                choices["goal"] = body.goal
            if body.completed is not None:
                choices["completed"] = body.completed
            if body.skipped is not None:
                choices["skipped"] = sorted(set(body.skipped))

        await asyncio.to_thread(
            _update_choices, home, change, has_memories=lambda: bool(vault_keys())
        )
        return await asyncio.to_thread(_status)

    @router.post("/api/hub/restart", response_model=RestartOut, status_code=202)
    async def restart() -> RestartOut:
        if os.environ.get(SELF_RESTART_ENV) != "1":
            raise HTTPException(
                status_code=409,
                detail=_T("cannot_restart"),
            )
        if event_bus is not None:
            publish_event(event_bus, "hub.restarting", origin="hub", data={})
        logger.info("restart requested from the dashboard")
        # A moment for this answer to reach the browser; then the same
        # graceful shutdown `docker stop` triggers. The container's restart
        # policy starts the hub again.
        asyncio.get_running_loop().call_later(0.5, os.kill, os.getpid(), signal.SIGTERM)
        return RestartOut(restarting=True)

    return router


__all__ = [
    "SETUP_FILE",
    "SetupStatus",
    "SetupUpdate",
    "build_setup_router",
    "clear_skipped",
    "record_cloud_check",
]
