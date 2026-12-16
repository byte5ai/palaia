"""Which model runs a background session, decided per session (SPEC-701).

:class:`ModelSessionRunner` is the :class:`~palaia_hub.curator.session.
SessionRunner` the hub hands its curator (and, later, consolidation,
SPEC-702 — so nothing here is curator-specific beyond the profile name and
endpoint path it is built with). Before every session it resolves, in this
order:

1. **Expert override** — ``curator.runner_command`` set in ``config.yaml`` to
   something other than the default command: that command, as before
   (:class:`~palaia_hub.curator.session.SubprocessSessionRunner`).
2. **The model choice** (``model:``, Settings › Model) — ``tool`` runs the
   chosen AI tool on the palaia server through the host helper
   (:class:`HelperSessionRunner`); ``api`` runs the provider API with the
   key from the secret store (:class:`~palaia_hub.aitools.api_runner.
   ApiSessionRunner`).
3. **"No model"** saved in Settings › Model (``choice: none`` in
   ``config.yaml``): **idle**, whatever ``curator.enabled`` says.
4. **The old default** — ``curator.enabled: true`` and no model ever chosen
   (no ``model.choice`` in ``config.yaml``): ``claude -p`` on the machine
   the hub runs on (source installs).
5. Otherwise **idle**: no session at all (:meth:`ModelSessionRunner.active`
   is what the curator's scheduler asks before every pass).

The choice is read live from a :class:`ModelSelection`, the one object
``PUT /api/model`` updates, so a new choice applies to the next session
without a restart.

**Tokens.** Each session gets its own short-lived token for the profile
(:meth:`palaia_hub.auth.store.TokenStore.issue_ephemeral`): the scopes
``palaia curator token`` would give, valid for the session's time limit
plus a minute, memory only, and revoked the moment the session ends —
SPEC-701's "the token expires after the run". Built without a token store
(the ``palaia curator`` command, a separate process whose tokens the
running hub would not know), the session uses the static curator token the
caller already put into the request.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Literal

from ..auth.store import TokenStore
from ..config import HubConfig
from ..curator.models import SessionResult
from ..curator.session import (
    DEFAULT_RUNNER_COMMAND,
    SessionRequest,
    SessionRunner,
    SubprocessSessionRunner,
)
from ..gateway.config import CURATOR_PROFILE_PATH
from .api_runner import ApiSessionRunner, KeyProvider
from .client import (
    HelperClient,
    HelperError,
    HelperProtocolError,
    HelperUnavailable,
    describe_failure,
)
from .model_settings import ModelSettings, ToolName
from .spending import SpendingLedger

logger = logging.getLogger("palaia_hub.aitools.runner")

#: The hub's address as seen from the palaia server itself, where the helper
#: starts the tool. Set by the installer when the published port differs.
HUB_URL_ENV = "PALAIA_TOOLS_HUB_URL"
#: The host port the hub's dashboard/MCP door is published on.
HOST_PORT_ENV = "PALAIA_HUB_HOST_PORT"
DEFAULT_HOST_PORT = 8420

#: Model turns a tool session may take (the helper accepts 1..200).
DEFAULT_MAX_TURNS = 40

#: Seconds the short-lived token outlives the session's own time limit.
TOKEN_GRACE_SECONDS = 60.0

#: The helper's bounds for a run's time limit.
_HELPER_MIN_TIMEOUT = 30
_HELPER_MAX_TIMEOUT = 3600

Resolution = Literal["override", "tool", "api", "default", "idle"]


class ModelSelection:
    """The hub's current ``model:`` settings, shared and updated live.

    ``PUT /api/model`` calls :meth:`update` after writing ``config.yaml``;
    every runner reads :attr:`current` per session.
    """

    def __init__(self, settings: ModelSettings) -> None:
        self._settings = settings

    @property
    def current(self) -> ModelSettings:
        return self._settings

    def update(self, settings: ModelSettings) -> None:
        self._settings = settings


def runner_override(config: HubConfig) -> bool:
    """Does ``config.yaml`` name its own curator command (the expert override)?

    Only a command that differs from the default counts: the default config
    template spells the default command out, and that must not outrank the
    user's model choice.
    """
    settings = config.curator
    return "runner_command" in settings.model_fields_set and tuple(
        settings.runner_command
    ) != tuple(DEFAULT_RUNNER_COMMAND)


def helper_hub_url(environ: Mapping[str, str] | None = None) -> str:
    """The hub's base URL for a tool the helper starts on the palaia server.

    The tool runs on the host, outside the container, so it reaches the hub
    through the published port on the host's loopback address.
    """
    env = os.environ if environ is None else environ
    explicit = env.get(HUB_URL_ENV, "").strip().rstrip("/")
    if explicit:
        return explicit
    port = env.get(HOST_PORT_ENV, "").strip() or str(DEFAULT_HOST_PORT)
    return f"http://127.0.0.1:{port}"


class HelperSessionRunner:
    """One session of the chosen AI tool, run by the host helper.

    Args:
        client: the helper client.
        tool: returns the tool to run (the live ``model.tool``).
        timeout: the session's time limit in seconds (the helper enforces it).
        max_turns: model turns the tool may take, where it has such a limit.
    """

    def __init__(
        self,
        client: HelperClient,
        tool: Callable[[], ToolName | None],
        *,
        timeout: float,
        max_turns: int = DEFAULT_MAX_TURNS,
    ) -> None:
        self._client = client
        self._tool = tool
        self.timeout = int(max(_HELPER_MIN_TIMEOUT, min(_HELPER_MAX_TIMEOUT, round(timeout))))
        self.max_turns = max(1, min(200, max_turns))

    async def run(self, request: SessionRequest) -> SessionResult:
        tool = self._tool()
        if tool is None:
            return _not_launched("no AI tool is chosen in Settings › Model.")
        if not request.token:
            return _not_launched("the session has no token for palaia's MCP endpoint.")
        try:
            result = await self._client.run(
                tool=tool,
                prompt=request.prompt,
                mcp_url=request.endpoint,
                token=request.token,
                timeout=self.timeout,
                max_turns=self.max_turns,
            )
        except (HelperUnavailable, HelperError, HelperProtocolError) as exc:
            if isinstance(exc, HelperError) and exc.code == "not_confined":
                return _not_launched(
                    f"{tool} cannot be confined on this server, so palaia does not run it "
                    "(Settings › AI tools shows why). Choose another model in Settings › Model."
                )
            return _not_launched(describe_failure(exc).detail)
        return SessionResult(
            exit_code=result.exit_code,
            stdout=result.text,
            stderr=result.error or "",
            timed_out=result.timed_out,
            duration_seconds=result.duration_seconds,
            limit_hit=result.limit_hit,
            not_signed_in=result.signed_out,
        )


def _not_launched(reason: str) -> SessionResult:
    return SessionResult(exit_code=127, stderr=reason, launched=False)


class ModelSessionRunner:
    """Resolves the model per session and runs it (module docstring).

    Args:
        selection: the live ``model:`` settings.
        profile: the gateway profile sessions use (``"curator"``).
        local_base_url: the hub's own base URL, for sessions that run inside
            the hub's machine or container (API runs, the subprocess
            command).
        helper_base_url: the hub's base URL as the palaia server sees it,
            for tool runs (:func:`helper_hub_url`).
        helper: runs tool sessions (:class:`HelperSessionRunner`).
        api: runs API-key sessions; ``None`` when the hub cannot (no secret
            store), which resolves an ``api`` choice to a failed session.
        command: runs the configured command (override or old default).
        override: :func:`runner_override` for this hub's config.
        default_enabled: ``curator.enabled`` — whether, with no model
            ever chosen, the old default command runs (else: idle). A saved
            "No model" (:attr:`ModelSettings.declined`) stays idle.
        tokens: where short-lived session tokens are minted. ``None`` keeps
            the request's own token (see the module docstring).
        scopes: the scopes a session token carries, asked per session (the
            vault set can grow while the hub runs).
        request_scopes: given, the scopes are asked of each request
            instead, and ``scopes`` is not used: consolidation (SPEC-702)
            scopes a run's token to the one memory the request names.
        timeout: the session time limit, for the token's lifetime.
        token_name: the name a session token carries (it attributes the
            session's writes in the vault's history).
    """

    def __init__(
        self,
        *,
        selection: ModelSelection,
        profile: str,
        local_base_url: str,
        helper_base_url: str,
        helper: SessionRunner,
        api: SessionRunner | None,
        command: SessionRunner,
        override: bool,
        default_enabled: bool,
        tokens: TokenStore | None,
        scopes: Callable[[], Sequence[str]],
        timeout: float,
        token_name: str = "curator",
        request_scopes: Callable[[SessionRequest], Sequence[str]] | None = None,
    ) -> None:
        self.selection = selection
        self.profile = profile
        self._local_base_url = local_base_url.rstrip("/")
        self._helper_base_url = helper_base_url.rstrip("/")
        self._helper = helper
        self._api = api
        self._command = command
        self.override = override
        self.default_enabled = default_enabled
        self._tokens = tokens
        self._scopes = scopes
        self._request_scopes = request_scopes
        self._timeout = timeout
        self._token_name = token_name

    @property
    def endpoint_path(self) -> str:
        return f"/mcp/{self.profile}"

    def resolve(self) -> Resolution:
        if self.override:
            return "override"
        current = self.selection.current
        if current.choice in ("tool", "api"):
            return current.choice
        if current.declined:
            return "idle"
        if self.default_enabled:
            return "default"
        return "idle"

    def active(self) -> bool:
        """Would a session run now? The scheduler's gate."""
        return self.resolve() != "idle"

    async def run(self, request: SessionRequest) -> SessionResult:
        resolution = self.resolve()
        if resolution == "idle":
            return _not_launched("no model is chosen. Choose one in Settings › Model.")
        if resolution == "tool":
            delegate, base = self._helper, self._helper_base_url
        elif resolution == "api":
            if self._api is None:
                return _not_launched("this hub cannot run API-key sessions (no secret store).")
            delegate, base = self._api, self._local_base_url
        else:
            delegate, base = self._command, self._local_base_url

        token_id: str | None = None
        token = request.token
        if self._tokens is not None:
            scopes = (
                self._scopes() if self._request_scopes is None else self._request_scopes(request)
            )
            token_id, token = self._tokens.issue_ephemeral(
                self._token_name,
                self.profile,
                list(scopes),
                ttl_seconds=self._timeout + TOKEN_GRACE_SECONDS,
            )
        session = replace(request, endpoint=f"{base}{self.endpoint_path}", token=token)
        try:
            result = await delegate.run(session)
        finally:
            if token_id is not None and self._tokens is not None:
                self._tokens.revoke_ephemeral(token_id)
        logger.info(
            "model run finished: runner=%s exit=%s timed_out=%s limit_hit=%s duration=%.1fs",
            resolution,
            result.exit_code,
            result.timed_out,
            result.limit_hit,
            result.duration_seconds,
        )
        return result


def build_curator_model_runner(
    config: HubConfig,
    *,
    selection: ModelSelection,
    client: HelperClient,
    key_provider: KeyProvider | None,
    ledger: SpendingLedger | None,
    tokens: TokenStore | None,
    scopes: Callable[[], Sequence[str]],
    default_enabled: bool | None = None,
    profile: str = CURATOR_PROFILE_PATH,
    token_name: str = "curator",
    request_scopes: Callable[[SessionRequest], Sequence[str]] | None = None,
) -> ModelSessionRunner:
    """The curator's :class:`ModelSessionRunner`, from the hub's config.

    Args:
        key_provider: looks an API key up by its secret name
            (``SecretStore.get``); ``None`` (with ``ledger``) disables
            API-key sessions.
        default_enabled: overrides ``curator.enabled`` for the old default
            command — the ``palaia curator run`` command passes ``True``,
            since running it is itself the request.
        profile / token_name: the gateway profile sessions use and the name
            their short-lived token carries — consolidation (SPEC-702) passes
            its own read-only profile.
        request_scopes: the scopes of a session's token, from its request
            (:class:`ModelSessionRunner`); omitted, ``scopes`` decides.
    """
    settings = config.curator
    timeout = settings.session_timeout

    def chosen_tool() -> ToolName | None:
        current = selection.current
        return current.tool if current.choice == "tool" else None

    api: SessionRunner | None = None
    if key_provider is not None and ledger is not None:
        api = ApiSessionRunner(lambda: selection.current.api, key_provider, ledger, timeout=timeout)
    return ModelSessionRunner(
        selection=selection,
        profile=profile,
        local_base_url=config.curator_endpoint(),
        helper_base_url=helper_hub_url(),
        helper=HelperSessionRunner(client, chosen_tool, timeout=timeout),
        api=api,
        command=SubprocessSessionRunner(command=list(settings.runner_command), timeout=timeout),
        override=runner_override(config),
        default_enabled=settings.enabled if default_enabled is None else default_enabled,
        tokens=tokens,
        scopes=scopes,
        timeout=timeout,
        token_name=token_name,
        request_scopes=request_scopes,
    )


__all__ = [
    "build_curator_model_runner",
    "DEFAULT_MAX_TURNS",
    "HOST_PORT_ENV",
    "HUB_URL_ENV",
    "HelperSessionRunner",
    "ModelSelection",
    "ModelSessionRunner",
    "Resolution",
    "helper_hub_url",
    "runner_override",
]
