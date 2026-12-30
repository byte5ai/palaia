"""The dashboard's Telegram panel (issues #439, #463): ``/api/telegram``.

Owner-only like everything under ``/api/`` (the admin session gate and its
CSRF check cover every route here with no code of their own —
:mod:`palaia_hub.admin_session`). Two reads and one probe:

* ``GET /api/telegram/status`` — per bot, whether it is set up and
  connected, when it last received something and its last error; the
  routing table; and what happened to the last messages. **It never calls
  Telegram**: the panel refetches it on every ``telegram.*`` event, and a
  read that reached out to the Bot API each time would turn a busy group
  into a request storm against it.
* ``POST /api/telegram/bots/{key}/check`` — the one outbound call the panel
  can cause: ``getMe`` for one bot, on the operator's click, cached on
  :class:`~palaia_hub.telegram.runtime.TelegramRuntime` so the next status
  read shows it. The same split ``/api/gateway/upstreams`` makes between its
  listing and its ``/probe``.

**The editor** (issue #463): add, change and remove bots
(``/bots``), routing rules (``/routes``) and outbound grants (``/grants``)
— MASTERPLAN P7's "no config-file editing as a required path". Every write
does the same four things, in order: build the edited ``telegram:``
section and validate it exactly as :class:`palaia_hub.config.HubConfig`
does at load time (the schema, then
:meth:`~palaia_hub.telegram.models.TelegramSettings.check_consistency` — a
route naming an unknown bot is refused here as it would be there); write it
back to ``config.yaml`` through the same section-replacing patch the
gateway editor uses (:func:`palaia_hub.modes.patch.replace_config_section`);
apply it to the running connector
(:meth:`~palaia_hub.telegram.runtime.TelegramRuntime.apply_settings` — no
restart); and publish ``telegram.config.updated``. Written before applied,
so a disk that refuses the write leaves the running hub as it was.

**Who may approve tool use is the owner's call.** A ``kind: session`` rule
that names its senders lets those people approve or deny the Claude Code
session's tool use from Telegram (issue #1083) — the power to run commands
on the computer that session runs on. In the ``locked`` posture everyone on
the private network may use this panel, so an edit that changes that right
(:func:`relay_approvals`: adds, widens, moves or removes such a rule,
changes the bot it rides on, or adds or removes a more specific rule of the
same bot that takes some chats from it) needs the signed-in owner, as approving a
device does (:func:`palaia_hub.admin_session.refuse_without_owner`); the
admin tools carry that admission too. Every other edit stays open.

A bot's *token* is not part of any of this: the editor stores it through
the write-only ``PUT /api/secrets/<name>`` and only ever names it here
(``token_secret``). Every request model forbids unknown fields, so a
client that tried to send a token along with a bot is refused rather than
having it silently dropped — or written into ``config.yaml``.

**Metadata only, in memory.** This is ADR-006's "owner-facing view" and
nothing more: no message text is kept or served
(:class:`~palaia_hub.telegram.models.RecentMessage` has no field for it),
and everything shown is lost on restart. The panel is a dashboard screen,
not an MCP App — ADR-006 records that rule-8 answer.

**No credential in any response.** Whether a token is stored is a boolean
read through :meth:`palaia_hub.upstream.secrets.SecretStore.has`, which
never decrypts anything; no model below has a field a token, a webhook
secret or a secret's value could be placed in.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import yaml
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..admin_session import refuse_without_owner
from ..gateway.config import MODEL_SESSION_PROFILE_PATHS
from ..i18n import define_messages
from ..modes.patch import replace_config_section
from ..upstream.secrets import SecretStoreError, validate_secret_name
from .channels import ChannelSessionInfo
from .models import (
    CHAT_WILDCARD,
    BotCheck,
    RecentMessage,
    TelegramBotConfig,
    TelegramConfigError,
    TelegramDestination,
    TelegramGrant,
    TelegramRoute,
    TelegramSettings,
    TransportKind,
    UnknownBotError,
    normalise_chat_ref,
)
from .runtime import TelegramRuntime

#: Where the panel's routes live. A module constant, like
#: :data:`~palaia_hub.telegram.webhook.WEBHOOK_PREFIX`, so the threat
#: model's route scan finds the group by its literal.
DASHBOARD_PREFIX = "/api/telegram"

#: Published after every saved edit (issue #463). ``data`` says what kind
#: of thing changed and how — ``{"subject": "bot"|"route"|"grant",
#: "action": "created"|"updated"|"deleted", "key": ...}`` — naming a bot
#: key, a ``bot/chat`` pair or a profile path, never a secret's name.
EVENT_CONFIG_UPDATED = "telegram.config.updated"


def default_token_secret(key: str) -> str:
    """The secret name the editor files a new bot's token under when the
    operator names none: ``telegram_<key>``. A bot key is always a legal
    secret name's tail (lowercase letters, digits, ``_``, ``-``)."""
    return f"telegram_{key}"


def default_webhook_secret(key: str) -> str:
    """Same, for a webhook bot's echo secret: ``telegram_<key>_webhook``."""
    return f"telegram_{key}_webhook"


def relay_approvals(settings: TelegramSettings) -> frozenset[tuple[Any, ...]]:
    """Who may approve which Claude Code session's tool use, and how their
    messages reach it: one entry per ``kind: session`` rule that names its
    senders (issue #1083) — its bot and chat, the profile and channel it
    delivers to, the senders, and the bot's transport and secrets, since
    another token or webhook secret on the same bot key could carry messages
    in a named sender's name. Two settings with the same value grant the
    same approval rights.

    For a rule that is not the chat's own — a public ``@name`` or the bot's
    wildcard — the entry also holds the more specific rules of the same bot
    that win over it for some chats (issue #1190): removing an ordinary rule
    for one chat hands that chat to a wildcard relay rule, and adding one
    takes it away, so either changes where the named senders may approve
    from. Which chat id has which public name is not known here, so for an
    ``@name`` rule every rule naming a chat by its id counts."""
    bots = {bot.key: bot for bot in settings.bots}
    rights: set[tuple[Any, ...]] = set()
    for route in settings.routes:
        destination = route.destination
        if destination.kind != "session" or not route.senders:
            continue
        bot = bots.get(route.bot)
        rights.add(
            (
                route.bot,
                route.chat,
                destination.profile,
                destination.session,
                frozenset(route.senders),
                None if bot is None else (bot.transport, bot.token_secret, bot.webhook_secret),
                _shadowing(settings, route),
            )
        )
    return frozenset(rights)


def _shadowing(settings: TelegramSettings, route: TelegramRoute) -> frozenset[str]:
    """The chats of the rules of ``route``'s bot that win over ``route`` for
    some chat (:mod:`~palaia_hub.telegram.routing`: a chat id before a public
    ``@name`` before the wildcard)."""
    if route.chat == CHAT_WILDCARD:
        return frozenset(
            other.chat for other in settings.routes if other.bot == route.bot and other is not route
        )
    if route.chat.startswith("@"):
        return frozenset(
            other.chat
            for other in settings.routes
            if other.bot == route.bot
            and not other.chat.startswith("@")
            and other.chat != CHAT_WILDCARD
        )
    return frozenset()


def relay_secret_names(settings: TelegramSettings) -> frozenset[str]:
    """The secret names — token and webhook echo secret — of every bot a
    ``kind: session`` rule that names its senders rides on
    (:func:`relay_approvals`). Whoever holds one could write in a named
    sender's name, so ``/api/secrets`` asks for the owner before replacing
    or removing it."""
    relay_bots = {entry[0] for entry in relay_approvals(settings)}
    names: set[str] = set()
    for bot in settings.bots:
        if bot.key in relay_bots:
            names.add(bot.token_secret)
            if bot.webhook_secret is not None:
                names.add(bot.webhook_secret)
    return frozenset(names)


def render_telegram_section(settings: TelegramSettings) -> str:
    """The ``telegram:`` section body as ``config.yaml`` holds it —
    indented under the header, header excluded — the same shape
    :func:`palaia_hub.gateway.settings_bridge.render_gateway_section`
    renders for ``gateway:``. Defaults are left out, so a saved section
    reads like one an operator would write by hand: no ``enabled: true``,
    no ``urgency: normal`` on every rule — except the ones that say *who*:
    a rule always names its ``chat`` and a grant its ``bots`` and
    ``chats``, even when that is ``*``, because "every chat" is the most
    important thing to see about a rule, not a detail to infer from an
    absent line."""
    payload = settings.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    payload.setdefault("bots", [])
    if "routes" in payload:
        payload["routes"] = [
            {"bot": route.bot, "chat": route.chat, **dumped}
            for route, dumped in zip(settings.routes, payload["routes"], strict=True)
        ]
    if "grants" in payload:
        payload["grants"] = [
            {**dumped, "bots": list(grant.bots), "chats": list(grant.chats)}
            for grant, dumped in zip(settings.grants, payload["grants"], strict=True)
        ]
    dumped = yaml.safe_dump({"telegram": payload}, default_flow_style=False, sort_keys=False)
    _, _, body = dumped.partition("\n")
    if body and not body.endswith("\n"):
        body += "\n"
    return body


def persist_telegram_settings(path: Path, settings: TelegramSettings) -> None:
    """Write ``settings`` back as ``config.yaml``'s ``telegram:`` section,
    every other line — comments included — left as it was. Comments
    *inside* the section are not kept: it is written whole, the same
    contract the ``gateway:`` section has."""
    replace_config_section(path, "telegram", render_telegram_section(settings))


class SecretPresence(Protocol):
    """The one question this router asks of the secret store: *is there
    one?* — never *what is it*. :class:`~palaia_hub.upstream.secrets.
    SecretStore` satisfies it structurally."""

    def has(self, name: str) -> bool: ...


class PollingState(BaseModel):
    """A polling bot's poll loop, as the panel shows it."""

    model_config = ConfigDict(extra="forbid")

    #: Whether its poll task is alive right now.
    running: bool
    last_ok_at: float | None
    #: The last failure as one token-free line. Kept after a recovery.
    last_error: str | None
    last_error_at: float | None
    consecutive_failures: int


class BotStatus(BaseModel):
    """One configured bot — enabled or not — with no credential in sight."""

    model_config = ConfigDict(extra="forbid")

    key: str
    #: The configured ``label``, or the key when there is none.
    label: str
    #: The configured ``label`` itself — ``None`` when there is none — so
    #: the editor can tell "no label" from "labelled with its key".
    configured_label: str | None
    transport: TransportKind
    enabled: bool
    #: The *name* the bot's token is filed under in the secret store — where
    #: the editor stores it (``PUT /api/secrets/<name>``). Never the token:
    #: the name is what ``config.yaml`` holds in plain text anyway.
    token_secret: str
    #: Webhook bots only: the name of the secret Telegram must echo.
    webhook_secret: str | None
    #: Whether the secret store holds the bot's token. ``False`` is the
    #: day-one failure: the bot is configured, its token is not stored.
    token_stored: bool
    #: Webhook bots only: whether the secret Telegram must echo is stored.
    webhook_secret_stored: bool | None
    #: ``None`` for a webhook bot or a switched-off one — no poll loop.
    polling: PollingState | None
    #: When it last received a message (hub clock), since the hub started.
    last_update_at: float | None
    #: The last "Check connection", or ``None`` if nobody has asked yet.
    last_check: BotCheck | None


class RouteStatus(BaseModel):
    """One ``(bot, chat) → destination`` rule."""

    model_config = ConfigDict(extra="forbid")

    bot: str
    #: A numeric chat id, a public ``@name``, or ``*`` for every chat.
    chat: str
    kind: str
    #: :meth:`~palaia_hub.telegram.models.TelegramDestination.describe`.
    destination: str
    #: The destination as configured, for the editor to start from.
    target: TelegramDestination
    #: Issue #1083: the Telegram user ids this rule delivers from; empty
    #: for everyone in the chat.
    senders: list[int] = Field(default_factory=list)


class TelegramStatus(BaseModel):
    """``GET /api/telegram/status`` — and the answer to every edit."""

    model_config = ConfigDict(extra="forbid")

    bots: list[BotStatus]
    routes: list[RouteStatus]
    #: The outbound fence, as configured (default-deny: a profile with no
    #: entry sends nothing).
    grants: list[TelegramGrant]
    #: Newest first; see :class:`~palaia_hub.telegram.models.RecentMessage`.
    recent: list[RecentMessage]
    #: The vault keys a ``kind: inbox`` rule can deliver into right now.
    vaults: list[str]
    #: Whether a ``kind: messenger`` rule has a messenger to deliver to.
    messenger: bool
    #: Whether a ``kind: session`` rule has a session directory to deliver
    #: through (issue #494).
    session_routing: bool = False
    #: The open Claude Code channels, newest first — which channel names a
    #: ``kind: session`` rule would reach right now.
    sessions: list[ChannelSessionInfo] = []
    #: Rules and bots the configuration accepts but this running hub cannot
    #: serve — :meth:`~palaia_hub.telegram.runtime.TelegramRuntime.
    #: startup_warnings`, the same lines the log carries.
    warnings: list[str]
    #: Whether this panel can save edits (``False`` only for a hub built
    #: without a ``config.yaml`` to write them to).
    editable: bool


class BotCreate(BaseModel):
    """``POST /api/telegram/bots``. No field a token could travel in —
    ``extra="forbid"`` refuses one instead of dropping it."""

    model_config = ConfigDict(extra="forbid")

    key: str
    label: str | None = None
    transport: TransportKind = "polling"
    enabled: bool = True
    #: Defaults to :func:`default_token_secret`.
    token_secret: str | None = None
    #: A webhook bot's echo secret; defaults to
    #: :func:`default_webhook_secret` when the transport is ``webhook``.
    webhook_secret: str | None = None


class BotUpdate(BaseModel):
    """``PATCH /api/telegram/bots/{key}`` — every field optional, an omitted
    one keeps its value, and an explicit ``"label": null`` clears the label.
    The key itself is not editable: routes and grants address the bot by
    it, and so do agents' tool calls."""

    model_config = ConfigDict(extra="forbid")

    label: str | None = None
    transport: TransportKind | None = None
    enabled: bool | None = None
    token_secret: str | None = None
    webhook_secret: str | None = None


class GrantUpdate(BaseModel):
    """``PUT /api/telegram/grants/{profile}``: the bots and chats this profile
    may send to. ``*`` means every one; an empty list means none."""

    model_config = ConfigDict(extra="forbid")

    bots: list[str] = [CHAT_WILDCARD]
    chats: list[str] = [CHAT_WILDCARD]


def build_telegram_dashboard_router(
    runtime: TelegramRuntime,
    secrets: SecretPresence,
    *,
    config_path: Path | None = None,
    publish: Callable[[str, dict[str, Any]], None] | None = None,
) -> APIRouter:
    """The panel's routes over ``runtime``.

    Args:
        runtime: the running connector — its service's configuration and
            recorded outcomes, its pollers' state, its cached checks; and
            what every edit is applied to.
        secrets: the secret store the connector reads its tokens from,
            asked only whether a name is stored.
        config_path: the hub's ``config.yaml``, where an edit is written
            back. ``None`` mounts the panel read-only — no editing route
            exists at all, rather than one that applies an edit the next
            restart would silently revert.
        publish: called with :data:`EVENT_CONFIG_UPDATED` after each saved
            edit. ``None`` in tests; the edit works either way.
    """
    router = APIRouter(prefix=DASHBOARD_PREFIX, tags=["telegram"])
    service = runtime.service
    # One edit at a time: each is read-modify-write of the whole section.
    lock = asyncio.Lock()

    def _polling(key: str) -> PollingState | None:
        poller = runtime.pollers.get(key)
        if poller is None:
            return None
        task = runtime.tasks.get(key)
        return PollingState(
            running=task is not None and not task.done(),
            last_ok_at=poller.last_ok_at,
            last_error=poller.last_error,
            last_error_at=poller.last_error_at,
            consecutive_failures=poller.consecutive_failures,
        )

    def _bot(bot: TelegramBotConfig) -> BotStatus:
        webhook = bot.transport == "webhook" and bot.webhook_secret is not None
        return BotStatus(
            key=bot.key,
            label=bot.label or bot.key,
            configured_label=bot.label,
            transport=bot.transport,
            enabled=bot.enabled,
            token_secret=bot.token_secret,
            webhook_secret=bot.webhook_secret if webhook else None,
            token_stored=secrets.has(bot.token_secret),
            webhook_secret_stored=(
                secrets.has(bot.webhook_secret)
                if webhook and bot.webhook_secret is not None
                else None
            ),
            polling=_polling(bot.key),
            last_update_at=service.last_update_at(bot.key),
            last_check=runtime.last_checks.get(bot.key),
        )

    def _status(warnings: list[str] | None = None) -> TelegramStatus:
        settings = service.settings
        return TelegramStatus(
            bots=[_bot(bot) for bot in settings.bots],
            routes=[
                RouteStatus(
                    bot=route.bot,
                    chat=route.chat,
                    kind=route.destination.kind,
                    destination=route.destination.describe(),
                    target=route.destination,
                    senders=list(route.senders),
                )
                for route in service.routes.routes
            ],
            grants=list(settings.grants),
            recent=service.recent_messages(),
            vaults=sorted(service.vault_keys),
            messenger=service.has_messenger,
            session_routing=service.channels is not None,
            sessions=service.channels.sessions() if service.channels is not None else [],
            warnings=warnings if warnings is not None else runtime.startup_warnings(),
            editable=config_path is not None,
        )

    @router.get("/status", response_model=TelegramStatus)
    async def telegram_status() -> TelegramStatus:
        """Everything the panel shows, from memory — no Bot API call."""
        return _status()

    @router.post("/bots/{key}/check", response_model=BotStatus)
    async def check_telegram_bot(key: str) -> BotStatus:
        """``getMe`` now, for one bot. A refused token is a ``200`` whose
        ``last_check.ok`` is false — the check worked, the bot does not."""
        try:
            await runtime.check_bot(key)
        except UnknownBotError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        config = service.settings.bot(key)
        assert config is not None  # check_bot just resolved it
        return _bot(config)

    if config_path is None:
        return router
    path = config_path

    def _dump() -> dict[str, Any]:
        return service.settings.model_dump(mode="json")

    async def _save(
        request: Request, edited: dict[str, Any], *, subject: str, action: str, key: str
    ) -> TelegramStatus:
        """Validate ``edited`` as ``config.yaml`` would, write it, run it.

        Raises:
            HTTPException: ``400`` naming the problem — the schema's own
                message, or the dangling cross-reference; ``403`` when the
                edit changes who may approve a session's tool use
                (:func:`relay_approvals`) and no owner is signed in.
        """
        try:
            settings = TelegramSettings.model_validate(edited)
            settings.check_consistency()
            # A name the secret store would refuse is a token that can never
            # be stored — refused here, not at the first `PUT /api/secrets`.
            for bot in settings.bots:
                for name in (bot.token_secret, bot.webhook_secret):
                    if name is not None:
                        validate_secret_name(name)
        except (ValidationError, TelegramConfigError, SecretStoreError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=_one_line(exc)) from exc
        if relay_approvals(settings) != relay_approvals(service.settings):
            # Before anything is written: nothing changes without the owner.
            refuse_without_owner(request, _T("owner_only_relay"))
        persist_telegram_settings(path, settings)
        warnings = await runtime.apply_settings(settings)
        if publish is not None:
            publish(EVENT_CONFIG_UPDATED, {"subject": subject, "action": action, "key": key})
        return _status(warnings)

    def _bot_index(bots: list[dict[str, Any]], key: str) -> int:
        for index, bot in enumerate(bots):
            if bot["key"] == key:
                return index
        raise HTTPException(status_code=404, detail=_T("no_bot", key=key))

    def _route_key(bot: str, chat: str) -> tuple[str, str]:
        try:
            return bot, normalise_chat_ref(chat)
        except TelegramConfigError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def _route_index(routes: list[dict[str, Any]], bot: str, chat: str) -> int:
        wanted = _route_key(bot, chat)
        for index, route in enumerate(routes):
            if (route["bot"], route["chat"]) == wanted:
                return index
        raise HTTPException(status_code=404, detail=_T("no_rule", bot=bot, chat=chat))

    async def _pinned(body: TelegramRoute, saved_as: str | None = None) -> TelegramRoute:
        """``body`` with its chat named by the numeric id (issue #1391): a
        public ``@name`` can move to somebody else, who would then get the
        rule's messages. A rule saved with a name before keeps it while
        nobody can say which chat has it; a new one is refused."""
        if not body.chat.startswith("@"):
            return body
        chat_id = await service.chat_id_of(body.bot, body.chat)
        if chat_id is not None:
            return body.model_copy(update={"chat": chat_id})
        if body.chat == saved_as:
            return body
        raise HTTPException(status_code=400, detail=_T("chat_name_unknown", chat=body.chat))

    # ------------------------------------------------------------------ bots

    @router.post("/bots", response_model=TelegramStatus)
    async def create_telegram_bot(request: Request, body: BotCreate) -> TelegramStatus:
        """Add a bot. Its token is stored separately, by name."""
        async with lock:
            edited = _dump()
            if any(bot["key"] == body.key for bot in edited["bots"]):
                raise HTTPException(
                    status_code=409,
                    detail=_T("bot_exists", key=body.key),
                )
            webhook_secret = body.webhook_secret
            if body.transport == "webhook" and not webhook_secret:
                webhook_secret = default_webhook_secret(body.key)
            edited["bots"].append(
                {
                    "key": body.key,
                    "label": body.label or None,
                    "transport": body.transport,
                    "enabled": body.enabled,
                    "token_secret": body.token_secret or default_token_secret(body.key),
                    "webhook_secret": webhook_secret,
                }
            )
            return await _save(request, edited, subject="bot", action="created", key=body.key)

    @router.patch("/bots/{key}", response_model=TelegramStatus)
    async def update_telegram_bot(request: Request, key: str, body: BotUpdate) -> TelegramStatus:
        async with lock:
            edited = _dump()
            bot = edited["bots"][_bot_index(edited["bots"], key)]
            if "label" in body.model_fields_set:
                bot["label"] = body.label or None
            if body.enabled is not None:
                bot["enabled"] = body.enabled
            if body.token_secret:
                bot["token_secret"] = body.token_secret
            if body.transport is not None:
                bot["transport"] = body.transport
            if body.webhook_secret:
                bot["webhook_secret"] = body.webhook_secret
            if bot["transport"] == "webhook" and not bot.get("webhook_secret"):
                bot["webhook_secret"] = default_webhook_secret(key)
            if bot["transport"] == "polling":
                # A polling bot has no echo secret; keeping a stale name
                # would only show up as "cannot receive yet" in the panel.
                bot["webhook_secret"] = None
            return await _save(request, edited, subject="bot", action="updated", key=key)

    @router.delete("/bots/{key}", response_model=TelegramStatus)
    async def delete_telegram_bot(request: Request, key: str) -> TelegramStatus:
        """Remove a bot. Refused while a rule or a grant still names it —
        removing those is a decision about where messages go, and the
        operator makes it, not a cascade. Its stored token is left in the
        secret store."""
        async with lock:
            edited = _dump()
            index = _bot_index(edited["bots"], key)
            rules = [f"{r['bot']}/{r['chat']}" for r in edited["routes"] if r["bot"] == key]
            grants = [g["profile"] for g in edited["grants"] if key in g["bots"]]
            if rules or grants:
                named = []
                if rules:
                    named.append(_T("used_rules", rules=", ".join(rules)))
                if grants:
                    named.append(_T("used_grants", profiles=", ".join(grants)))
                raise HTTPException(
                    status_code=409,
                    detail=_T("bot_in_use", key=key, named=_T("used_and").join(named)),
                )
            del edited["bots"][index]
            return await _save(request, edited, subject="bot", action="deleted", key=key)

    # ---------------------------------------------------------------- routes

    @router.post("/routes", response_model=TelegramStatus)
    async def create_telegram_route(request: Request, body: TelegramRoute) -> TelegramStatus:
        """Add a rule. ``body`` is already a validated rule: its chat is
        normalised and its destination has the fields its kind needs."""
        body = await _pinned(body)
        async with lock:
            edited = _dump()
            if any((r["bot"], r["chat"]) == (body.bot, body.chat) for r in edited["routes"]):
                raise HTTPException(
                    status_code=409,
                    detail=_T("rule_exists_one_chat", bot=body.bot, chat=body.chat),
                )
            edited["routes"].append(body.model_dump(mode="json"))
            return await _save(
                request, edited, subject="route", action="created", key=f"{body.bot}/{body.chat}"
            )

    @router.put("/routes/{bot}/{chat}", response_model=TelegramStatus)
    async def replace_telegram_route(
        request: Request, bot: str, chat: str, body: TelegramRoute
    ) -> TelegramStatus:
        """Replace one rule — its bot and chat may change too."""
        same_bot = body.bot == bot
        body = await _pinned(body, saved_as=_route_key(bot, chat)[1] if same_bot else None)
        async with lock:
            edited = _dump()
            index = _route_index(edited["routes"], bot, chat)
            clash = any(
                (r["bot"], r["chat"]) == (body.bot, body.chat)
                for i, r in enumerate(edited["routes"])
                if i != index
            )
            if clash:
                raise HTTPException(
                    status_code=409,
                    detail=_T("rule_exists", bot=body.bot, chat=body.chat),
                )
            edited["routes"][index] = body.model_dump(mode="json")
            return await _save(
                request, edited, subject="route", action="updated", key=f"{body.bot}/{body.chat}"
            )

    @router.delete("/routes/{bot}/{chat}", response_model=TelegramStatus)
    async def delete_telegram_route(request: Request, bot: str, chat: str) -> TelegramStatus:
        async with lock:
            edited = _dump()
            index = _route_index(edited["routes"], bot, chat)
            removed = edited["routes"].pop(index)
            return await _save(
                request,
                edited,
                subject="route",
                action="deleted",
                key=f"{removed['bot']}/{removed['chat']}",
            )

    # ---------------------------------------------------------------- grants

    @router.put("/grants/{profile}", response_model=TelegramStatus)
    async def put_telegram_grant(
        request: Request, profile: str, body: GrantUpdate
    ) -> TelegramStatus:
        """Say which bots and chats one MCP profile may send to.

        The curator is refused: its profile never carries the Telegram
        tools (``ProfileConfig`` refuses the flag), so a grant for it could
        only ever be a mistake waiting for that fence to move. A profile
        path that does not exist (yet) is accepted — a grant can be written
        ahead of the profile, the same pre-declaration ``gateway:`` allows
        for a vault.
        """
        if service.fence is not None and service.fence.covers(profile):
            raise HTTPException(
                status_code=400,
                detail="a palaia agent sends only to the chats in its reports_to and the chat "
                "that wrote to it; it takes no grant. Fix: change the agent's reports_to.",
            )
        if profile in MODEL_SESSION_PROFILE_PATHS:
            raise HTTPException(
                status_code=400,
                detail=_T("curator_no_telegram"),
            )
        async with lock:
            edited = _dump()
            grant = {"profile": profile, "bots": body.bots, "chats": body.chats}
            existing = [i for i, g in enumerate(edited["grants"]) if g["profile"] == profile]
            if existing:
                edited["grants"][existing[0]] = grant
                action = "updated"
            else:
                edited["grants"].append(grant)
                action = "created"
            return await _save(request, edited, subject="grant", action=action, key=profile)

    @router.delete("/grants/{profile}", response_model=TelegramStatus)
    async def delete_telegram_grant(request: Request, profile: str) -> TelegramStatus:
        """Remove a profile's grant — which makes it default-deny again."""
        async with lock:
            edited = _dump()
            kept = [g for g in edited["grants"] if g["profile"] != profile]
            if len(kept) == len(edited["grants"]):
                raise HTTPException(status_code=404, detail=_T("no_grant", profile=profile))
            edited["grants"] = kept
            return await _save(request, edited, subject="grant", action="deleted", key=profile)

    return router


_T = define_messages(
    "telegram_dashboard_api",
    {
        "en": {
            "no_bot": "no Telegram bot is configured as {key!r}",
            "no_rule": "no Telegram rule is configured for {bot}/{chat}",
            "bot_exists": (
                "a Telegram bot is already configured as {key!r}. "
                "Fix: edit that one, or choose another key."
            ),
            "used_rules": "rule(s) {rules}",
            "used_grants": "the grant(s) of tool set(s) {profiles}",
            "used_and": " and ",
            "bot_in_use": (
                "Telegram bot {key!r} is still used by {named}. "
                "Fix: remove those first — or switch the bot off instead, which "
                "keeps them."
            ),
            "rule_exists_one_chat": (
                "a rule for {bot}/{chat} already exists; one chat "
                "has one destination. Fix: edit that rule instead."
            ),
            "rule_exists": (
                "a rule for {bot}/{chat} already exists. Fix: edit or remove that rule first."
            ),
            "curator_no_telegram": (
                "the curator's tool set can never send to Telegram, so it "
                "takes no grant. Fix: grant a tool set your agents connect with."
            ),
            "no_grant": "tool set {profile!r} has no Telegram grant",
            "owner_only_relay": (
                "Only a signed-in owner can change who may approve a Claude Code "
                "session's tool use from Telegram, and nobody is signed in to this "
                "dashboard: without sign-in, anyone on your network could let someone "
                "run commands on that computer. Fix: turn on sign-in in Settings › "
                "Access & sign-in, then sign in."
            ),
            "chat_name_unknown": (
                "palaia can't tell which chat has the name {chat} now, and a name can move to "
                "another chat. Fix: write to the bot in that chat, then choose the chat from the "
                "list, or enter its number."
            ),
        },
        "de": {
            "no_bot": "Es ist kein Telegram-Bot als {key!r} eingerichtet.",
            "no_rule": "Für {bot}/{chat} ist keine Telegram-Regel eingerichtet.",
            "bot_exists": (
                "Ein Telegram-Bot ist schon als {key!r} eingerichtet. Ändere diesen oder wähl "
                "einen anderen Schlüssel."
            ),
            "used_rules": "die Regel(n) {rules}",
            "used_grants": "die Freigabe(n) des Tool-Sets bzw. der Tool-Sets {profiles}",
            "used_and": " und ",
            "bot_in_use": (
                "Der Telegram-Bot {key!r} wird noch von {named} verwendet. Entferne diese "
                "zuerst — oder schalte den Bot stattdessen aus, dann bleiben sie erhalten."
            ),
            "rule_exists_one_chat": (
                "Für {bot}/{chat} gibt es schon eine Regel; ein Chat hat genau ein Ziel. "
                "Ändere stattdessen diese Regel."
            ),
            "rule_exists": (
                "Für {bot}/{chat} gibt es schon eine Regel. Ändere oder entferne zuerst diese "
                "Regel."
            ),
            "curator_no_telegram": (
                "Das Tool-Set des Kurators kann nie an Telegram senden, deshalb bekommt es keine "
                "Freigabe. Gib stattdessen ein Tool-Set frei, mit dem sich deine Agenten "
                "verbinden."
            ),
            "no_grant": "Das Tool-Set {profile!r} hat keine Telegram-Freigabe.",
            "owner_only_relay": (
                "Nur ein angemeldeter Inhaber kann ändern, wer die Tool-Nutzung "
                "einer Claude-Code-Sitzung aus Telegram freigeben darf, und in diesem "
                "Dashboard ist niemand angemeldet: Ohne Anmeldung könnte jeder in deinem "
                "Netzwerk jemanden Befehle auf diesem Computer ausführen lassen. Lösung: "
                "schalte die Anmeldung unter Einstellungen › Zugang & Anmeldung ein und "
                "melde dich dann an."
            ),
            "chat_name_unknown": (
                "palaia kann nicht feststellen, welcher Chat jetzt den Namen {chat} hat, und ein "
                "Name kann an einen anderen Chat übergehen. Schreib dem Bot in diesem Chat und "
                "wähl den Chat dann aus der Liste, oder gib seine Nummer ein."
            ),
        },
        "es": {
            "no_bot": "No hay ningún bot de Telegram configurado como {key!r}.",
            "no_rule": "No hay ninguna regla de Telegram configurada para {bot}/{chat}.",
            "bot_exists": (
                "Ya hay un bot de Telegram configurado como {key!r}. Edita ese o elige otra clave."
            ),
            "used_rules": "la(s) regla(s) {rules}",
            "used_grants": "el/los permiso(s) del/de los conjunto(s) de herramientas {profiles}",
            "used_and": " y ",
            "bot_in_use": (
                "El bot de Telegram {key!r} aún lo usan {named}. Quita eso primero, o apaga "
                "el bot en su lugar, que lo conserva."
            ),
            "rule_exists_one_chat": (
                "Ya existe una regla para {bot}/{chat}; un chat tiene un solo destino. Edita "
                "esa regla en su lugar."
            ),
            "rule_exists": (
                "Ya existe una regla para {bot}/{chat}. Edita o quita primero esa regla."
            ),
            "curator_no_telegram": (
                "El conjunto de herramientas del curador nunca puede enviar a Telegram, así "
                "que no admite permisos. Da el permiso a un conjunto de herramientas con el "
                "que se conecten tus agentes."
            ),
            "no_grant": (
                "El conjunto de herramientas {profile!r} no tiene ningún permiso de Telegram."
            ),
            "owner_only_relay": (
                "Solo un propietario con sesión iniciada puede cambiar quién puede aprobar "
                "desde Telegram el uso de herramientas de una sesión de Claude Code, y "
                "nadie ha iniciado sesión en este panel: sin inicio de sesión, cualquiera "
                "de tu red podría dejar que alguien ejecute órdenes en ese ordenador. "
                "Solución: activa el inicio de sesión en Ajustes › Acceso e inicio de "
                "sesión y luego inicia sesión."
            ),
            "chat_name_unknown": (
                "palaia no puede saber qué chat tiene ahora el nombre {chat}, y un nombre puede "
                "pasar a otro chat. Escribe al bot en ese chat y luego elige el chat en la "
                "lista, o escribe su número."
            ),
        },
        "fr": {
            "no_bot": "Aucun bot Telegram n'est configuré sous {key!r}.",
            "no_rule": "Aucune règle Telegram n'est configurée pour {bot}/{chat}.",
            "bot_exists": (
                "Un bot Telegram est déjà configuré sous {key!r}. Modifie celui-là ou choisis "
                "une autre clé."
            ),
            "used_rules": "la ou les règles {rules}",
            "used_grants": (
                "l'autorisation ou les autorisations du ou des jeux d'outils {profiles}"
            ),
            "used_and": " et ",
            "bot_in_use": (
                "Le bot Telegram {key!r} est encore utilisé par {named}. Retire d'abord "
                "ceux-ci, ou désactive plutôt le bot, ce qui les conserve."
            ),
            "rule_exists_one_chat": (
                "Une règle pour {bot}/{chat} existe déjà ; une conversation n'a qu'une "
                "destination. Modifie plutôt cette règle."
            ),
            "rule_exists": (
                "Une règle pour {bot}/{chat} existe déjà. Modifie ou retire d'abord cette règle."
            ),
            "curator_no_telegram": (
                "Le jeu d'outils du curateur ne peut jamais envoyer vers Telegram, donc il n'a "
                "pas d'autorisation. Autorise plutôt un jeu d'outils avec lequel tes agents se "
                "connectent."
            ),
            "no_grant": "Le jeu d'outils {profile!r} n'a aucune autorisation Telegram.",
            "owner_only_relay": (
                "Seul un propriétaire connecté peut changer qui peut approuver depuis "
                "Telegram l'utilisation d'outils d'une session Claude Code, et personne "
                "n'est connecté à ce tableau de bord : sans connexion, n'importe qui sur "
                "ton réseau pourrait laisser quelqu'un exécuter des commandes sur cet "
                "ordinateur. Solution : active la connexion dans Réglages › Accès et "
                "connexion, puis connecte-toi."
            ),
            "chat_name_unknown": (
                "palaia ne peut pas savoir quel chat porte maintenant le nom {chat}, et un nom "
                "peut passer à un autre chat. Écris au bot dans ce chat, puis choisis le chat "
                "dans la liste, ou saisis son numéro."
            ),
        },
        "it": {
            "no_bot": "Nessun bot Telegram è configurato come {key!r}.",
            "no_rule": "Nessuna regola Telegram è configurata per {bot}/{chat}.",
            "bot_exists": (
                "Un bot Telegram è già configurato come {key!r}. Modifica quello oppure "
                "scegli un'altra chiave."
            ),
            "used_rules": "la o le regole {rules}",
            "used_grants": (
                "l'autorizzazione o le autorizzazioni del o dei set di strumenti {profiles}"
            ),
            "used_and": " e ",
            "bot_in_use": (
                "Il bot Telegram {key!r} è ancora usato da {named}. Rimuovi prima quelli "
                "oppure spegni invece il bot, che li conserva."
            ),
            "rule_exists_one_chat": (
                "Esiste già una regola per {bot}/{chat}; una chat ha una sola destinazione. "
                "Modifica invece quella regola."
            ),
            "rule_exists": (
                "Esiste già una regola per {bot}/{chat}. Modifica o rimuovi prima quella regola."
            ),
            "curator_no_telegram": (
                "Il set di strumenti del curatore non può mai inviare a Telegram, quindi non "
                "ha autorizzazioni. Autorizza invece un set di strumenti con cui si collegano "
                "i tuoi agenti."
            ),
            "no_grant": "Il set di strumenti {profile!r} non ha nessuna autorizzazione Telegram.",
            "owner_only_relay": (
                "Solo un proprietario che ha effettuato l'accesso può cambiare chi può "
                "approvare da Telegram l'uso degli strumenti di una sessione di Claude "
                "Code, e nessuno ha effettuato l'accesso a questa dashboard: senza "
                "accesso, chiunque nella tua rete potrebbe far eseguire comandi a "
                "qualcuno su quel computer. Soluzione: attiva l'accesso in Impostazioni › "
                "Accesso e login, poi accedi."
            ),
            "chat_name_unknown": (
                "palaia non riesce a capire quale chat ha ora il nome {chat}, e un nome può "
                "passare a un'altra chat. Scrivi al bot in quella chat, poi scegli la chat "
                "dall'elenco, oppure inserisci il suo numero."
            ),
        },
    },
)


def _one_line(exc: Exception) -> str:
    """A validation failure as the editor shows it: pydantic's messages
    without its URLs and input echoes, or the config error's own words."""
    if isinstance(exc, ValidationError):
        parts = []
        for error in exc.errors(include_url=False, include_input=False):
            where = ".".join(str(part) for part in error.get("loc", ()))
            message = str(error.get("msg", "")).removeprefix("Value error, ")
            parts.append(f"{where}: {message}" if where else message)
        return "; ".join(parts) or str(exc)
    return str(exc)


__all__ = [
    "DASHBOARD_PREFIX",
    "EVENT_CONFIG_UPDATED",
    "BotCreate",
    "BotStatus",
    "BotUpdate",
    "GrantUpdate",
    "PollingState",
    "RouteStatus",
    "SecretPresence",
    "TelegramStatus",
    "build_telegram_dashboard_router",
    "default_token_secret",
    "default_webhook_secret",
    "persist_telegram_settings",
    "relay_approvals",
    "relay_secret_names",
    "render_telegram_section",
]
