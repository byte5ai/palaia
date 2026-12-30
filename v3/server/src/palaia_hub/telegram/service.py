"""The Telegram connector's one service (issue #411): route inbound, fence
outbound, and never hold a token.

**Inbound** — :meth:`TelegramService.handle_update` is the single entry point
for both transports. The poller and the webhook route differ only in how an
update reaches this method; everything after that (normalise → resolve →
dispatch → emit) is one path, so "long polling and webhook mode behave the
same" is a property of the code rather than a promise in the docs.

**Destinations are protocols, not imports.** The connector talks to the
messenger and to a vault through :class:`MessengerSink` and
:class:`InboxSink` — two-method structural types a test satisfies with a
five-line fake. It deliberately does not import
:class:`~palaia_hub.messenger.service.MessengerService` or the vault engine:
this package must stay cheap to import and trivial to test, and a connector
that reached into three subsystems directly would be neither. (The one
concrete import is :data:`~palaia_hub.messenger.models.MAX_BODY_BYTES` — a
number, from a module that is pure pydantic, and the alternative was
duplicating a cap that must not drift.)

**Outbound is default-deny.** Every send/edit/delete names the calling
gateway profile, and a profile with no
:class:`~palaia_hub.telegram.models.TelegramGrant` is refused *by name*
rather than silently allowed. Edit and delete additionally require the
message to be one this hub sent (:class:`SentLedger`) — Telegram would let
a bot that administrates a group delete a member's message, and group
moderation is explicitly out of scope.

**The token never lands here either.** :attr:`TelegramService._secrets` is a
reader, not a cache: a token is fetched for the duration of one API call and
dropped. Nothing in this module logs one, and nothing puts one in a result —
:class:`~palaia_hub.telegram.models.SentMessage` has no field it could go
in, exactly as ``upstream.api``'s listing model has none for an upstream
credential.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict, deque
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from ..i18n import Text, define_messages, pick_locale, reason_of
from ..messenger.models import MAX_BODY_BYTES, MessengerError
from .api import BotApi, TelegramApiError, summary_line
from .channels import (
    ChannelError,
    ChannelInbox,
    ChannelInfo,
    ChannelMessage,
    ChannelPrompted,
    ChannelSupersededError,
    RelayChat,
    RelayDelivery,
    RelayRecipients,
    SessionChannels,
    SessionDirectory,
    channel_name,
)
from .models import (
    ALLOWED_UPDATES,
    DEFAULT_RECENT_SIZE,
    DEFAULT_SENT_LEDGER_SIZE,
    MAX_MESSAGE_CHARS,
    ChatInfo,
    DeletedMessage,
    DispatchOutcome,
    InboundMessage,
    MessageRefusedError,
    MessageTooLongError,
    MissingSecretError,
    NotOurMessageError,
    NotPermittedError,
    RecentMessage,
    SentMessage,
    TelegramBotConfig,
    TelegramDestination,
    TelegramError,
    TelegramGrant,
    TelegramSettings,
    UnknownBotError,
    normalise_chat_ref,
)
from .routing import RoutingTable
from .updates import normalise_update

#: How many chats' public @names :class:`TelegramService` remembers.
CHAT_NAME_CAPACITY = 1024

logger = logging.getLogger("palaia_hub.telegram.service")

#: Emitted for every inbound message, routed or not. Carries
#: :meth:`~palaia_hub.telegram.models.InboundMessage.metadata` — never the
#: text. See that method's docstring for why.
EVENT_RECEIVED = "telegram.message.received"

#: Emitted when no route claims a message. Carries the chat keys that *would*
#: have matched, so writing the missing rule is copy-and-paste.
EVENT_DROPPED = "telegram.message.dropped"

#: Emitted for every message an agent (or a destination) sends out.
EVENT_SENT = "telegram.message.sent"

#: Emitted by a ``kind: event`` route, and **only** by one. The one event in
#: this vocabulary that carries the message text, because an operator who
#: writes that route is asking for exactly that — see
#: :meth:`TelegramService._dispatch_event`.
EVENT_ROUTED = "telegram.routed"

#: Emitted when a polling bot's state first becomes known and whenever it
#: then moves between ``ok`` and ``failing`` (issue #439) — by
#: :class:`~palaia_hub.telegram.poller.LongPoller`, through
#: :meth:`TelegramService.publish_bot_state`. Once per transition, so the
#: dashboard's panel turns green or red live without polling for it.
EVENT_BOT_STATE = "telegram.bot.state"

#: Emitted once a message's outcome is recorded for the dashboard (issue
#: #439): the received metadata plus ``routed``/``destination``/
#: ``delivered`` — never the text, never an exception's words. It is the
#: panel's "the recent list changed" signal, and it comes *after* the
#: delivery, however slow, which :data:`EVENT_RECEIVED` cannot promise.
EVENT_HANDLED = "telegram.message.handled"

#: How many characters of a message's first line become a messenger
#: envelope's subject before it is elided.
SUBJECT_PREVIEW_CHARS = 80

#: palaia tells one chat the same thing about itself at most this often.
SAME_ANSWER_SECONDS = 600.0

#: The :meth:`~palaia_hub.telegram.models.InboundMessage.metadata` keys a
#: :class:`~palaia_hub.telegram.models.RecentMessage` keeps — which chat,
#: which message, how long. Not the sender: the panel answers "where did it
#: go", not "who said what".
_RECENT_METADATA_KEYS = (
    "bot",
    "chat_id",
    "chat_type",
    "chat_username",
    "message_id",
    "text_chars",
)


_T = define_messages(
    "telegram_service",
    {
        "en": {
            "unknown_bot": (
                "no Telegram bot named {key!r} is available. Fix: use one of "
                "{available} — the bot key is the hub's "
                "own name for it (telegram.bots[].key in config.yaml), not the "
                "bot's Telegram username."
            ),
            "none_configured": "(none configured)",
            "token_missing": (
                "Telegram bot {key!r} names the secret "
                "{secret!r}, and the secret store holds nothing under "
                "that name. Fix: store the bot token with "
                "`PUT /api/secrets/{secret}`. The token never goes in "
                "config.yaml."
            ),
            "no_sender": (
                "The message names no sender, and this rule accepts only certain people."
            ),
            "not_listed": (
                "Telegram user {id} is not among the people this rule accepts. To let them write "
                "here, add their id to the rule under Only these people."
            ),
            "delivery_failed": (
                "palaia could not hand it over ({kind}). The server's log has the details."
            ),
            "no_agents": "This server runs no palaia agents. Choose another recipient in the rule.",
            "no_messenger": (
                "palaia runs without its messenger here. Choose another recipient in the rule."
            ),
            "no_memory": "The memory {memory} does not exist. Choose another one in the rule.",
            "no_targets": (
                "This server has no external agents. Choose another recipient in the rule."
            ),
            "no_target": (
                "The external agent {target} does not exist. Add it, or choose another recipient "
                "in the rule."
            ),
            "target_failing": "The external agent {target} does not take messages",
            "chat_failed": "{name} could not take your message. The owner of this palaia sees why.",
        },
        "de": {
            "unknown_bot": (
                "Es ist kein Telegram-Bot namens {key!r} verfügbar. Nimm einen von "
                "{available} — der Bot-Schlüssel ist der hub-eigene Name für den Bot "
                "(telegram.bots[].key in der config.yaml), nicht sein Telegram-Benutzername."
            ),
            "none_configured": "(keiner eingerichtet)",
            "token_missing": (
                "Der Telegram-Bot {key!r} nennt das Geheimnis {secret!r}, aber der "
                "Geheimnisspeicher enthält unter diesem Namen nichts. Speichere das Bot-Token "
                "mit `PUT /api/secrets/{secret}`. Das Token kommt nie in die config.yaml."
            ),
            "no_sender": (
                "Die Nachricht nennt keinen Absender, und diese Regel nimmt nur bestimmte "
                "Personen an."
            ),
            "not_listed": (
                "Telegram-Nutzer {id} gehört nicht zu den Personen, die diese Regel annimmt. Wer "
                "hier schreiben darf, kommt mit seiner ID in die Regel, unter Nur diese Personen."
            ),
            "delivery_failed": (
                "palaia konnte sie nicht übergeben ({kind}). Einzelheiten stehen im Protokoll "
                "des Servers."
            ),
            "no_agents": (
                "Auf diesem Server laufen keine palaia-Agenten. Wähl in der Regel einen anderen "
                "Empfänger."
            ),
            "no_messenger": (
                "palaia läuft hier ohne seinen Messenger. Wähl in der Regel einen anderen "
                "Empfänger."
            ),
            "no_memory": "Das Gedächtnis {memory} gibt es nicht. Wähl in der Regel ein anderes.",
            "no_targets": (
                "Dieser Server hat keine externen Agenten. Wähl in der Regel einen anderen "
                "Empfänger."
            ),
            "no_target": (
                "Den externen Agenten {target} gibt es nicht. Leg ihn an oder wähl in der Regel "
                "einen anderen Empfänger."
            ),
            "target_failing": "Der externe Agent {target} nimmt keine Nachrichten an",
            "chat_failed": (
                "{name} konnte deine Nachricht nicht annehmen. Wem dieses palaia gehört, sieht "
                "den Grund."
            ),
        },
        "es": {
            "unknown_bot": (
                "No hay ningún bot de Telegram llamado {key!r} disponible. Usa uno de "
                "{available}: la clave del bot es el nombre que le da el hub "
                "(telegram.bots[].key en config.yaml), no su nombre de usuario de Telegram."
            ),
            "none_configured": "(ninguno configurado)",
            "token_missing": (
                "El bot de Telegram {key!r} nombra el secreto {secret!r}, pero el almacén de "
                "secretos no guarda nada con ese nombre. Guarda el token del bot con "
                "`PUT /api/secrets/{secret}`. El token nunca va en config.yaml."
            ),
            "no_sender": (
                "El mensaje no indica remitente, y esta regla solo acepta a ciertas personas."
            ),
            "not_listed": (
                "El usuario de Telegram {id} no está entre las personas que acepta esta regla. "
                "Para que pueda escribir aquí, añade su ID a la regla, en Solo estas personas."
            ),
            "delivery_failed": (
                "palaia no pudo entregarlo ({kind}). Los detalles están en el registro del "
                "servidor."
            ),
            "no_agents": (
                "Este servidor no ejecuta agentes de palaia. Elige otro destinatario en la regla."
            ),
            "no_messenger": (
                "palaia funciona aquí sin su mensajería. Elige otro destinatario en la regla."
            ),
            "no_memory": "La memoria {memory} no existe. Elige otra en la regla.",
            "no_targets": (
                "Este servidor no tiene agentes externos. Elige otro destinatario en la regla."
            ),
            "no_target": (
                "El agente externo {target} no existe. Añádelo o elige otro destinatario en la "
                "regla."
            ),
            "target_failing": "El agente externo {target} no acepta mensajes",
            "chat_failed": (
                "{name} no pudo recibir tu mensaje. Quien administra este palaia ve el motivo."
            ),
        },
        "fr": {
            "unknown_bot": (
                "Aucun bot Telegram nommé {key!r} n'est disponible. Utilise l'un de "
                "{available} : la clé du bot est le nom que le hub lui donne "
                "(telegram.bots[].key dans config.yaml), pas son nom d'utilisateur Telegram."
            ),
            "none_configured": "(aucun configuré)",
            "token_missing": (
                "Le bot Telegram {key!r} nomme le secret {secret!r}, mais le stockage de "
                "secrets ne contient rien sous ce nom. Enregistre le jeton du bot avec "
                "`PUT /api/secrets/{secret}`. Le jeton ne va jamais dans config.yaml."
            ),
            "no_sender": (
                "Le message n'indique pas d'expéditeur, et cette règle n'accepte que certaines "
                "personnes."
            ),
            "not_listed": (
                "L'utilisateur Telegram {id} ne fait pas partie des personnes que cette règle "
                "accepte. Pour l'autoriser à écrire ici, ajoute son identifiant à la règle, sous "
                "Seulement ces personnes."
            ),
            "delivery_failed": (
                "palaia n'a pas pu le transmettre ({kind}). Les détails sont dans le journal du "
                "serveur."
            ),
            "no_agents": (
                "Ce serveur ne fait tourner aucun agent palaia. Choisis un autre destinataire "
                "dans la règle."
            ),
            "no_messenger": (
                "palaia fonctionne ici sans sa messagerie. Choisis un autre destinataire dans la "
                "règle."
            ),
            "no_memory": "La mémoire {memory} n'existe pas. Choisis-en une autre dans la règle.",
            "no_targets": (
                "Ce serveur n'a aucun agent externe. Choisis un autre destinataire dans la règle."
            ),
            "no_target": (
                "L'agent externe {target} n'existe pas. Ajoute-le, ou choisis un autre "
                "destinataire dans la règle."
            ),
            "target_failing": "L'agent externe {target} n'accepte pas les messages",
            "chat_failed": (
                "{name} n'a pas pu recevoir ton message. La personne qui gère ce palaia en voit "
                "la raison."
            ),
        },
        "it": {
            "unknown_bot": (
                "Nessun bot Telegram chiamato {key!r} è disponibile. Usa uno tra {available}: "
                "la chiave del bot è il nome che l'hub gli dà (telegram.bots[].key in "
                "config.yaml), non il suo nome utente Telegram."
            ),
            "none_configured": "(nessuno configurato)",
            "token_missing": (
                "Il bot Telegram {key!r} indica il segreto {secret!r}, ma l'archivio dei "
                "segreti non contiene nulla con quel nome. Salva il token del bot con "
                "`PUT /api/secrets/{secret}`. Il token non va mai in config.yaml."
            ),
            "no_sender": (
                "Il messaggio non indica un mittente, e questa regola accetta solo certe persone."
            ),
            "not_listed": (
                "L'utente Telegram {id} non è tra le persone che questa regola accetta. Per "
                "farle scrivere qui, aggiungi il loro ID alla regola, sotto Solo queste persone."
            ),
            "delivery_failed": (
                "palaia non è riuscita a passarlo ({kind}). I dettagli sono nel registro del "
                "server."
            ),
            "no_agents": (
                "Questo server non esegue agenti di palaia. Scegli un altro destinatario nella "
                "regola."
            ),
            "no_messenger": (
                "Qui palaia funziona senza la sua messaggistica. Scegli un altro destinatario "
                "nella regola."
            ),
            "no_memory": "La memoria {memory} non esiste. Scegline un'altra nella regola.",
            "no_targets": (
                "Questo server non ha agenti esterni. Scegli un altro destinatario nella regola."
            ),
            "no_target": (
                "L'agente esterno {target} non esiste. Aggiungilo, oppure scegli un altro "
                "destinatario nella regola."
            ),
            "target_failing": "L'agente esterno {target} non accetta messaggi",
            "chat_failed": (
                "{name} non ha potuto ricevere il tuo messaggio. Chi gestisce questo palaia ne "
                "vede il motivo."
            ),
        },
    },
)


def _clipped(detail: str | Text) -> str | Text:
    """palaia's own words as they are; any other line scrubbed and cut short."""
    return detail if isinstance(detail, Text) else summary_line(detail)


class SecretReader(Protocol):
    """The one method the connector needs of the encrypted secret store.

    A protocol rather than :class:`palaia_hub.upstream.secrets.SecretStore`
    itself so a test never touches a Fernet key or a SQLite file to assert
    something about routing.
    """

    def get(self, name: str) -> str | None:
        """The stored secret's value, or ``None`` if there is no such entry."""
        ...


def _update_id(message: InboundMessage) -> str:
    """One Telegram update's durable id: a redelivered update keeps it (so
    its receiver takes it once), every edit of a message is an update of its
    own and gets its own."""
    edited = "-edited" if message.edited else ""
    return (
        f"palaia-telegram-{message.bot}-{message.chat_ref}-{message.message_id}{edited}"
        f"-u{message.update_id}"
    )


class MessengerSink(Protocol):
    """What a ``kind: messenger`` destination needs of the messenger.

    Matches :meth:`palaia_hub.messenger.service.MessengerService.send_as_owner`
    structurally. *As the owner* is the right sender for a relayed Telegram
    message and not a shortcut: the human wrote it, and the human has no
    SPEC-402 session handle to speak from.
    """

    async def send_as_owner(
        self,
        *,
        message_type: Any,
        to: str,
        subject: str,
        body: str = "",
        urgency: Any = "normal",
        expects_reply: bool = False,
        refs: list[str] | None = None,
        reply_to: str | None = None,
        ttl_seconds: float | None = None,
        readable_vaults: frozenset[str] | None = None,
        delivery: str = "",
    ) -> Any: ...


class InboxSink(Protocol):
    """What a ``kind: inbox`` destination needs of a vault: the zero-friction
    capture the format spec's §7 ``inbox/`` already exists for."""

    async def capture(
        self,
        *,
        what_it_concerns: str,
        why_keep: str,
        content: str,
        source: str | None = None,
    ) -> Any: ...


class AgentSink(Protocol):
    """Where a ``kind: agent`` route delivers (SPEC-704): the agent service."""

    async def on_telegram_message(self, agents: list[str], message: InboundMessage) -> str: ...

    def exists(self, name: str) -> bool: ...


class TargetRouteError(TelegramError):
    """A ``kind: target`` route cannot hand its message on (issue #1103).
    Its words are written here and never quote the message, so the
    dashboard's recent list may show them as they are."""


class HandOverOutcome(Protocol):
    """Whether a target took a rule's message (issue #1155): decided before
    the call is made, so a refusal (switched off, an hourly limit used up)
    is reported as not delivered."""

    @property
    def accepted(self) -> bool: ...

    @property
    def detail(self) -> str | Text: ...

    @property
    def duplicate(self) -> bool: ...


class TargetSink(Protocol):
    """Where a ``kind: target`` route delivers (issue #1103): the agent
    targets, :class:`palaia_hub.targets.service.TargetService` structurally.
    Primitive arguments only, so this package imports nothing of it."""

    def can_reply(self, name: str) -> bool: ...

    def exists(self, name: str) -> bool: ...

    def hand_over(
        self,
        name: str,
        *,
        text: str,
        source: str,
        conversation: str,
        call_id: str,
        reply_hint: str,
        rule: str,
        rule_limit: int | None,
        on_reply: Any = None,
        on_failure: Any = None,
        on_success: Any = None,
    ) -> HandOverOutcome: ...


class OutboundFence(Protocol):
    """Decides outbound sends for the profiles it covers, instead of a grant.

    SPEC-704: a palaia agent's profile may send only to its ``reports_to``
    chats and the chat that wrote to it, within a daily cap — rules of the
    agent's run, which no static grant can express.
    """

    def covers(self, profile: str) -> bool: ...

    def check(self, profile: str, bot: str, chat: str) -> None:
        """Raise :class:`NotPermittedError` when ``profile`` may not send there."""

    def reserve(self, profile: str, bot: str, chat: str) -> None:
        """Check a send and take what it counts against before it goes out
        (raise :class:`NotPermittedError` when nothing is left)."""

    def release(self, profile: str, bot: str, chat: str) -> None:
        """Give back what :meth:`reserve` took: the send clearly failed."""

    def sent(self, profile: str, bot: str, chat: str) -> None:
        """Count one message ``profile`` sent there."""

    def chats(self, profile: str) -> list[ChatInfo]: ...


class SentLedger:
    """The message ids this hub sent, so edit/delete can be fenced to them.

    Bounded and in-memory on purpose. Bounded, because an unbounded map keyed
    by every message a chatty bot ever sent is a slow leak; in-memory,
    because the fence it backs is a *narrowing* — losing an entry costs an
    agent the ability to edit an old message of its own, which is a refusal
    with a clear reason, not a security hole. Persisting it is a named
    follow-up, not a silent omission.
    """

    def __init__(self, capacity: int = DEFAULT_SENT_LEDGER_SIZE) -> None:
        self._capacity = max(1, capacity)
        self._entries: OrderedDict[tuple[str, int, int], str] = OrderedDict()
        #: ``(bot, "@name")`` → the numeric chat id that ``@name`` turned out
        #: to be. Learned from a send's own reply, so an agent that addressed
        #: a channel by name can edit or delete through the same name it
        #: sent with instead of having to carry the id back.
        self._aliases: dict[tuple[str, str], int] = {}

    def record(
        self, *, bot: str, chat_id: int, message_id: int, profile: str, alias: str | None = None
    ) -> None:
        key = (bot, chat_id, message_id)
        self._entries[key] = profile
        self._entries.move_to_end(key)
        while len(self._entries) > self._capacity:
            self._entries.popitem(last=False)
        if alias:
            self._aliases[(bot, alias)] = chat_id

    def chat_id_for(self, *, bot: str, chat_ref: str) -> int | None:
        """``chat_ref`` as a numeric chat id: itself when it is one, else the
        id a previous send through ``bot`` proved it to be."""
        if chat_ref.lstrip("-").isdigit():
            return int(chat_ref)
        return self._aliases.get((bot, chat_ref))

    def sender_of(self, *, bot: str, chat_id: int, message_id: int) -> str | None:
        """The profile that sent this message, or ``None`` if we did not."""
        return self._entries.get((bot, chat_id, message_id))

    def forget(self, *, bot: str, chat_id: int, message_id: int) -> None:
        self._entries.pop((bot, chat_id, message_id), None)

    def __len__(self) -> int:
        return len(self._entries)


class TelegramService:
    """One connector for every configured bot.

    Args:
        settings: the validated ``telegram:`` section.
        api: the Bot API seam (:class:`palaia_hub.telegram.api.BotApi`).
        secrets: the encrypted secret store, read-only, per call.
        messenger: backs ``kind: messenger`` routes. ``None`` — such a route
            is refused at delivery with a message naming the omission, rather
            than dropping the traffic quietly.
        vaults: registered vault key → :class:`InboxSink`, backing
            ``kind: inbox`` routes. Same contract.
        directory: the SPEC-402 session directory, backing ``kind: session``
            routes and the channel tools (issue #494) through
            :class:`~palaia_hub.telegram.channels.SessionChannels`. ``None`` —
            such a route is refused at delivery, like a missing messenger.
        inbox: the messenger again, as the channel sessions read their own
            envelopes from it (issue #1084). ``None`` — a channel carries
            Telegram messages only.
        publish: the hub's event hook
            (:data:`palaia_hub.events.schema.HubEventHook`). ``None`` in
            tests and in a hub with no bus; the connector works either way.
        ledger_capacity: see :class:`SentLedger`.
        now: the hub clock, unix seconds — stamps what the dashboard panel
            reads (:meth:`last_update_at`, :meth:`recent_messages`).
    """

    def __init__(
        self,
        settings: TelegramSettings,
        api: BotApi,
        secrets: SecretReader,
        *,
        messenger: MessengerSink | None = None,
        vaults: Mapping[str, InboxSink] | None = None,
        directory: SessionDirectory | None = None,
        inbox: ChannelInbox | None = None,
        publish: Any = None,
        ledger_capacity: int = DEFAULT_SENT_LEDGER_SIZE,
        now: Any = time.time,
    ) -> None:
        self.settings = settings
        self._api = api
        self._secrets = secrets
        self._messenger = messenger
        given = vaults if vaults is not None else {}
        #: The memories an ``inbox`` rule can deliver into, asked on every
        #: use: one created in the running hub is there at once (issue #1392).
        self.vaults: Callable[[], Mapping[str, InboxSink]] = lambda: given
        #: Posts to the dashboard's notifications (issue #1387); set by the hub.
        self.notify: Callable[[Text, str | Text], object] | None = None
        #: External agents whose last call failed: one notification when that
        #: starts, not one per message.
        self._failing_targets: set[str] = set()
        #: When palaia last told a chat something about itself, by what it said.
        self._answered: dict[tuple[str, int, str], float] = {}
        self.publish = publish
        #: SPEC-704: ``kind: agent`` routes deliver here; set by the hub.
        self.agents: AgentSink | None = None
        #: SPEC-704: decides sends for agent profiles instead of a grant.
        self.fence: OutboundFence | None = None
        #: Issue #1103: ``kind: target`` routes deliver here; set by the hub.
        self.targets: TargetSink | None = None
        self._routes = RoutingTable(settings.routes)
        self._ledger = SentLedger(ledger_capacity)
        self._now = now
        # What the dashboard panel shows (issue #439): in memory, metadata
        # only, gone on restart — ADR-006's "no message store" holds.
        self._last_update_at: dict[str, float] = {}
        self._recent: deque[RecentMessage] = deque(maxlen=DEFAULT_RECENT_SIZE)
        #: Answers of :meth:`refuse_later` on their way to Telegram.
        self._answers: set[asyncio.Task[None]] = set()
        # Issue #494: the Claude Code sessions a `kind: session` route hands
        # messages to. In memory, like the recent list.
        self._channels = (
            SessionChannels(
                directory,
                may_receive=self._may_receive,
                now=now,
                approver_of=self._approver_of,
                inbox=inbox,
            )
            if directory is not None
            else None
        )
        # Issue #494: the public @name Telegram reported for a chat id, so a
        # grant written as `@name` covers a reply addressed by the id. Learned
        # from inbound updates only — Telegram's own word — and bounded.
        self._chat_names: OrderedDict[tuple[str, int], str] = OrderedDict()

    # ---------------------------------------------------------------- config

    def apply_settings(self, settings: TelegramSettings) -> None:
        """Swap in an edited ``telegram:`` section, live (issue #463).

        Bots, routes and grants are read from :attr:`settings` and
        :attr:`routes` on every call, so replacing both here is all it takes
        for the next message, send or tool call to follow the new
        configuration — the tool servers built over this service need no
        rebuild. What the connector has *learned* is kept: the sent ledger
        (an agent can still edit what it sent), the recent list and the
        last-received times, except for a bot that is no longer configured.

        The poll loops are not this method's business:
        :meth:`palaia_hub.telegram.runtime.TelegramRuntime.apply_settings`
        calls this first and then starts and stops pollers to match.
        """
        self.settings = settings
        self._routes = RoutingTable(settings.routes)
        keys = {bot.key for bot in settings.bots}
        for gone in [key for key in self._last_update_at if key not in keys]:
            del self._last_update_at[gone]

    @property
    def routes(self) -> RoutingTable:
        return self._routes

    @property
    def ledger(self) -> SentLedger:
        return self._ledger

    @property
    def has_messenger(self) -> bool:
        """Whether a ``kind: messenger`` route has anything to deliver to.

        Read by :class:`palaia_hub.telegram.runtime.TelegramRuntime`'s
        startup check, which warns about a route that would be refused at
        delivery rather than waiting for the first message to find out.
        """
        return self._messenger is not None

    @property
    def channels(self) -> SessionChannels | None:
        """The open Claude Code channels (issue #494), or ``None`` on a hub
        without a session directory — where a ``kind: session`` route cannot
        deliver and the channel tools say why."""
        return self._channels

    @property
    def vault_keys(self) -> frozenset[str]:
        """The vault keys a ``kind: inbox`` route can land in right now."""
        return frozenset(self.vaults())

    def enabled_bots(self) -> list[TelegramBotConfig]:
        """Every configured bot that is switched on."""
        return [bot for bot in self.settings.bots if bot.enabled]

    def polling_bots(self) -> list[TelegramBotConfig]:
        """The bots the long poller is responsible for."""
        return [bot for bot in self.enabled_bots() if bot.transport == "polling"]

    def require_bot(self, key: str) -> TelegramBotConfig:
        """The enabled bot under ``key``.

        Raises:
            UnknownBotError: no such bot, or it is switched off. The two are
                one error on purpose — "bot 'support' is not available" is
                the same thing from the caller's side, and distinguishing
                them would tell an unauthorised caller which bot keys exist.
        """
        bot = self.settings.bot(key)
        if bot is None or not bot.enabled:
            available = sorted(b.key for b in self.enabled_bots())
            raise UnknownBotError(
                _T("unknown_bot", key=key, available=available or [_T("none_configured")])
            )
        return bot

    def _token(self, bot: TelegramBotConfig) -> str:
        """This bot's token, for the duration of one call. Never stored."""
        value = (self._secrets.get(bot.token_secret) or "").strip()
        if not value:
            raise MissingSecretError(
                _T.later("token_missing", key=bot.key, secret=bot.token_secret)
            )
        return value

    def webhook_secret(self, bot: TelegramBotConfig) -> str:
        """The value Telegram must echo in its secret-token header.

        Raises:
            MissingSecretError: the bot is in webhook mode and the named
                secret is empty. Refusing here is what stops the endpoint
                from degrading into "no check at all" the moment an
                operator forgets to store the value.
        """
        if not bot.webhook_secret:
            raise MissingSecretError(
                f"Telegram bot {bot.key!r} is not in webhook mode, so it has no webhook secret."
            )
        value = (self._secrets.get(bot.webhook_secret) or "").strip()
        if not value:
            raise MissingSecretError(
                f"Telegram bot {bot.key!r} names the webhook secret "
                f"{bot.webhook_secret!r}, and the secret store holds nothing "
                f"under that name. Fix: store it with "
                f"`PUT /api/secrets/{bot.webhook_secret}` and pass the same value "
                "as `secret_token` to Telegram's setWebhook."
            )
        return value

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self.publish is None:
            return
        try:
            self.publish(event, data)
        except Exception:  # pragma: no cover - a bus fault must not eat traffic
            logger.warning("telegram event %s could not be published", event, exc_info=True)

    # --------------------------------------------------------------- inbound

    async def fetch_updates(
        self, bot_key: str, *, offset: int | None, timeout: float | None = None
    ) -> list[dict[str, Any]]:
        """One ``getUpdates`` batch for ``bot_key``, raw.

        The poller's whole reason to exist inside this package: it needs the
        bot's token, and the token stays here. Returning raw updates rather
        than normalised ones is deliberate — the poller advances its offset
        from ``update_id``, which survives an update shape nothing else
        understands.
        """
        bot = self.require_bot(bot_key)
        token = self._token(bot)
        return await self._api.get_updates(
            token,
            offset=offset,
            timeout=timeout if timeout is not None else self.settings.poll_timeout_seconds,
            allowed_updates=ALLOWED_UPDATES,
        )

    async def handle_update(self, bot_key: str, update: dict[str, Any]) -> DispatchOutcome:
        """Normalise, route and deliver one raw update. Never raises.

        The contract the poller depends on: whatever happens — an unknown
        update shape, a destination that is not wired, a vault that refuses
        the capture — this returns an outcome and the caller advances past
        the update. A connector that could be wedged by one bad message is a
        connector that stops delivering the next thousand good ones.

        Every message's outcome is then recorded for the dashboard panel
        (:meth:`recent_messages`, issue #439) — after delivery, and in its
        own ``try``: bookkeeping that fails must cost neither the delivery
        nor this guarantee. :data:`EVENT_HANDLED` follows the record, so a
        panel refetching on it finds the entry however long the delivery
        took — :data:`EVENT_RECEIVED` fires before the delivery starts.
        """
        outcome = await self._route_update(bot_key, update)
        try:
            self._record(outcome)
        except Exception:
            logger.warning(
                "telegram: could not record a message outcome for the dashboard",
                exc_info=True,
            )
        if outcome.message is not None:
            self._emit(
                EVENT_HANDLED,
                {
                    **outcome.message.metadata(),
                    "routed": outcome.routed,
                    "destination": outcome.destination,
                    "delivered": outcome.delivered,
                },
            )
        return outcome

    async def _route_update(self, bot_key: str, update: dict[str, Any]) -> DispatchOutcome:
        message = normalise_update(bot_key, update)
        if message is None:
            return DispatchOutcome(bot=bot_key, detail="update carried no message payload; ignored")

        self._emit(EVENT_RECEIVED, message.metadata())
        self._learn_chat_name(message)

        route = self._routes.resolve(message)
        if route is None:
            keys = self._routes.candidates(
                chat_id=message.chat_ref, chat_username=message.chat_username
            )
            detail = (
                f"no route claims {bot_key}/{message.chat_ref}. Fix: add a "
                f"telegram.routes entry with bot: {bot_key} and one of "
                f"chat: {', '.join(repr(k) for k in keys)}."
            )
            self._emit(EVENT_DROPPED, {**message.metadata(), "candidates": keys})
            logger.info(
                "telegram message %d from chat %s (bot %r) matched no route",
                message.message_id,
                message.chat_ref,
                bot_key,
            )
            return DispatchOutcome(bot=bot_key, message=message, routed=False, detail=detail)

        if not route.admits(message.sender_id):
            # Issue #1083: the rule names who may write, and this sender is
            # not one of them. Their id — never the text — goes into the
            # reason, so the owner can add them from the recent list.
            refused = (
                _T.later("not_listed", id=message.sender_id)
                if message.sender_id is not None
                else _T.later("no_sender")
            )
            logger.info(
                "telegram message %d (bot %r): sender %s is not on the rule's list for %s",
                message.message_id,
                bot_key,
                message.sender_id,
                route.destination.describe(),
            )
            return DispatchOutcome(
                bot=bot_key,
                message=message,
                routed=True,
                destination=route.destination.describe(),
                delivered=False,
                detail=str(refused),
                text=refused,
            )

        try:
            detail = await self._dispatch(
                message, route.destination, rule=f"telegram:{route.bot}/{route.chat}"
            )
        except Exception as exc:  # a destination's own failure, not the hub's
            logger.warning(
                "telegram message %d (bot %r) could not be delivered to %s: %s",
                message.message_id,
                bot_key,
                route.destination.describe(),
                exc,
            )
            # A sink's error can quote what it was handed (a pydantic
            # ValidationError's `input_value=…`), and this detail travels on
            # to the webhook reply and the dashboard's recent list: only the
            # connector's and the messenger's own words are shown, which are
            # written not to (issue #1392). Of any other, its type; the log
            # line above has the whole thing.
            reason = (
                reason_of(exc)
                if isinstance(exc, TelegramError | MessengerError)
                else _T.later("delivery_failed", kind=type(exc).__name__)
            )
            if isinstance(exc, MessageRefusedError) and exc.answer is not None:
                await self._tell_chat(message, exc.answer)
            return DispatchOutcome(
                bot=bot_key,
                message=message,
                routed=True,
                destination=route.destination.describe(),
                delivered=False,
                detail=str(reason),
                text=reason,
            )
        return DispatchOutcome(
            bot=bot_key,
            message=message,
            routed=True,
            destination=route.destination.describe(),
            delivered=True,
            detail=detail,
        )

    async def _dispatch(
        self, message: InboundMessage, destination: TelegramDestination, *, rule: str = ""
    ) -> str:
        if destination.kind == "target":
            return self._dispatch_target(message, destination, rule=rule)
        if destination.kind == "messenger":
            return await self._dispatch_messenger(message, destination)
        if destination.kind == "inbox":
            return await self._dispatch_inbox(message, destination)
        if destination.kind == "agent":
            if self.agents is None:
                raise MessageRefusedError(_T.later("no_agents"))
            return await self.agents.on_telegram_message(list(destination.agents or []), message)
        if destination.kind == "session":
            return self._dispatch_session(message, destination)
        return self._dispatch_event(message, destination)

    def _subject(self, message: InboundMessage) -> str:
        first_line = (message.text.splitlines() or [""])[0].strip()
        if len(first_line) > SUBJECT_PREVIEW_CHARS:
            first_line = first_line[: SUBJECT_PREVIEW_CHARS - 1].rstrip() + "…"
        head = f"Telegram {message.bot}/{message.chat_label}"
        return f"{head}: {first_line}" if first_line else f"{head}: (no text)"

    def _body(self, message: InboundMessage) -> str:
        """The envelope body: who said it, what they said, what they attached.

        Clipped to :data:`~palaia_hub.messenger.models.MAX_BODY_BYTES` with a
        marker naming what was cut. The messenger's own rule is *refuse, do
        not truncate* — right for an agent, which can go write the long thing
        to memory instead, and wrong here: the sender is a human on a phone
        who is never going to be told their message was refused for being 20
        bytes over. A clipped relay with the cut stated beats a message that
        never arrives, and the full text is still in the Telegram chat it
        came from.
        """
        header = f"From {message.sender_label} in {message.chat_label} (message "
        header += f"{message.message_id}{', edited' if message.edited else ''})"
        parts = [header, "", message.text or "(no text)"]
        if message.attachments:
            listed = ", ".join(
                f"{a.kind}:{a.file_id}" + (f" ({a.file_name})" if a.file_name else "")
                for a in message.attachments
            )
            parts += ["", f"Attachments (references only): {listed}"]
        body = "\n".join(parts)
        encoded = body.encode("utf-8")
        if len(encoded) <= MAX_BODY_BYTES:
            return body
        marker = f"\n… [clipped: {len(encoded)} bytes of Telegram message]"
        room = MAX_BODY_BYTES - len(marker.encode("utf-8"))
        return encoded[:room].decode("utf-8", errors="ignore") + marker

    async def _dispatch_messenger(
        self, message: InboundMessage, destination: TelegramDestination
    ) -> str:
        if self._messenger is None:
            raise MessageRefusedError(_T.later("no_messenger"))
        await self._messenger.send_as_owner(
            message_type=destination.message_type,
            to=destination.to or "",
            subject=self._subject(message),
            body=self._body(message),
            urgency=destination.urgency,
            expects_reply=False,
            delivery=_update_id(message),
        )
        return f"relayed to messenger recipient {destination.to!r} as the owner"

    async def _dispatch_inbox(
        self, message: InboundMessage, destination: TelegramDestination
    ) -> str:
        vault_key = destination.vault or ""
        sink = self.vaults().get(vault_key)
        if sink is None:
            raise MessageRefusedError(_T.later("no_memory", memory=vault_key))
        await sink.capture(
            what_it_concerns=f"Telegram {message.bot}/{message.chat_label}",
            why_keep=(
                f"Arrived through the {message.bot!r} Telegram bot and was routed "
                "to this vault's inbox for curation."
            ),
            content=self._body(message),
            source=f"telegram:{message.bot}/{message.chat_ref}#{message.message_id}",
        )
        return f"captured into vault {vault_key!r} inbox/"

    def _dispatch_session(self, message: InboundMessage, destination: TelegramDestination) -> str:
        """Hand the message to the Claude Code session listening on the
        route's channel name (issue #494) — only if that session's profile
        may answer in this chat. See :mod:`palaia_hub.telegram.channels`."""
        if self._channels is None:
            raise ChannelError(
                "this hub has no session directory, so a `kind: session` route "
                "cannot deliver. Fix: route it to kind: messenger, inbox or event."
            )

        return self._channels.deliver(destination.profile or "", destination.session or "", message)

    def _dispatch_target(
        self, message: InboundMessage, destination: TelegramDestination, *, rule: str
    ) -> str:
        """Hand the message to an agent target (issue #1103), in the
        background: a Managed Agents turn can take minutes, and the poller
        must go on with the next update. Where the target can answer, the
        answer comes back to this chat as a reply to the message; otherwise
        the message carries how to answer with ``telegram_reply``. Nothing is
        kept on disk (ADR-006): a call still retrying when the hub stops is
        lost; a redelivered update is handed over once."""
        if self.targets is None:
            raise TargetRouteError(_T.later("no_targets"))
        name = destination.target or ""
        if not self.targets.exists(name):
            raise TargetRouteError(_T.later("no_target", target=name))
        can_reply = self.targets.can_reply(name)
        hint = (
            ""
            if can_reply
            else (
                "[palaia] To answer in Telegram, call palaia's telegram_reply tool with "
                f"bot={message.bot!r}, chat={message.chat_ref!r}, "
                f"reply_to_message_id={message.message_id} (the palaia connection you use "
                "needs a Telegram send permission for this chat)."
            )
        )
        call_id = _update_id(message)

        async def relay(answer: str) -> None:
            await self.reply_to_origin(message, answer, sender=f"target:{name}")

        async def failed(reason: str | Text) -> None:
            self.refuse_later(message, reason)
            if name not in self._failing_targets:
                self._failing_targets.add(name)
                self._notify_owner(_T.later("target_failing", target=name), reason)
            await self._tell_chat(message, _T.later("chat_failed", name=name))

        handed = self.targets.hand_over(
            name,
            text=self._body(message),
            # Fixed words and ids only: a display name or a group title is
            # written by Telegram users and stays in the untrusted content
            # (the body's "From ... in ..." line), never in palaia's own
            # sentence about where it came from.
            source=(
                f"a Telegram message (bot {message.bot!r}, chat {message.chat_id}, "
                f"sender {message.sender_id if message.sender_id is not None else 'unknown'})"
            ),
            conversation=f"telegram:{message.bot}:{message.chat_ref}",
            call_id=call_id,
            reply_hint=hint,
            rule=rule or f"telegram:{message.bot}/{message.chat_ref}",
            rule_limit=destination.max_calls_per_hour,
            on_reply=relay if can_reply else None,
            on_failure=failed,
            on_success=lambda: self._failing_targets.discard(name),
        )
        if not handed.accepted:
            # The target's own sentence: it names the target and the limit,
            # never the message.
            raise TargetRouteError(handed.detail)
        if handed.duplicate:
            return f"already handed to agent target {name!r} before; not sent again"
        if can_reply:
            return f"handed to agent target {name!r}; its answer comes back to this chat"
        return f"handed to agent target {name!r}; it answers only through palaia's tools"

    async def reply_to_origin(self, message: InboundMessage, text: str, *, sender: str) -> None:
        """Send ``text`` into the chat ``message`` came from, as a reply to
        it (issue #1103): an agent target's answer. No grant is asked: the
        owner's route sent the message to the target, and the answer goes
        back exactly where it came from, nowhere else. Split at Telegram's
        length limit."""
        config = self.require_bot(message.bot)
        token = self._token(config)
        chat_ref = str(message.chat_id)
        body = text.strip() or "(no text)"
        chunks = [body[i : i + MAX_MESSAGE_CHARS] for i in range(0, len(body), MAX_MESSAGE_CHARS)]
        for chunk in chunks:
            raw = await self._api.send_message(
                token, chat_id=chat_ref, text=chunk, reply_to_message_id=message.message_id
            )
            sent = _sent_from(message.bot, raw, chat_ref, message.message_id, len(chunk))
            self._ledger.record(
                bot=message.bot, chat_id=sent.chat_id, message_id=sent.message_id, profile=sender
            )
            self._emit(
                EVENT_SENT,
                {
                    "bot": message.bot,
                    "chat_id": sent.chat_id,
                    "message_id": sent.message_id,
                    "reply_to_message_id": message.message_id,
                    "text_chars": sent.text_chars,
                    "profile": sender,
                },
            )

    async def _tell_chat(self, message: InboundMessage, text: Text) -> None:
        """Say in the chat why nothing will come of ``message`` (issue #1387),
        in the language of the person who wrote. Never raises, never answers
        a channel post, and repeats itself in one chat at most every
        :data:`SAME_ANSWER_SECONDS`: a lively group is not answered at every
        line."""
        if message.sender_id is None:
            return
        now = float(self._now())
        key = (message.bot, message.chat_id, text.key)
        self._answered = {
            k: at for k, at in self._answered.items() if now - at < SAME_ANSWER_SECONDS
        }
        if key in self._answered:
            return
        self._answered[key] = now
        words = text.render(pick_locale(message.sender_language or ""))
        try:
            await self.reply_to_origin(message, words, sender="palaia")
        except TelegramError as exc:
            logger.warning(
                "telegram: could not answer in chat %s (bot %r): %s",
                message.chat_ref,
                message.bot,
                exc,
            )

    def refuse_later(
        self, message: InboundMessage, reason: str | Text, answer: Text | None = None
    ) -> None:
        """A message handed on before was not delivered after all (issue
        #1387): the recent list says so, with the reason, and who wrote is
        told ``answer`` in the chat. That is sent in the background: what
        gave the message up does not wait for Telegram."""
        if answer is not None:
            task = asyncio.create_task(self._tell_chat(message, answer))
            self._answers.add(task)
            task.add_done_callback(self._answers.discard)
        where = (message.bot, message.chat_id, message.message_id)
        for entry in reversed(self._recent):
            if (entry.bot, entry.chat_id, entry.message_id) == where:
                entry.delivered = False
                entry.explain(_clipped(reason))
                self._emit(
                    EVENT_HANDLED,
                    {
                        **{key: getattr(entry, key) for key in _RECENT_METADATA_KEYS},
                        "routed": True,
                        "destination": entry.destination,
                        "delivered": False,
                    },
                )
                return

    async def aclose(self) -> None:
        """Drop the answers that are still on their way."""
        answers = list(self._answers)
        for task in answers:
            task.cancel()
        await asyncio.gather(*answers, return_exceptions=True)

    def _notify_owner(self, title: Text, body: str | Text) -> None:
        if self.notify is None:
            return
        try:
            self.notify(title, body)
        except Exception:
            logger.exception("telegram: could not post a notification")

    def _learn_chat_name(self, message: InboundMessage) -> None:
        self._remember_chat_name(message.bot, message.chat_id, message.chat_username)

    def _remember_chat_name(self, bot: str, chat_id: int, username: str | None) -> None:
        """Record that ``chat_id`` is ``@username`` now. A public name names
        one chat at a time, so an older chat remembered under the same name
        is forgotten (issue #1094: a name moved from group A to group B must
        not keep covering A)."""
        key = (bot, chat_id)
        if not username:
            self._chat_names.pop(key, None)
            return
        name = username.lower()
        for other in [k for k, v in self._chat_names.items() if k[0] == bot and v == name]:
            if other != key:
                del self._chat_names[other]
        self._chat_names[key] = name
        self._chat_names.move_to_end(key)
        while len(self._chat_names) > CHAT_NAME_CAPACITY:
            self._chat_names.popitem(last=False)

    async def chat_id_of(self, bot: str, name: str) -> str | None:
        """The numeric id of the chat that is ``@name`` now, or ``None`` when
        nobody can say (issue #1391). Telegram is asked first; it answers for
        groups and channels only, so a private chat is known by the last
        message that came from it."""
        try:
            config = self.require_bot(bot)
            chat = await self._api.get_chat(self._token(config), chat_id=name)
        except (UnknownBotError, MissingSecretError, TelegramApiError):
            pass
        else:
            if isinstance(chat.get("id"), int):
                return str(chat["id"])
        wanted = name.removeprefix("@").lower()
        for (known_bot, chat_id), known in self._chat_names.items():
            if known_bot == bot and known == wanted:
                return str(chat_id)
        return None

    def _grant_allows(self, grant: TelegramGrant, bot: str, chat_ref: str) -> str | bool:
        """Whether ``grant`` covers ``chat_ref``: ``True`` when it names the
        chat itself, the learned public name (without ``@``) when it covers a
        numeric chat id only through the ``@name`` Telegram reported for it —
        which the caller confirms before sending — and ``False`` otherwise."""
        if grant.allows(bot, chat_ref):
            return True
        if not chat_ref.lstrip("-").isdigit():
            return False
        name = self._chat_names.get((bot, int(chat_ref)))
        if name is not None and grant.allows(bot, f"@{name}"):
            return name
        return False

    async def _confirm_chat_name(self, token: str, bot: str, chat_ref: str, name: str) -> None:
        """Ask Telegram whether chat ``chat_ref`` is still ``@name`` — the only
        reason the grant covers it. A name that moved to another chat, or
        was dropped, refuses the send and forgets the old mapping."""
        try:
            chat = await self._api.get_chat(token, chat_id=chat_ref)
        except TelegramApiError as exc:
            raise NotPermittedError(
                f"the grant covers chat {chat_ref} only through its public name "
                f"@{name}, and Telegram could not confirm that name now ({exc}). "
                f"Fix: try again, or grant the chat by its id {chat_ref}."
            ) from None
        current = chat.get("username")
        current_name = str(current).lower() if isinstance(current, str) and current else None
        self._remember_chat_name(bot, int(chat_ref), current_name)
        if current_name != name:
            raise NotPermittedError(
                f"the grant covers @{name}, and chat {chat_ref} is no longer @{name} "
                "on Telegram, so nothing was sent there. Fix: send to "
                f"@{name} to reach the chat that has the name now, or grant chat "
                f"{chat_ref} by its id."
            )

    def _approver_of(self, profile: str, name: str, message: ChannelMessage) -> bool | None:
        """What the rule routing ``message`` now says about its sender, for
        the session of ``profile`` holding channel ``name``
        (:data:`~palaia_hub.telegram.channels.ApproverOf`). A sender counts
        as an approver only where that rule is a ``kind: session`` rule
        pointing at this very channel (issue #1166): one named on a rule
        that delivers elsewhere approves nothing here."""
        route = self._routes.resolve_chat(message.bot, str(message.chat_id), message.chat_username)
        if route is None or not route.senders:
            return False
        if not route.admits(message.sender_id):
            return None
        destination = route.destination
        return (
            destination.kind == "session"
            and destination.profile == profile
            and destination.session == name
        )

    def channel_info(self, profile: str, name: str) -> ChannelInfo:
        """What the rules pointing at channel ``name`` of ``profile`` say
        (issue #1083): whether any of them names its senders, which is what
        lets the palaia-channel plugin relay Claude Code's permission
        prompts. Reads configuration only."""
        name = channel_name(name)
        routes = [
            route
            for route in self._routes.routes
            if route.destination.kind == "session"
            and route.destination.profile == profile
            and route.destination.session == name
        ]
        return ChannelInfo(
            name=name,
            routes=len(routes),
            permission_relay=any(route.senders for route in routes),
        )

    def _relays_to(
        self, recipients: RelayRecipients, chat: RelayChat, username: str | None
    ) -> bool:
        """Whether the rule routing ``chat`` (public name ``username``) now
        still points at the session's channel and names one of the senders
        who wrote from it (issue #1083) — the owner may have changed either
        since."""
        route = self._routes.resolve_chat(chat.bot, str(chat.chat_id), username)
        if route is None or not route.senders:
            return False
        destination = route.destination
        return (
            destination.kind == "session"
            and destination.profile == recipients.profile
            and destination.session == recipients.name
            and any(route.admits(sender) for sender in chat.senders)
        )

    async def relay_prompt(
        self, *, profile: str, handle: str, session_secret: str, parts: Sequence[str]
    ) -> ChannelPrompted:
        """Send a Claude Code tool prompt (issue #1083) to the chats people
        the rule names wrote from in this session — only those whose rule
        still points at its channel and still names them, only from the
        session that holds the channel, and through ``profile``'s grant like
        every send. ``parts`` go out in order; a chat counts as reached once
        all of them did.

        Raises:
            ChannelError: no session directory, or the session is not the
                channel's current holder (:meth:`SessionChannels.
                relay_recipients`).
        """
        if self._channels is None:
            raise ChannelError(
                "this hub has no session directory, so no Claude Code channel is open here."
            )
        channels = self._channels
        recipients = await channels.relay_recipients(
            profile=profile, handle=handle, session_secret=session_secret
        )
        result = ChannelPrompted(name=recipients.name)
        for chat in recipients.chats:
            last: SentMessage | None = None
            try:
                for part in parts:
                    # Before every part, not once (issue #1192): the channel
                    # may have been taken over, the rule changed, or the
                    # chat's public name moved while the earlier parts went
                    # out — then the rest does not go out with the old rights.
                    # ``send`` asks for the channel once more right before the
                    # part goes out: both may ask Telegram first (issue #1260).
                    if not channels.holds(
                        profile=profile, handle=handle
                    ) or not await self._relays_now(recipients, chat):
                        last = None
                        break
                    last = await self.send(
                        profile=profile,
                        bot=chat.bot,
                        chat=str(chat.chat_id),
                        text=part,
                        still=lambda: channels.holds(profile=profile, handle=handle),
                    )
            except TelegramError as exc:
                logger.info(
                    "telegram channel %r: a tool prompt did not reach chat %s (bot %r): %s",
                    recipients.name,
                    chat.chat_id,
                    chat.bot,
                    exc,
                )
                result.skipped += 1
                continue
            if last is None:
                result.skipped += 1
                continue
            result.sent.append(
                RelayDelivery(bot=chat.bot, chat_id=last.chat_id, message_id=last.message_id)
            )
        return result

    async def _relays_now(self, recipients: RelayRecipients, chat: RelayChat) -> bool:
        """:meth:`_relays_to`, with the chat's public name as Telegram reports
        it now wherever the rule does not name the chat by its id: the name
        the approver wrote under may since belong to another chat, or this
        chat may have another one (issue #1192)."""
        route = self._routes.resolve_chat(chat.bot, str(chat.chat_id), None)
        if route is not None and route.chat == str(chat.chat_id):
            return self._relays_to(recipients, chat, None)
        token = self._token(self.require_bot(chat.bot))
        try:
            info = await self._api.get_chat(token, chat_id=str(chat.chat_id))
        except TelegramApiError as exc:
            logger.info(
                "telegram channel %r: could not confirm chat %s's public name (%s); "
                "no tool prompt goes there",
                recipients.name,
                chat.chat_id,
                exc,
            )
            return False
        current = info.get("username")
        name = str(current).lower() if isinstance(current, str) and current else None
        self._remember_chat_name(chat.bot, chat.chat_id, name)
        return self._relays_to(recipients, chat, name)

    def _may_receive(self, profile: str, message: ChannelMessage) -> bool:
        """Whether ``profile``'s grant, as it is now, covers ``message``'s
        chat — by id or by its public ``@name``."""
        grant = self.settings.grant(profile)
        if grant is None:
            return False
        if grant.allows(message.bot, str(message.chat_id)):
            return True
        return bool(message.chat_username) and grant.allows(
            message.bot, f"@{message.chat_username}"
        )

    def _dispatch_event(self, message: InboundMessage, destination: TelegramDestination) -> str:
        """Put the message on the hub's event bus — **text included**.

        The one place this connector does that, and only because the operator
        wrote the route. It is how a Telegram message triggers an automation
        (the dispatcher subscribes to this same bus), and it is stated
        plainly in ``v3/docs/telegram.md``: an ``event`` route puts the words
        a human typed onto every SSE listener and every outbound webhook this
        hub is configured with. The metadata-only
        :data:`EVENT_RECEIVED` fired just before is what an operator who does
        not want that should route on instead.
        """
        label = destination.label or f"{message.bot}/{message.chat_ref}"
        self._emit(
            EVENT_ROUTED,
            {**message.metadata(), "label": label, "text": message.text},
        )
        return f"published {EVENT_ROUTED} (label {label!r}) — text included, by route"

    # -------------------------------------------------------------- outbound

    def _check_grant(self, profile: str, bot: str, chat: str) -> str | None:
        """Refuse a send the profile's grant does not cover. Returns the
        learned public name the grant covers ``chat`` through, if that is the
        only way it does — confirm it with :meth:`_confirm_chat_name` before
        sending."""
        if self.fence is not None and self.fence.covers(profile):
            self.fence.check(profile, bot, chat)
            return None
        grant = self.settings.grant(profile)
        if grant is None:
            raise NotPermittedError(
                f"tool set {profile!r} may not send Telegram messages: no "
                "telegram.grants entry names it. Fix: add one naming the bots "
                "and chats this tool set may address — there is no implicit "
                "permission for an unlisted tool set."
            )
        allowed = self._grant_allows(grant, bot, chat)
        if not allowed:
            raise NotPermittedError(
                f"tool set {profile!r} may not send to {chat} through bot "
                f"{bot!r}. Its grant covers bots {grant.bots} and chats "
                f"{grant.chats}."
            )
        return allowed if isinstance(allowed, str) else None

    @staticmethod
    def _check_text(text: str) -> str:
        body = text.strip()
        if not body:
            raise MessageTooLongError(
                "the message is empty. Fix: Telegram refuses an empty message; "
                "send something, or do not call the tool."
            )
        if len(body) > MAX_MESSAGE_CHARS:
            raise MessageTooLongError(
                f"the message is {len(body)} characters; Telegram's hard limit is "
                f"{MAX_MESSAGE_CHARS}. Fix: send it in parts, or put the long "
                "content in memory and send a short pointer."
            )
        return body

    async def send(
        self,
        *,
        profile: str,
        bot: str,
        chat: str,
        text: str,
        reply_to_message_id: int | None = None,
        still: Callable[[], bool] | None = None,
    ) -> SentMessage:
        """Send ``text`` to ``chat`` through ``bot``, as ``profile``.

        ``reply_to_message_id`` is what makes ``telegram_reply`` a thread and
        not just another message in the room — Telegram shows it quoted under
        the original. ``still``: asked right before the message goes out,
        after everything that waits; the send is refused when it says no.
        """
        config = self.require_bot(bot)
        chat_ref = normalise_chat_ref(chat)
        learned = self._check_grant(profile, bot, chat_ref)
        body = self._check_text(text)
        token = self._token(config)
        if learned is not None:
            await self._confirm_chat_name(token, bot, chat_ref, learned)
        if still is not None and not still():
            raise ChannelSupersededError(
                "the channel was opened by a newer session meanwhile, so this message was not "
                "sent. Fix: answer in the terminal, or take the channel back with "
                "take_over_channel."
            )
        fence = self.fence if self.fence is not None and self.fence.covers(profile) else None
        if fence is not None:
            # A capped send takes its slot before the network call (#1090).
            fence.reserve(profile, bot, chat_ref)
        try:
            raw = await self._api.send_message(
                token, chat_id=chat_ref, text=body, reply_to_message_id=reply_to_message_id
            )
        except TelegramApiError as exc:
            # Telegram answered and refused: nothing went out. Without an
            # answer (network, 5xx) the message may have arrived; it counts.
            if fence is not None and exc.status is not None and 400 <= exc.status < 500:
                fence.release(profile, bot, chat_ref)
            raise
        sent = _sent_from(bot, raw, chat_ref, reply_to_message_id, len(body))
        if fence is not None:
            fence.sent(profile, bot, chat_ref)
        self._ledger.record(
            bot=bot,
            chat_id=sent.chat_id,
            message_id=sent.message_id,
            profile=profile,
            alias=None if chat_ref.lstrip("-").isdigit() else chat_ref,
        )
        self._emit(
            EVENT_SENT,
            {
                "bot": bot,
                "chat_id": sent.chat_id,
                "message_id": sent.message_id,
                "reply_to_message_id": reply_to_message_id,
                "text_chars": sent.text_chars,
                "profile": profile,
            },
        )
        logger.info(
            "telegram: tool set %r sent message %d to chat %s via bot %r",
            profile,
            sent.message_id,
            sent.chat_id,
            bot,
        )
        return sent

    def _chat_id(self, bot: str, chat_ref: str) -> int:
        """``chat_ref`` as the numeric id edit/delete are keyed by.

        A send addressed to ``@name`` teaches the ledger which id that name
        is; before any such send, a ``@name`` cannot be resolved without a
        Bot API round trip that would tell us nothing we are allowed to act
        on anyway (a message we did not send is not ours to edit).
        """
        chat_id = self._ledger.chat_id_for(bot=bot, chat_ref=chat_ref)
        if chat_id is None:
            raise NotOurMessageError(
                f"this hub has not sent anything to {chat_ref} through bot "
                f"{bot!r}, so there is no message of ours there to edit or "
                "delete. Fix: pass the numeric chat_id that telegram_send "
                "returned."
            )
        return chat_id

    def _require_ours(self, *, profile: str, bot: str, chat_id: int, message_id: int) -> None:
        sender = self._ledger.sender_of(bot=bot, chat_id=chat_id, message_id=message_id)
        if sender is None:
            raise NotOurMessageError(
                f"message {message_id} in chat {chat_id} is not one this hub sent "
                f"through bot {bot!r} in this process, so it cannot be edited or "
                "deleted here. Editing someone else's message is group "
                "moderation, which this connector does not do; a message sent "
                "before the last hub restart is simply no longer tracked."
            )
        if sender != profile:
            raise NotPermittedError(
                f"message {message_id} in chat {chat_id} was sent by tool set "
                f"{sender!r}, not {profile!r}. A tool set edits and deletes its "
                "own messages only."
            )

    async def edit(
        self, *, profile: str, bot: str, chat: str, message_id: int, text: str
    ) -> SentMessage:
        """Replace the text of a message this profile sent."""
        config = self.require_bot(bot)
        chat_ref = normalise_chat_ref(chat)
        learned = self._check_grant(profile, bot, chat_ref)
        body = self._check_text(text)
        self._require_ours(
            profile=profile,
            bot=bot,
            chat_id=self._chat_id(bot, chat_ref),
            message_id=message_id,
        )
        token = self._token(config)
        if learned is not None:
            await self._confirm_chat_name(token, bot, chat_ref, learned)
        raw = await self._api.edit_message_text(
            token, chat_id=chat_ref, message_id=message_id, text=body
        )
        return _sent_from(bot, raw, chat_ref, None, len(body))

    async def delete(self, *, profile: str, bot: str, chat: str, message_id: int) -> DeletedMessage:
        """Delete a message this profile sent."""
        config = self.require_bot(bot)
        chat_ref = normalise_chat_ref(chat)
        learned = self._check_grant(profile, bot, chat_ref)
        chat_id = self._chat_id(bot, chat_ref)
        self._require_ours(profile=profile, bot=bot, chat_id=chat_id, message_id=message_id)
        token = self._token(config)
        if learned is not None:
            await self._confirm_chat_name(token, bot, chat_ref, learned)
        deleted = await self._api.delete_message(token, chat_id=chat_ref, message_id=message_id)
        if deleted:
            self._ledger.forget(bot=bot, chat_id=chat_id, message_id=message_id)
        return DeletedMessage(
            bot=bot, chat_id=chat_id, message_id=message_id, deleted=bool(deleted)
        )

    def list_chats(self, profile: str) -> list[ChatInfo]:
        """Every ``(bot, chat)`` this profile can see, and whether it may send.

        Built from configuration alone — Telegram has no "list my chats"
        method, and what an agent actually needs to know is what the *hub*
        permits, which is a hub-side fact.
        """
        if self.fence is not None and self.fence.covers(profile):
            return self.fence.chats(profile)
        grant = self.settings.grant(profile)
        rows: list[ChatInfo] = []
        seen: set[tuple[str, str]] = set()
        for bot in self.enabled_bots():
            for route in self._routes.for_bot(bot.key):
                seen.add((bot.key, route.chat))
                rows.append(
                    ChatInfo(
                        bot=bot.key,
                        chat=route.chat,
                        destination=route.destination.describe(),
                        can_send=bool(grant and grant.allows(bot.key, route.chat)),
                    )
                )
            if grant is None:
                continue
            for chat in grant.chats:
                if (bot.key, chat) in seen or not grant.allows(bot.key, chat):
                    continue
                seen.add((bot.key, chat))
                rows.append(ChatInfo(bot=bot.key, chat=chat, destination=None, can_send=True))
        return rows

    # ------------------------------------------------------------- dashboard

    def _record(self, outcome: DispatchOutcome) -> None:
        """Remember one message's outcome for the panel — never its text."""
        message = outcome.message
        if message is None:
            return
        now = float(self._now())
        self._last_update_at[message.bot] = now
        metadata = message.metadata()
        entry = RecentMessage.model_validate(
            {
                **{key: metadata[key] for key in _RECENT_METADATA_KEYS},
                "at": now,
                "routed": outcome.routed,
                "destination": outcome.destination,
                "delivered": outcome.delivered,
                "candidates": None
                if outcome.routed
                else self._routes.candidates(
                    chat_id=message.chat_ref, chat_username=message.chat_username
                ),
            }
        )
        self._recent.append(entry.explain(_clipped(outcome.text or outcome.detail)))

    def last_update_at(self, bot: str) -> float | None:
        """When ``bot`` last received a message (hub clock), or ``None`` if
        it has received none since the hub started."""
        return self._last_update_at.get(bot)

    def recent_messages(self) -> list[RecentMessage]:
        """The last :data:`~palaia_hub.telegram.models.DEFAULT_RECENT_SIZE`
        inbound messages across every bot, newest first."""
        return list(reversed(self._recent))

    def publish_bot_state(self, bot: str, state: str, detail: str = "") -> None:
        """Put a polling bot's ``ok``/``failing`` transition on the bus.

        Public because its caller is
        :class:`~palaia_hub.telegram.poller.LongPoller`, which has no bus of
        its own: the poller decides *when* (on a transition only), this only
        publishes. ``detail`` is scrubbed here once more — this bus feeds
        every outbound webhook, and a second pass costs nothing.
        """
        self._emit(EVENT_BOT_STATE, {"bot": bot, "state": state, "detail": summary_line(detail)})

    async def check_bot(self, key: str) -> dict[str, Any]:
        """Probe one bot's connection: ``getMe``, reported without its token.

        The dashboard's per-bot "connection state" reads this. Returns the
        two fields worth showing (``id``, ``username``) rather than passing
        Telegram's whole user object through, so a future field Telegram adds
        cannot surprise a surface that renders it.
        """
        bot = self.require_bot(key)
        token = self._token(bot)
        me = await self._api.get_me(token)
        return {
            "bot": key,
            "telegram_id": me.get("id"),
            "username": me.get("username"),
            "transport": bot.transport,
        }

    @property
    def allowed_updates(self) -> tuple[str, ...]:
        return ALLOWED_UPDATES


def _sent_from(
    bot: str,
    raw: dict[str, Any],
    chat_ref: str,
    reply_to_message_id: int | None,
    text_chars: int,
) -> SentMessage:
    """The API's message object as our own result shape.

    ``chat_ref`` is the fallback for ``chat.id`` because a send addressed to
    ``@name`` still comes back with the numeric id — but a self-hosted Bot
    API server that omitted it should not crash the call.
    """
    chat = raw.get("chat")
    chat_id = chat.get("id") if isinstance(chat, dict) else None
    if not isinstance(chat_id, int):
        chat_id = int(chat_ref) if chat_ref.lstrip("-").isdigit() else 0
    message_id = raw.get("message_id")
    return SentMessage(
        bot=bot,
        chat_id=chat_id,
        message_id=message_id if isinstance(message_id, int) else 0,
        reply_to_message_id=reply_to_message_id,
        text_chars=text_chars,
    )


__all__ = [
    "EVENT_BOT_STATE",
    "EVENT_DROPPED",
    "EVENT_HANDLED",
    "EVENT_RECEIVED",
    "EVENT_ROUTED",
    "EVENT_SENT",
    "InboxSink",
    "MessengerSink",
    "SecretReader",
    "SentLedger",
    "TargetRouteError",
    "TargetSink",
    "TelegramService",
]
