"""The Telegram connector's schema (issue #411): what an operator configures,
and what one inbound message becomes on the hub side.

**Import-free with respect to the rest of ``palaia_hub``**, the same rule
:mod:`palaia_hub.upstream.models` follows and for the same reason:
:mod:`palaia_hub.config` imports :class:`TelegramSettings` directly rather
than keeping a hand-maintained twin of it, and ``config.py`` must stay
importable without pulling httpx/fastapi/fastmcp in behind it. Nothing here
may import :mod:`palaia_hub.telegram.api` (httpx) or ``.service``.

**No credential ever appears in this module.** A bot names the *secret* that
holds its Bot API token (:attr:`TelegramBotConfig.token_secret`) and, in
webhook mode, the *secret* that holds the value Telegram must echo in its
``X-Telegram-Bot-Api-Secret-Token`` header
(:attr:`TelegramBotConfig.webhook_secret`). Both are looked up at call time
through :class:`palaia_hub.upstream.secrets.SecretStore`, so this model —
and therefore ``config.yaml``, which is plain text and gets copied around —
carries names only. That is the first of the three halves of the issue's
"a bot token never appears in config, logs, or tool output"; the other two
live in :mod:`palaia_hub.telegram.api` (an error never quotes the URL it
built) and :mod:`palaia_hub.logging` (the token *shape* is redacted even if
something else leaks one).

**Chat references are strings, always.** Telegram's own ids are 64-bit
integers and negative for groups/supergroups/channels, which YAML is happy
to mangle in surprising ways; a channel can also be addressed as
``@publicname``, which is not an integer at all. One string type for both,
normalised by :func:`normalise_chat_ref`, means a routing table and a send
call compare the same way whatever the operator typed.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

from ..i18n import Text, define_messages

#: A bot's hub-side key: what ``config.yaml`` files it under, what a routing
#: rule names, and what an agent passes to ``telegram_send``. Never the bot's
#: Telegram username and never its token — an operator renaming a bot on
#: Telegram must not have to re-point every route.
_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

#: A public chat/channel reference (``@name``). Telegram's own rule: 5-32
#: characters, letters/digits/underscore.
_USERNAME_RE = re.compile(r"^@[a-zA-Z0-9_]{5,32}$")

#: A numeric chat id, optionally negative (groups, supergroups, channels).
_CHAT_ID_RE = re.compile(r"^-?\d{1,19}$")

#: The routing wildcard: "every chat this bot receives from that no more
#: specific rule claims". Spelled out rather than an empty string so a
#: catch-all route is visible at a glance in ``config.yaml``.
CHAT_WILDCARD = "*"

#: The ``allowed_updates`` this connector asks Telegram for. Narrow on
#: purpose: everything else (callback queries, inline queries, poll answers,
#: chat-member changes) is out of scope for the first cut, and asking for an
#: update type nothing handles only costs bandwidth and invites a reviewer to
#: assume it is wired.
ALLOWED_UPDATES: tuple[str, ...] = (
    "message",
    "edited_message",
    "channel_post",
    "edited_channel_post",
)

#: Telegram's own hard cap on one outbound text message, in characters.
#: Enforced here rather than discovered as a 400 from the Bot API, so an
#: agent gets an error naming the limit instead of a remote failure.
MAX_MESSAGE_CHARS = 4096

#: How many outbound messages the service remembers, so an agent can edit or
#: delete what it sent. One ledger for the whole connector, not one per bot:
#: entries are keyed by ``(bot, chat, message)`` and the oldest is evicted
#: first whichever bot sent it. See
#: :class:`palaia_hub.telegram.service.SentLedger`.
DEFAULT_SENT_LEDGER_SIZE = 500

DestinationKind = Literal["messenger", "inbox", "event", "agent", "session", "target"]

#: How many calls one route may make to an agent target per hour unless the
#: owner says otherwise (issue #1103's cost and loop guard). The target's own
#: limit applies on top.
DEFAULT_TARGET_CALLS_PER_HOUR = 20

#: A ``kind: session`` destination's channel name (issue #494): the stable
#: name a Claude Code session opens its channel under, so a route survives
#: the session restarting — the session's own SPEC-402 handle is minted anew
#: on every start and could not be written into ``config.yaml``. Same
#: alphabet as a bot key.
SESSION_NAME_RE = _KEY_RE

TransportKind = Literal["polling", "webhook"]


# What the dashboard's Telegram editor shows when it refuses a setting. Read
# from ``config.yaml`` at start-up the same checks speak English.
_T = define_messages(
    "telegram_models",
    {
        "en": {
            "bad_chat_ref": (
                "{ref!r} is not a usable chat reference. Fix: use the numeric chat id "
                "(e.g. -1001234567890 — the dashboard and the telegram.message.dropped "
                "event both print it), a public @name, or {wildcard!r} for every "
                "chat this bot receives from."
            ),
            "bad_bot_key": (
                "telegram bot key {key!r} must be 1-64 characters of "
                "lowercase letters, digits, '_' or '-', starting with a letter "
                "or digit"
            ),
            "webhook_needs_secret": (
                "telegram bot {key!r} uses webhook transport but names no "
                "webhook_secret. Fix: store a random value in the secret store "
                "(PUT /api/secrets/<name>), name it here, and pass the same "
                "value as secret_token when you call Telegram's setWebhook — "
                "without it the endpoint accepts an update from anyone who "
                "guesses the bot key."
            ),
            "messenger_needs_to": (
                "a messenger destination needs `to`: the handle (or broadcast "
                "query) the envelope is addressed to."
            ),
            "inbox_needs_vault": (
                "an inbox destination needs `vault`: which registered vault's "
                "inbox/ the capture lands in."
            ),
            "to_only_messenger": "`to` is only meaningful for kind: messenger, not {kind!r}",
            "vault_only_inbox": "`vault` is only meaningful for kind: inbox, not {kind!r}",
            "agent_needs_agents": (
                "an agent destination needs `agents`: the name of the palaia "
                "agent (or several, which a message then names with @<name>)."
            ),
            "agents_only_agent": "`agents` is only meaningful for kind: agent, not {kind!r}",
            "agents_twice": "`agents` names an agent twice.",
            "target_needs_name": (
                "a target destination needs `target`: the name of an agent target (a Claude "
                "Code routine, Managed Agents, a ChatGPT workspace agent or an HTTP service)."
            ),
            "target_only_target": "`target` is only meaningful for kind: target, not {kind!r}",
            "calls_only_target": (
                "`max_calls_per_hour` is only meaningful for kind: target, not {kind!r}"
            ),
            "senders_twice": "`senders` names Telegram user {sender} twice.",
            "bad_sender": (
                "`senders` holds Telegram user ids, and {sender!r} is not one. Fix: use "
                "the numeric id of each person (the dashboard's recent list shows it when "
                "they write)."
            ),
            "session_needs_name": (
                "a session destination needs `session`: the channel name a Claude "
                "Code session listens under (PALAIA_CHANNEL in the palaia-channel plugin)."
            ),
            "bad_session_name": (
                "session channel name {name!r} must be 1-64 characters of lowercase "
                "letters, digits, '_' or '-', starting with a letter or digit"
            ),
            "session_needs_profile": (
                "a session destination needs `profile`: the tool set whose Claude Code "
                "session receives — the tool set of the access key the "
                "palaia-channel plugin uses."
            ),
            "session_only_session": "`session` is only meaningful for kind: session, not {kind!r}",
            "profile_only_session": (
                "`profile` (the tool set) is only meaningful for kind: session, not {kind!r}"
            ),
            "bot_twice": (
                "telegram bot key {key!r} is configured twice; keys "
                "address a bot everywhere (routes, grants, tool calls) and "
                "must be unique"
            ),
            "route_twice": (
                "telegram route {bot}/{chat} is configured "
                "twice; one (bot, chat) has exactly one destination — put "
                "the second one on a different chat, or fan out from the "
                "destination instead"
            ),
            "route_unknown_bot": (
                "telegram route for {bot}/{chat} names bot "
                "{bot!r}, which is not configured under telegram.bots "
                "(configured: {configured}). Fix: add the bot, or "
                "remove the route — as written, nothing would ever match it."
            ),
            "grant_unknown_bot": (
                "telegram grant for tool set {profile!r} names bot(s) "
                "{unknown}, which are not configured under telegram.bots "
                "(configured: {configured})."
            ),
            "none": "none",
        },
        "de": {
            "bad_chat_ref": (
                "{ref!r} ist keine verwendbare Chat-Angabe. Lösung: Nimm die numerische "
                "Chat-ID (z. B. -1001234567890 — das Dashboard und das Ereignis "
                "telegram.message.dropped zeigen sie an), einen öffentlichen @Namen oder "
                "{wildcard!r} für jeden Chat, von dem dieser Bot empfängt."
            ),
            "bad_bot_key": (
                "Der Telegram-Bot-Schlüssel {key!r} muss aus 1–64 Zeichen bestehen: "
                "Kleinbuchstaben, Ziffern, '_' oder '-', beginnend mit einem Buchstaben oder "
                "einer Ziffer."
            ),
            "webhook_needs_secret": (
                "Der Telegram-Bot {key!r} nutzt den Webhook-Transport, nennt aber kein "
                "webhook_secret. Lösung: Leg einen Zufallswert im Geheimnisspeicher ab "
                "(PUT /api/secrets/<name>), nenn ihn hier und gib denselben Wert als "
                "secret_token an, wenn du setWebhook von Telegram aufrufst — ohne ihn nimmt "
                "der Endpunkt eine Aktualisierung von jedem an, der den Bot-Schlüssel errät."
            ),
            "messenger_needs_to": (
                "Ein Messenger-Ziel braucht `to`: das Handle (oder die Abfrage der "
                "Rundmeldung), an das die Nachricht adressiert ist."
            ),
            "inbox_needs_vault": (
                "Ein Inbox-Ziel braucht `vault`: in die inbox/ welches registrierten "
                "Gedächtnisses die Aufnahme kommt."
            ),
            "to_only_messenger": "`to` ist nur für kind: messenger sinnvoll, nicht für {kind!r}.",
            "vault_only_inbox": "`vault` ist nur für kind: inbox sinnvoll, nicht für {kind!r}.",
            "agent_needs_agents": (
                "Ein agent-Ziel braucht `agents`: den Namen des palaia-Agenten "
                "(oder mehrere, von denen eine Nachricht dann einen mit @<name> nennt)."
            ),
            "agents_only_agent": "`agents` ist nur für kind: agent sinnvoll, nicht für {kind!r}.",
            "agents_twice": "`agents` nennt einen Agenten zweimal.",
            "target_needs_name": (
                "Ein target-Ziel braucht `target`: den Namen eines Agenten-Ziels (eine "
                "Claude-Code-Routine, Managed Agents, ein ChatGPT-Workspace-Agent oder ein "
                "HTTP-Dienst)."
            ),
            "target_only_target": "`target` ist nur für kind: target sinnvoll, nicht für {kind!r}.",
            "calls_only_target": (
                "`max_calls_per_hour` ist nur für kind: target sinnvoll, nicht für {kind!r}."
            ),
            "senders_twice": "`senders` nennt den Telegram-Nutzer {sender} zweimal.",
            "bad_sender": (
                "`senders` enthält Telegram-Nutzer-IDs, und {sender!r} ist keine. Lösung: "
                "Trag die Zahlen-ID jeder Person ein (die Liste der letzten Nachrichten "
                "zeigt sie, sobald sie schreibt)."
            ),
            "session_needs_name": (
                "Ein session-Ziel braucht `session`: den Kanalnamen, unter dem eine "
                "Claude-Code-Sitzung zuhört (PALAIA_CHANNEL im Plugin palaia-channel)."
            ),
            "bad_session_name": (
                "Der Kanalname {name!r} muss 1 bis 64 Zeichen aus Kleinbuchstaben, "
                "Ziffern, '_' oder '-' haben und mit einem Buchstaben oder einer Ziffer beginnen."
            ),
            "session_needs_profile": (
                "Ein session-Ziel braucht `profile`: das Tool-Set, dessen "
                "Claude-Code-Sitzung empfängt — das Tool-Set des Zugangsschlüssels, den das "
                "Plugin palaia-channel nutzt."
            ),
            "session_only_session": (
                "`session` ist nur für kind: session sinnvoll, nicht für {kind!r}."
            ),
            "profile_only_session": (
                "`profile` (das Tool-Set) ist nur für kind: session sinnvoll, nicht für {kind!r}."
            ),
            "bot_twice": (
                "Der Telegram-Bot-Schlüssel {key!r} ist doppelt eingerichtet; Schlüssel "
                "adressieren einen Bot überall (Routen, Freigaben, Tool-Aufrufe) und müssen "
                "eindeutig sein."
            ),
            "route_twice": (
                "Die Telegram-Route {bot}/{chat} ist doppelt eingerichtet; ein (Bot, Chat) "
                "hat genau ein Ziel — leg die zweite auf einen anderen Chat oder verteil "
                "stattdessen vom Ziel aus weiter."
            ),
            "route_unknown_bot": (
                "Die Telegram-Route für {bot}/{chat} nennt den Bot {bot!r}, der unter "
                "telegram.bots nicht eingerichtet ist (eingerichtet: {configured}). Lösung: "
                "Füg den Bot hinzu oder entferne die Route — so, wie sie steht, würde nie "
                "etwas auf sie passen."
            ),
            "grant_unknown_bot": (
                "Die Telegram-Freigabe für das Tool-Set {profile!r} nennt die Bots {unknown}, "
                "die unter telegram.bots nicht eingerichtet sind (eingerichtet: "
                "{configured})."
            ),
            "none": "keine",
        },
        "es": {
            "bad_chat_ref": (
                "{ref!r} no es una referencia de chat válida. Solución: usa el id numérico "
                "del chat (p. ej. -1001234567890; el panel y el evento "
                "telegram.message.dropped lo muestran), un @nombre público, o {wildcard!r} "
                "para todos los chats de los que recibe este bot."
            ),
            "bad_bot_key": (
                "La clave del bot de Telegram {key!r} debe tener de 1 a 64 caracteres: "
                "minúsculas, dígitos, '_' o '-', empezando por una letra o un dígito."
            ),
            "webhook_needs_secret": (
                "El bot de Telegram {key!r} usa el transporte webhook pero no nombra ningún "
                "webhook_secret. Solución: guarda un valor aleatorio en el almacén de "
                "secretos (PUT /api/secrets/<nombre>), nómbralo aquí y pasa el mismo valor "
                "como secret_token cuando llames a setWebhook de Telegram; sin él, el "
                "endpoint acepta una actualización de cualquiera que adivine la clave del "
                "bot."
            ),
            "messenger_needs_to": (
                "Un destino de mensajero necesita `to`: el handle (o la consulta de difusión) "
                "al que se dirige el sobre."
            ),
            "inbox_needs_vault": (
                "Un destino de bandeja necesita `vault`: en la inbox/ de qué memoria "
                "registrada se guarda la captura."
            ),
            "to_only_messenger": "`to` solo tiene sentido para kind: messenger, no para {kind!r}.",
            "vault_only_inbox": "`vault` solo tiene sentido para kind: inbox, no para {kind!r}.",
            "agent_needs_agents": (
                "Un destino de agente necesita `agents`: el nombre del agente de "
                "palaia (o varios, y entonces un mensaje nombra a uno con @<name>)."
            ),
            "agents_only_agent": "`agents` solo tiene sentido para kind: agent, no para {kind!r}.",
            "agents_twice": "`agents` nombra un agente dos veces.",
            "target_needs_name": (
                "Un destino target necesita `target`: el nombre de un destino de agente (una "
                "rutina de Claude Code, Managed Agents, un agente de espacio de trabajo de "
                "ChatGPT o un servicio HTTP)."
            ),
            "target_only_target": (
                "`target` solo tiene sentido para kind: target, no para {kind!r}."
            ),
            "calls_only_target": (
                "`max_calls_per_hour` solo tiene sentido para kind: target, no para {kind!r}."
            ),
            "senders_twice": "`senders` nombra dos veces al usuario de Telegram {sender}.",
            "bad_sender": (
                "`senders` contiene IDs de usuario de Telegram, y {sender!r} no lo es. "
                "Solución: usa el ID numérico de cada persona (la lista de mensajes "
                "recientes lo muestra cuando escribe)."
            ),
            "session_needs_name": (
                "Un destino session necesita `session`: el nombre del canal con el que "
                "escucha una sesión de Claude Code (PALAIA_CHANNEL en el plugin palaia-channel)."
            ),
            "bad_session_name": (
                "El nombre de canal {name!r} debe tener de 1 a 64 caracteres entre letras "
                "minúsculas, dígitos, '_' o '-', y empezar por una letra o un dígito."
            ),
            "session_needs_profile": (
                "Un destino session necesita `profile`: el conjunto de herramientas cuya "
                "sesión de Claude Code recibe — el conjunto de herramientas de la clave "
                "de acceso que usa el plugin palaia-channel."
            ),
            "session_only_session": (
                "`session` solo tiene sentido para kind: session, no para {kind!r}."
            ),
            "profile_only_session": (
                "`profile` (el conjunto de herramientas) solo tiene sentido para kind: session, "
                "no para {kind!r}."
            ),
            "bot_twice": (
                "La clave de bot de Telegram {key!r} está configurada dos veces; las claves "
                "direccionan un bot en todas partes (rutas, permisos, llamadas a "
                "herramientas) y deben ser únicas."
            ),
            "route_twice": (
                "La ruta de Telegram {bot}/{chat} está configurada dos veces; un (bot, chat) "
                "tiene exactamente un destino: pon la segunda en otro chat, o reparte desde "
                "el destino."
            ),
            "route_unknown_bot": (
                "La ruta de Telegram para {bot}/{chat} nombra el bot {bot!r}, que no está "
                "configurado en telegram.bots (configurados: {configured}). Solución: añade "
                "el bot o quita la ruta; tal como está, nada coincidiría nunca con ella."
            ),
            "grant_unknown_bot": (
                "El permiso de Telegram para el conjunto de herramientas {profile!r} nombra "
                "los bots {unknown}, que no están configurados en telegram.bots (configurados: "
                "{configured})."
            ),
            "none": "ninguno",
        },
        "fr": {
            "bad_chat_ref": (
                "{ref!r} n'est pas une référence de conversation utilisable. Solution : "
                "utilise l'id numérique de la conversation (p. ex. -1001234567890 — le "
                "tableau de bord et l'événement telegram.message.dropped l'affichent), un "
                "@nom public, ou {wildcard!r} pour toutes les conversations dont ce bot "
                "reçoit."
            ),
            "bad_bot_key": (
                "La clé de bot Telegram {key!r} doit faire de 1 à 64 caractères : minuscules, "
                "chiffres, '_' ou '-', en commençant par une lettre ou un chiffre."
            ),
            "webhook_needs_secret": (
                "Le bot Telegram {key!r} utilise le transport webhook mais ne nomme aucun "
                "webhook_secret. Solution : stocke une valeur aléatoire dans le stock de "
                "secrets (PUT /api/secrets/<nom>), nomme-la ici et donne la même valeur comme "
                "secret_token quand tu appelles setWebhook de Telegram — sans elle, "
                "l'endpoint accepte une mise à jour de n'importe qui devinant la clé du bot."
            ),
            "messenger_needs_to": (
                "Une destination de messagerie a besoin de `to` : le handle (ou la requête de "
                "diffusion) auquel l'enveloppe est adressée."
            ),
            "inbox_needs_vault": (
                "Une destination de boîte a besoin de `vault` : dans l'inbox/ de quelle "
                "mémoire enregistrée la capture arrive."
            ),
            "to_only_messenger": "`to` n'a de sens que pour kind: messenger, pas pour {kind!r}.",
            "vault_only_inbox": "`vault` n'a de sens que pour kind: inbox, pas pour {kind!r}.",
            "agent_needs_agents": (
                "Une destination agent a besoin de `agents` : le nom de l'agent "
                "palaia (ou de plusieurs, et un message en nomme alors un avec @<name>)."
            ),
            "agents_only_agent": "`agents` n'a de sens que pour kind: agent, pas pour {kind!r}.",
            "agents_twice": "`agents` nomme un agent deux fois.",
            "target_needs_name": (
                "Une destination target a besoin de `target` : le nom d'une cible d'agent (une "
                "routine Claude Code, Managed Agents, un agent d'espace de travail ChatGPT ou un "
                "service HTTP)."
            ),
            "target_only_target": "`target` n'a de sens que pour kind: target, pas pour {kind!r}.",
            "calls_only_target": (
                "`max_calls_per_hour` n'a de sens que pour kind: target, pas pour {kind!r}."
            ),
            "senders_twice": "`senders` nomme deux fois l’utilisateur Telegram {sender}.",
            "bad_sender": (
                "`senders` contient des identifiants d’utilisateurs Telegram, et {sender!r} "
                "n’en est pas un. Solution : utilisez l’identifiant numérique de chaque "
                "personne (la liste des messages récents l’affiche dès qu’elle écrit)."
            ),
            "session_needs_name": (
                "Une destination session a besoin de `session` : le nom du canal sous "
                "lequel une session Claude Code écoute (PALAIA_CHANNEL dans le plugin "
                "palaia-channel)."
            ),
            "bad_session_name": (
                "Le nom de canal {name!r} doit compter 1 à 64 caractères parmi lettres "
                "minuscules, chiffres, '_' ou '-', et commencer par une lettre ou un chiffre."
            ),
            "session_needs_profile": (
                "Une destination session a besoin de `profile` : le jeu d'outils dont la "
                "session Claude Code reçoit — le jeu d'outils de la clé d'accès "
                "qu'utilise le plugin palaia-channel."
            ),
            "session_only_session": (
                "`session` n'a de sens que pour kind: session, pas pour {kind!r}."
            ),
            "profile_only_session": (
                "`profile` (le jeu d'outils) n'a de sens que pour kind: session, pas pour {kind!r}."
            ),
            "bot_twice": (
                "La clé de bot Telegram {key!r} est configurée deux fois ; les clés "
                "adressent un bot partout (routes, droits, appels d'outils) et doivent être "
                "uniques."
            ),
            "route_twice": (
                "La route Telegram {bot}/{chat} est configurée deux fois ; un (bot, "
                "conversation) a exactement une destination — mets la seconde sur une autre "
                "conversation, ou répartis plutôt depuis la destination."
            ),
            "route_unknown_bot": (
                "La route Telegram pour {bot}/{chat} nomme le bot {bot!r}, qui n'est pas "
                "configuré sous telegram.bots (configurés : {configured}). Solution : ajoute "
                "le bot ou retire la route — telle qu'elle est écrite, rien ne lui "
                "correspondrait jamais."
            ),
            "grant_unknown_bot": (
                "Le droit Telegram du jeu d'outils {profile!r} nomme les bots {unknown}, qui ne "
                "sont pas configurés sous telegram.bots (configurés : {configured})."
            ),
            "none": "aucun",
        },
        "it": {
            "bad_chat_ref": (
                "{ref!r} non è un riferimento di chat utilizzabile. Soluzione: usa l'id "
                "numerico della chat (es. -1001234567890: lo mostrano la dashboard e "
                "l'evento telegram.message.dropped), un @nome pubblico, oppure {wildcard!r} "
                "per ogni chat da cui questo bot riceve."
            ),
            "bad_bot_key": (
                "La chiave del bot Telegram {key!r} deve avere da 1 a 64 caratteri: "
                "minuscole, cifre, '_' o '-', iniziando con una lettera o una cifra."
            ),
            "webhook_needs_secret": (
                "Il bot Telegram {key!r} usa il trasporto webhook ma non indica alcun "
                "webhook_secret. Soluzione: salva un valore casuale nell'archivio dei "
                "segreti (PUT /api/secrets/<nome>), indicalo qui e passa lo stesso valore "
                "come secret_token quando chiami setWebhook di Telegram: senza, l'endpoint "
                "accetta un aggiornamento da chiunque indovini la chiave del bot."
            ),
            "messenger_needs_to": (
                "Una destinazione messenger ha bisogno di `to`: l'handle (o la query "
                "dell'annuncio a tutti) a cui è indirizzata la busta."
            ),
            "inbox_needs_vault": (
                "Una destinazione inbox ha bisogno di `vault`: nella inbox/ di quale memoria "
                "registrata finisce la cattura."
            ),
            "to_only_messenger": "`to` ha senso solo per kind: messenger, non per {kind!r}.",
            "vault_only_inbox": "`vault` ha senso solo per kind: inbox, non per {kind!r}.",
            "agent_needs_agents": (
                "Una destinazione agente ha bisogno di `agents`: il nome dell'agente "
                "palaia (o di più agenti, e un messaggio ne nomina allora uno con @<name>)."
            ),
            "agents_only_agent": "`agents` ha senso solo per kind: agent, non per {kind!r}.",
            "agents_twice": "`agents` nomina un agente due volte.",
            "target_needs_name": (
                "Una destinazione target ha bisogno di `target`: il nome di una destinazione "
                "agente (una routine di Claude Code, Managed Agents, un agente del workspace "
                "ChatGPT o un servizio HTTP)."
            ),
            "target_only_target": "`target` ha senso solo per kind: target, non per {kind!r}.",
            "calls_only_target": (
                "`max_calls_per_hour` ha senso solo per kind: target, non per {kind!r}."
            ),
            "senders_twice": "`senders` nomina due volte l’utente Telegram {sender}.",
            "bad_sender": (
                "`senders` contiene ID di utenti Telegram, e {sender!r} non lo è. "
                "Soluzione: usa l’ID numerico di ogni persona (l’elenco dei messaggi "
                "recenti lo mostra quando scrive)."
            ),
            "session_needs_name": (
                "Una destinazione session richiede `session`: il nome del canale con cui "
                "ascolta una sessione di Claude Code (PALAIA_CHANNEL nel plugin palaia-channel)."
            ),
            "bad_session_name": (
                "Il nome del canale {name!r} deve avere da 1 a 64 caratteri tra lettere "
                "minuscole, cifre, '_' o '-', e iniziare con una lettera o una cifra."
            ),
            "session_needs_profile": (
                "Una destinazione session richiede `profile`: il set di strumenti la cui "
                "sessione di Claude Code riceve — il set di strumenti della chiave "
                "di accesso usata dal plugin palaia-channel."
            ),
            "session_only_session": "`session` ha senso solo per kind: session, non per {kind!r}.",
            "profile_only_session": (
                "`profile` (il set di strumenti) ha senso solo per kind: session, non per {kind!r}."
            ),
            "bot_twice": (
                "La chiave del bot Telegram {key!r} è configurata due volte; le chiavi "
                "indirizzano un bot ovunque (route, permessi, chiamate agli strumenti) e "
                "devono essere uniche."
            ),
            "route_twice": (
                "La route Telegram {bot}/{chat} è configurata due volte; un (bot, chat) ha "
                "esattamente una destinazione: metti la seconda su un'altra chat, oppure "
                "smista dalla destinazione."
            ),
            "route_unknown_bot": (
                "La route Telegram per {bot}/{chat} indica il bot {bot!r}, che non è "
                "configurato in telegram.bots (configurati: {configured}). Soluzione: "
                "aggiungi il bot o rimuovi la route: così com'è scritta, nulla "
                "corrisponderebbe mai."
            ),
            "grant_unknown_bot": (
                "Il permesso Telegram per il set di strumenti {profile!r} indica i bot "
                "{unknown}, che non sono configurati in telegram.bots (configurati: "
                "{configured})."
            ),
            "none": "nessuno",
        },
    },
)


class TelegramConfigError(ValueError):
    """A ``telegram:`` section that is structurally valid but unsatisfiable —
    a route naming a bot that is not configured, a grant naming one, a
    webhook bot with no ``webhook_secret``.

    Raised by :meth:`TelegramSettings.check_consistency`, which
    :class:`palaia_hub.config.HubConfig` runs at load time so the operator
    hears about it when they save the file, not when the first message
    arrives.
    """


def normalise_chat_ref(ref: str) -> str:
    """Return ``ref`` in the one form routing and sending both compare on.

    A numeric id keeps its digits and sign; a ``@name`` is lowercased (usernames
    are case-insensitive on Telegram, and an operator who typed ``@Ops`` must
    match the ``@ops`` the API reports); the wildcard passes through.

    Raises:
        TelegramConfigError: the reference is neither, so it could never
            match anything — a silent never-matching route is the worst
            possible failure mode for a routing table.
    """
    text = ref.strip()
    if text == CHAT_WILDCARD:
        return CHAT_WILDCARD
    if _CHAT_ID_RE.match(text):
        return text
    lowered = text.lower()
    if _USERNAME_RE.match(lowered):
        return lowered
    raise TelegramConfigError(_T("bad_chat_ref", ref=ref, wildcard=CHAT_WILDCARD))


class TelegramBotConfig(BaseModel):
    """One Telegram bot this hub serves.

    A hub runs several of these side by side — that is the point of the
    ``(bot, chat)`` routing key: a message through the ``support`` bot in the
    ``ops`` channel can land somewhere else than one through the ``personal``
    bot in a direct chat.
    """

    model_config = ConfigDict(extra="forbid")

    #: This bot's hub-side key. See :data:`_KEY_RE`.
    key: str
    #: The name of the secret holding this bot's Bot API token. Never the
    #: token — see the module docstring.
    token_secret: str
    #: Display name for the dashboard. ``None`` shows the key.
    label: str | None = None
    #: How updates reach the hub. ``polling`` works behind NAT and in
    #: ``locked`` mode, and is the default for exactly that reason;
    #: ``webhook`` needs a public URL and therefore a ``cloud``/``open`` hub.
    transport: TransportKind = "polling"
    #: In ``webhook`` transport: the name of the secret holding the value
    #: Telegram echoes in ``X-Telegram-Bot-Api-Secret-Token``. Required for
    #: a webhook bot — an unverified webhook endpoint is an open inbox for
    #: anyone who guesses the bot key.
    webhook_secret: str | None = None
    #: Switch the bot off without deleting its routes.
    enabled: bool = True

    @field_validator("key")
    @classmethod
    def _check_key(cls, value: str) -> str:
        if not _KEY_RE.match(value):
            raise ValueError(_T("bad_bot_key", key=value))
        return value

    @model_validator(mode="after")
    def _check_webhook_secret(self) -> TelegramBotConfig:
        if self.transport == "webhook" and not (self.webhook_secret or "").strip():
            raise ValueError(_T("webhook_needs_secret", key=self.key))
        return self


class TelegramDestination(BaseModel):
    """Where a routed message lands: one of the hub's existing surfaces.

    There is no ``kind: automation``: automations fire off the hub's event
    bus (:mod:`palaia_hub.automations.dispatcher` subscribes to it), so
    ``kind: event`` is how a Telegram message triggers an automation. Stated
    here rather than discovered by an operator who wrote ``kind: automation``
    and got a validation error with no hint.

    ``kind: agent`` starts a palaia agent (SPEC-704). ``kind: session``
    (issue #494) hands the message to a live Claude Code session that opened
    a channel under :attr:`session` for the tool set :attr:`profile` — see
    :mod:`palaia_hub.telegram.channels` and ``v3/docs/telegram.md`` §11.
    ``kind: target`` (issue #1103) hands it to an agent target by name: a
    Claude Code routine, Managed Agents, a ChatGPT workspace agent or an HTTP
    service (``v3/docs/targets.md``); where the target can answer, its answer
    comes back to the chat.
    """

    model_config = ConfigDict(extra="forbid")

    kind: DestinationKind
    #: ``messenger``: an AI app (``app:claude-code``), a project
    #: (``project:<words>``), a recipient handle, or a broadcast query
    #: (``*``/``capability:<tag>``) — whatever
    #: :meth:`palaia_hub.messenger.service.MessengerService.send_as_owner`
    #: accepts. The envelope is sent *as the owner*: a Telegram message is
    #: the human talking, and the human has no session handle to speak from.
    to: str | None = None
    #: ``messenger``: the envelope type and urgency to mint. ``inform`` by
    #: default — a relayed message is news, not an order.
    message_type: Literal["request", "inform", "question", "handoff", "broadcast"] = "inform"
    urgency: Literal["low", "normal", "high"] = "normal"
    #: ``inbox``: which registered vault's ``inbox/`` the note lands in.
    vault: str | None = None
    #: ``event``: a short label distinguishing this route's events from
    #: another's, carried as ``data.label``. ``None`` uses the route's bot
    #: and chat, which is what a single-route hub wants anyway.
    label: str | None = None
    #: ``agent`` (SPEC-704): the palaia agent(s) a message in this chat
    #: starts a run of, by name. With more than one, a message names the one
    #: it is for with ``@<name>``.
    agents: list[str] | None = None
    #: ``session`` (issue #494): the channel name a Claude Code session
    #: listens under (``PALAIA_CHANNEL`` in the palaia-channel plugin). The
    #: newest live session of :attr:`profile` that opened this name receives
    #: the message.
    session: str | None = None
    #: ``session``: the MCP profile whose sessions may receive. A session of
    #: any other profile never does, whatever name it opens.
    profile: str | None = None
    #: ``target`` (issue #1103): the agent target's name.
    target: str | None = None
    #: ``target``: the most calls this route makes per hour; further
    #: messages are not handed on. Defaults to
    #: :data:`DEFAULT_TARGET_CALLS_PER_HOUR`.
    max_calls_per_hour: int | None = Field(None, ge=1, le=1000)

    @model_validator(mode="after")
    def _check_kind_fields(self) -> TelegramDestination:
        if self.kind == "messenger" and not (self.to or "").strip():
            raise ValueError(_T("messenger_needs_to"))
        if self.kind == "inbox" and not (self.vault or "").strip():
            raise ValueError(_T("inbox_needs_vault"))
        if self.kind == "session":
            name = (self.session or "").strip()
            if not name:
                raise ValueError(_T("session_needs_name"))
            if not SESSION_NAME_RE.match(name):
                raise ValueError(_T("bad_session_name", name=name))
            self.session = name
            profile = (self.profile or "").strip()
            if not profile:
                raise ValueError(_T("session_needs_profile"))
            self.profile = profile
        if self.kind != "session" and self.session is not None:
            raise ValueError(_T("session_only_session", kind=self.kind))
        if self.kind != "session" and self.profile is not None:
            raise ValueError(_T("profile_only_session", kind=self.kind))
        if self.kind != "messenger" and self.to is not None:
            raise ValueError(_T("to_only_messenger", kind=self.kind))
        if self.kind != "inbox" and self.vault is not None:
            raise ValueError(_T("vault_only_inbox", kind=self.kind))
        if self.kind == "agent" and not self.agents:
            raise ValueError(_T("agent_needs_agents"))
        if self.kind != "agent" and self.agents is not None:
            raise ValueError(_T("agents_only_agent", kind=self.kind))
        if self.agents is not None and len(set(self.agents)) != len(self.agents):
            raise ValueError(_T("agents_twice"))
        if self.kind == "target":
            name = (self.target or "").strip()
            if not name:
                raise ValueError(_T("target_needs_name"))
            self.target = name
            if self.max_calls_per_hour is None:
                self.max_calls_per_hour = DEFAULT_TARGET_CALLS_PER_HOUR
        else:
            if self.target is not None:
                raise ValueError(_T("target_only_target", kind=self.kind))
            if self.max_calls_per_hour is not None:
                raise ValueError(_T("calls_only_target", kind=self.kind))
        return self

    def describe(self) -> str:
        """A one-line, credential-free rendering for logs and events."""
        if self.kind == "messenger":
            return f"messenger:{self.to}"
        if self.kind == "inbox":
            return f"inbox:{self.vault}"
        if self.kind == "agent":
            return f"agent:{','.join(self.agents or [])}"
        if self.kind == "session":
            return f"session:{self.profile}/{self.session}"
        if self.kind == "target":
            return f"target:{self.target}"
        return "event"


class TelegramRoute(BaseModel):
    """One ``(bot, chat) → destination`` rule.

    Order in ``config.yaml`` does not decide which rule wins — specificity
    does, resolved by :class:`palaia_hub.telegram.routing.RoutingTable`. An
    operator reordering the list never silently changes where a message
    goes.
    """

    model_config = ConfigDict(extra="forbid")

    bot: str
    #: A numeric chat id, a public ``@name``, or :data:`CHAT_WILDCARD`.
    chat: str = CHAT_WILDCARD
    destination: TelegramDestination
    #: Issue #1083: the Telegram user ids whose messages this rule delivers.
    #: Empty (the default): everyone who can write in the chat. A message
    #: from anyone else — or with no sender, like a channel post — is not
    #: delivered, and the recent list says why. A rule that names its
    #: senders vouches for *who* wrote, which is what lets a ``kind:
    #: session`` rule relay Claude Code's tool approvals to them.
    senders: list[int] = Field(default_factory=list)

    @field_validator("chat")
    @classmethod
    def _check_chat(cls, value: str) -> str:
        return normalise_chat_ref(value)

    @field_validator("senders", mode="before")
    @classmethod
    def _check_senders(cls, value: Any) -> Any:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError(_T("bad_sender", sender=value))
        seen: set[int] = set()
        ids: list[int] = []
        for item in value:
            # A user id, as a number or as its digits; never a bool or an
            # @name — a username can change hands, an id cannot.
            text = str(item).strip() if not isinstance(item, bool) else ""
            if not text.isdigit() or int(text) <= 0:
                raise ValueError(_T("bad_sender", sender=item))
            sender = int(text)
            if sender in seen:
                raise ValueError(_T("senders_twice", sender=sender))
            seen.add(sender)
            ids.append(sender)
        return ids

    def admits(self, sender_id: int | None) -> bool:
        """Whether this rule delivers a message from ``sender_id``."""
        return not self.senders or (sender_id is not None and sender_id in self.senders)


class TelegramGrant(BaseModel):
    """What one MCP profile may *send* through: the outbound fence.

    Default-deny, and deliberately keyed by gateway profile path rather than
    by session handle: the profile is what an operator actually configures
    and what a client's token is scoped to, and it is already the unit the
    rest of the gateway authorises on. A profile with no grant here can call
    ``telegram_send`` and will be refused by name — there is no implicit
    "everything" for an unlisted profile.

    The default-deny is at the level of the *entry*, not the fields: writing
    an entry for a profile and leaving ``bots``/``chats`` unset means "any
    configured bot, any chat", because that is what an operator who bothered
    to name the profile and nothing else meant. Narrowing is done by listing.
    An entry with an empty list — ``chats: []`` — denies everything, and is
    how a profile is switched off without deleting its entry.
    """

    model_config = ConfigDict(extra="forbid")

    #: The gateway profile path (``gateway.profiles[].path``).
    profile: str
    #: Bot keys this profile may address. Unset means every configured bot.
    bots: list[str] = Field(default_factory=lambda: [CHAT_WILDCARD])
    #: Chat references this profile may address. Unset means every chat.
    chats: list[str] = Field(default_factory=lambda: [CHAT_WILDCARD])

    @field_validator("chats")
    @classmethod
    def _check_chats(cls, value: list[str]) -> list[str]:
        return [normalise_chat_ref(chat) for chat in value]

    def allows(self, bot: str, chat: str) -> bool:
        """Whether this grant covers sending to ``chat`` through ``bot``."""
        bot_ok = CHAT_WILDCARD in self.bots or bot in self.bots
        chat_ok = CHAT_WILDCARD in self.chats or normalise_chat_ref(chat) in self.chats
        return bot_ok and chat_ok


class TelegramSettings(BaseModel):
    """The ``telegram:`` section of ``config.yaml``.

    Absent (``None`` on :class:`palaia_hub.config.HubConfig`, the default)
    means the connector does not exist: no poller, no webhook endpoint, and
    every profile's ``telegram: true`` flag mounts nothing. Present with an
    empty ``bots`` list is the same thing said out loud.
    """

    model_config = ConfigDict(extra="forbid")

    bots: list[TelegramBotConfig] = Field(default_factory=list)
    routes: list[TelegramRoute] = Field(default_factory=list)
    #: The outbound fence. See :class:`TelegramGrant`.
    grants: list[TelegramGrant] = Field(default_factory=list)
    #: Long-poll timeout in seconds handed to ``getUpdates``. Telegram holds
    #: the request open this long when nothing is happening, which is what
    #: makes long polling cheap rather than a busy loop.
    poll_timeout_seconds: float = Field(30.0, gt=0, le=60)

    @model_validator(mode="after")
    def _check_unique_bots(self) -> TelegramSettings:
        seen: set[str] = set()
        for bot in self.bots:
            if bot.key in seen:
                raise ValueError(_T("bot_twice", key=bot.key))
            seen.add(bot.key)
        return self

    @model_validator(mode="after")
    def _check_unique_routes(self) -> TelegramSettings:
        seen: set[tuple[str, str]] = set()
        for route in self.routes:
            key = (route.bot, route.chat)
            if key in seen:
                raise ValueError(_T("route_twice", bot=route.bot, chat=route.chat))
            seen.add(key)
        return self

    def bot(self, key: str) -> TelegramBotConfig | None:
        """The bot configured under ``key``, or ``None``."""
        for bot in self.bots:
            if bot.key == key:
                return bot
        return None

    def grant(self, profile: str) -> TelegramGrant | None:
        """The grant for ``profile``, or ``None`` — which means *deny*."""
        for grant in self.grants:
            if grant.profile == profile:
                return grant
        return None

    def check_consistency(self) -> None:
        """Refuse a section whose cross-references do not resolve.

        Structural validity is pydantic's job and already done by the time
        this runs; this is the layer above it — a route pointing at a bot
        that is not configured is a message that will silently never be
        delivered, which is exactly the class of mistake a config file
        should not be able to hold quietly.

        Raises:
            TelegramConfigError: naming the offending route or grant.
        """
        keys = {bot.key for bot in self.bots}
        for route in self.routes:
            if route.bot not in keys:
                raise TelegramConfigError(
                    _T(
                        "route_unknown_bot",
                        bot=route.bot,
                        chat=route.chat,
                        configured=sorted(keys) or _T("none"),
                    )
                )
        for grant in self.grants:
            unknown = [b for b in grant.bots if b != CHAT_WILDCARD and b not in keys]
            if unknown:
                raise TelegramConfigError(
                    _T(
                        "grant_unknown_bot",
                        profile=grant.profile,
                        unknown=unknown,
                        configured=sorted(keys) or _T("none"),
                    )
                )


# -- the normalised inbound record --------------------------------------------


class Attachment(BaseModel):
    """A media reference on an inbound message — a *reference*, never bytes.

    Downloading is explicitly out of scope for the first cut (the issue says
    so), and this shape is what makes that honest: the hub records which file
    Telegram is holding and how big it is, so a later cut can fetch it
    without re-reading the update.
    """

    model_config = ConfigDict(extra="forbid")

    kind: Literal["photo", "document", "audio", "video", "voice", "animation", "sticker"]
    file_id: str
    file_unique_id: str
    file_name: str | None = None
    mime_type: str | None = None
    file_size: int | None = None


class InboundMessage(BaseModel):
    """One inbound Telegram message, normalised into the hub's own shape.

    Every field a route, a destination or the dashboard needs, and nothing
    Telegram-specific beyond the ids required to answer: *which bot received
    it, which chat it came from, who sent it, what it says, which message it
    is, and when*. The raw update is not kept — it is a moving target
    (Telegram adds fields continuously) and a copy of it in three surfaces is
    three things to keep in sync.
    """

    model_config = ConfigDict(extra="forbid")

    #: The hub-side bot key that received this — not the bot's Telegram id.
    bot: str
    update_id: int
    message_id: int
    chat_id: int
    chat_type: str
    chat_title: str | None = None
    #: The chat's public ``@name`` without the ``@``, when it has one.
    chat_username: str | None = None
    sender_id: int | None = None
    sender_username: str | None = None
    sender_name: str | None = None
    #: The language of the sender's Telegram app: what palaia itself answers in.
    sender_language: str | None = None
    #: The message text (or a media caption). Empty for a media-only message.
    text: str = ""
    attachments: list[Attachment] = Field(default_factory=list)
    #: Telegram's own timestamp, unix seconds.
    date: float = 0.0
    #: The message this one replies to, inside Telegram.
    reply_to_message_id: int | None = None
    #: Whether this arrived as an ``edited_message``/``edited_channel_post``.
    edited: bool = False

    @property
    def chat_ref(self) -> str:
        """This chat as a routing key: its numeric id, always.

        The id, not the ``@name``, because every chat has one and only some
        have a name — :class:`palaia_hub.telegram.routing.RoutingTable` tries
        the name too, for the operator's convenience, but the id is the
        identity.
        """
        return str(self.chat_id)

    @property
    def chat_label(self) -> str:
        """A short human label for a subject line or a log: title, ``@name``
        or the bare id, in that order of usefulness."""
        if self.chat_title:
            return self.chat_title
        if self.chat_username:
            return f"@{self.chat_username}"
        return str(self.chat_id)

    @property
    def sender_label(self) -> str:
        """Who sent it, as a human would say it. ``"(channel)"`` when
        Telegram reports no sender, which is the normal case for a post in a
        broadcast channel."""
        if self.sender_name and self.sender_username:
            return f"{self.sender_name} (@{self.sender_username})"
        if self.sender_name:
            return self.sender_name
        if self.sender_username:
            return f"@{self.sender_username}"
        return "(channel)"

    def metadata(self) -> dict[str, object]:
        """This message **without its text**, for the event bus.

        The same rule SPEC-403 fixed for envelopes
        (:class:`palaia_hub.messenger.models.EnvelopeMetadata`: "a body on a
        bus is a body in every webhook receiver's logs") applied to a
        Telegram message, which is if anything more sensitive — it is a
        human's words, not an agent's. ``text_chars`` is the honest
        substitute: how much there is to read, without reading it.

        The one route that *does* put text on the bus is ``kind: event``, and
        an operator gets that only by writing it down — see
        :meth:`palaia_hub.telegram.service.TelegramService.handle_update`.
        """
        return {
            "bot": self.bot,
            "chat_id": self.chat_id,
            "chat_type": self.chat_type,
            "chat_username": self.chat_username,
            "message_id": self.message_id,
            "sender_id": self.sender_id,
            "sender_username": self.sender_username,
            "text_chars": len(self.text),
            "attachments": [a.kind for a in self.attachments],
            "reply_to_message_id": self.reply_to_message_id,
            "edited": self.edited,
            "date": self.date,
        }


class SentMessage(BaseModel):
    """What an outbound call actually did — the tool's structured result."""

    model_config = ConfigDict(extra="forbid")

    bot: str
    chat_id: int
    message_id: int
    #: The Telegram message this one answers, when it is a reply.
    reply_to_message_id: int | None = None
    text_chars: int = 0


class DeletedMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bot: str
    chat_id: int
    message_id: int
    deleted: bool


class DispatchOutcome(BaseModel):
    """What the hub did with one inbound message.

    Returned by
    :meth:`palaia_hub.telegram.service.TelegramService.handle_update` and
    carried into the ``telegram.message.*`` events. ``routed=False`` is a
    perfectly ordinary outcome — a bot in a chat nobody wrote a rule for —
    and is reported rather than logged away, because "my message vanished"
    is the first thing an operator will ask about.
    """

    model_config = ConfigDict(extra="forbid")

    bot: str
    #: ``None`` when the update was not a message at all (a callback query,
    #: say): nothing to route, nothing dropped.
    message: InboundMessage | None = None
    routed: bool = False
    destination: str | None = None
    delivered: bool = False
    #: One line naming what happened, in the operator's language. Never a
    #: stack trace and never a credential.
    detail: str = ""
    #: The same line as a :class:`~palaia_hub.i18n.Text`, where it is one, for
    #: the dashboard to say in the reader's language. Never sent on.
    text: Any = Field(default=None, exclude=True)


class ChatInfo(BaseModel):
    """One addressable chat, as ``telegram_list_chats`` reports it.

    Built from configuration, not from a Bot API call: Telegram has no
    "list my chats" method (a bot learns a chat exists by receiving from it),
    and an agent needs to know what it is *allowed* to address anyway — which
    is a hub-side fact, not a Telegram one.
    """

    model_config = ConfigDict(extra="forbid")

    bot: str
    chat: str
    #: Where inbound traffic from this chat goes, or ``None`` when no route
    #: claims it — visible to the agent on purpose: "I can send here but
    #: nothing routes back" is worth knowing before starting a conversation.
    destination: str | None = None
    #: Whether the calling profile may send here.
    can_send: bool = True


# -- what the dashboard panel shows (issue #439) -----------------------------


#: How many inbound messages the dashboard's "Recent messages" list keeps —
#: one ring for the whole hub, not one per bot, newest pushing the oldest
#: out. In memory only: a restart empties it, which is the point (ADR-006:
#: no message store).
DEFAULT_RECENT_SIZE = 50


class RecentMessage(BaseModel):
    """What the hub did with one inbound message, as the dashboard lists it.

    Picked from :meth:`InboundMessage.metadata` — and deliberately narrower
    than it: no sender field (only a rule that names its senders puts a
    refused sender's numeric id into ``detail``, so the owner can add them —
    issue #1083), and **no field the text could go in**, so the list
    stays metadata-only by construction rather than by remembering not to
    fill one in (the same shape :class:`SentMessage` has for a token).
    ``candidates`` is what replaces "read the log line" for an operator
    writing their first route: the chat keys a rule could have used.
    """

    model_config = ConfigDict(extra="forbid")

    #: When the hub handled it (hub clock, unix seconds) — not Telegram's
    #: own ``date``, which a delayed redelivery would make look old.
    at: float
    bot: str
    chat_id: int
    chat_type: str
    chat_username: str | None = None
    message_id: int
    text_chars: int = 0
    routed: bool = False
    #: :meth:`TelegramDestination.describe` of the route that claimed it.
    destination: str | None = None
    delivered: bool = False
    #: The outcome's one line, token-scrubbed and cut short.
    detail: str = ""
    #: A dropped message only: the chat keys tried, most specific first.
    candidates: list[str] | None = None
    _detail_text: Text | None = PrivateAttr(default=None)

    def explain(self, detail: str | Text) -> RecentMessage:
        """Set the outcome's line; a ``Text`` is said in the reader's language."""
        self.detail = str(detail)
        self._detail_text = detail if isinstance(detail, Text) else None
        return self

    @model_serializer(mode="wrap")
    def _in_the_readers_language(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        data: dict[str, object] = handler(self)
        if self._detail_text is not None:
            data["detail"] = str(self._detail_text)
        return data


class BotCheck(BaseModel):
    """The last on-demand connection check of one bot (``getMe``).

    Cached by :class:`palaia_hub.telegram.runtime.TelegramRuntime` until
    the next check, so the dashboard can show it on every refetch without
    ever calling Telegram from a read.
    """

    model_config = ConfigDict(extra="forbid")

    ok: bool
    #: The bot's Telegram ``@username`` (without the ``@``), when it answered.
    username: str | None = None
    checked_at: float
    #: Why it failed, token-scrubbed and cut short. ``None`` when ``ok``.
    #: English as stored; what the dashboard gets is in the language of the
    #: request (see :meth:`failed`).
    error: str | None = None
    _error_text: Text | None = PrivateAttr(default=None)

    @classmethod
    def failed(cls, *, checked_at: float, error: str, text: Text | None = None) -> BotCheck:
        """A failed check. ``text``: palaia's own words for it, kept to be put
        into the reader's language when shown (``error`` is its English)."""
        check = cls(ok=False, checked_at=checked_at, error=error)
        check._error_text = text
        return check

    @model_serializer(mode="wrap")
    def _in_the_readers_language(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        data: dict[str, object] = handler(self)
        if self._error_text is not None and data.get("error") is not None:
            data["error"] = str(self._error_text)
        return data


# -- errors -------------------------------------------------------------------


class TelegramError(Exception):
    """Base for every caller-facing connector failure. Its message is a
    ``str`` or a :class:`~palaia_hub.i18n.Text` (:attr:`message`) the dashboard
    puts into the reader's language when it shows it.

    Turned into a ``ToolResult(is_error=True, ...)`` by
    :mod:`palaia_hub.gateway.telegram_tools` and never allowed to escape as
    an uncaught exception — the same convention ``StashError`` and
    ``MessengerError`` follow. Every subclass carries a message naming the
    fix, and **none of them ever carries a token**: see
    :mod:`palaia_hub.telegram.api`.
    """

    @property
    def message(self) -> str | Text:
        first = self.args[0] if self.args else ""
        return first if isinstance(first, str | Text) else str(self)


class MessageRefusedError(TelegramError):
    """The rule's destination does not take this message (issue #1387): an
    agent that is off, a memory that is gone. Its words never quote the
    message, so the dashboard shows them as they are.

    ``answer`` is what the person who wrote is told in the chat, or ``None``
    when only the owner can do something about it.
    """

    def __init__(self, reason: Text, *, answer: Text | None = None) -> None:
        super().__init__(reason)
        self.answer = answer


class UnknownBotError(TelegramError):
    """No bot is configured under that key (or it is switched off)."""


class NotPermittedError(TelegramError):
    """The calling profile has no grant covering this bot/chat."""


class MissingSecretError(TelegramError):
    """The bot is configured, but the secret it names holds nothing.

    The one failure an operator hits on day one — the bot was added to
    ``config.yaml`` before its token was put in the secret store — so the
    message names the store and the secret, and nothing else.
    """


class MessageTooLongError(TelegramError):
    """The outbound text is over :data:`MAX_MESSAGE_CHARS`."""


class NotOurMessageError(TelegramError):
    """Edit/delete was asked for a message this hub did not send.

    Telegram's own API would also refuse most of these, but not all — a bot
    can delete another member's message in a group it administrates. That is
    group moderation, which the issue puts out of scope, so the fence is
    here rather than left to the remote end.
    """


__all__ = [
    "MessageRefusedError",
    "ALLOWED_UPDATES",
    "CHAT_WILDCARD",
    "DEFAULT_RECENT_SIZE",
    "DEFAULT_SENT_LEDGER_SIZE",
    "MAX_MESSAGE_CHARS",
    "SESSION_NAME_RE",
    "Attachment",
    "BotCheck",
    "ChatInfo",
    "DeletedMessage",
    "DEFAULT_TARGET_CALLS_PER_HOUR",
    "DestinationKind",
    "DispatchOutcome",
    "InboundMessage",
    "MessageTooLongError",
    "MissingSecretError",
    "NotOurMessageError",
    "NotPermittedError",
    "RecentMessage",
    "SentMessage",
    "TelegramBotConfig",
    "TelegramConfigError",
    "TelegramDestination",
    "TelegramError",
    "TelegramGrant",
    "TelegramRoute",
    "TelegramSettings",
    "TransportKind",
    "UnknownBotError",
    "normalise_chat_ref",
]
