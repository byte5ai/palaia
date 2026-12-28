"""Connecting to an upstream: probes, proxies, credentials, teardown.

This is the only module that decrypts a secret (through
:class:`~palaia_hub.upstream.secrets.SecretStore`) and the only one that
builds a :class:`fastmcp.Client`. Two rules shape all of it:

**1. Mounting must never block hub startup, and a dead upstream must never
hang a profile** (SPEC-302 deliverable #4). Every client is built with an
explicit, bounded ``timeout``/``init_timeout``
(:attr:`~palaia_hub.upstream.models.UpstreamConfig.connect_timeout`), and
:meth:`UpstreamService.probe` swallows every connection failure into an
:class:`UpstreamStatus` with ``up=False`` and a one-line ``detail`` instead of
raising. Nothing in the mount path awaits a network round-trip: building a
proxy is plain object construction (verified against fastmcp 3.4.7 — a proxy
to an unreachable endpoint mounts fine), and fastmcp's own tool aggregator
already logs-and-skips a provider whose ``list_tools`` fails, so a profile
that mounts a down upstream still serves every other tool it has.

**2. The proxy uses the current client-backed-server mount**, not
``FastMCP.as_proxy()`` — deprecated in 3.4.7 (SPEC-002 FINDINGS Q1/Q2).
:func:`fastmcp.server.create_proxy` takes the (disconnected)
:class:`fastmcp.Client` this module builds and forwards every call over it.

A ``stdio`` upstream's :class:`~fastmcp.client.transports.StdioTransport` is
created **once per upstream** and cached, so repeated tool calls reuse one
child process rather than spawning one each time (fastmcp's
``keep_alive=True`` default). :meth:`UpstreamService.aclose` closes every
cached transport, which is what reaps those children at hub shutdown.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx
from fastmcp import Client
from fastmcp.client.transports import (
    ClientTransport,
    SSETransport,
    StdioTransport,
    StreamableHttpTransport,
)
from fastmcp.server import create_proxy
from fastmcp.server.providers.proxy import FastMCPProxy, StatefulProxyClient
from mcp.shared.exceptions import McpError

from ..i18n import Text, define_messages
from ..netroute.transport import RouteUnavailable, mcp_client_factory, process_route_env
from .models import UpstreamConfig
from .oauth import UpstreamOAuth
from .secrets import SecretStore, SecretStoreError
from .untrusted import UntrustedContentMiddleware

logger = logging.getLogger("palaia_hub.upstream.service")

#: Published on the event bus when an upstream's reachability changes.
EVENT_UP = "gateway.upstream.up"
EVENT_DOWN = "gateway.upstream.down"

_T = define_messages(
    "upstream_service",
    {
        "en": {
            "not_configured": "no external server configured under {key!r}",
            "not_checked": "Not checked yet.",
            "held": (
                "Not connected yet — palaia connects it once it has checked that its "
                "container runs the version you approved."
            ),
            "switched_off": "Switched off — nothing is connected.",
            "sign_in_needed": "Sign-in needed — sign in to it on the Add-ons page.",
            "no_answer": (
                "Did not answer within {seconds} seconds. Check that it is running and reachable."
            ),
            "connected_one": "Connected — 1 tool ({ms} ms).",
            "connected_many": "Connected — {count} tools ({ms} ms).",
            "no_sign_in_store": (
                "{name} needs a sign-in, but this hub keeps no "
                "sign-ins. Fix: run the hub with a home directory it can write to."
            ),
            "route_unavailable": (
                "{name} is not started: palaia's network route cannot be used right now, "
                "and palaia does not start it on this server's own connection instead. "
                "Settings › Network route shows why."
            ),
            "no_secret_store": (
                "{name} needs the stored secret {secret!r}, but this "
                "hub has no secret store. Fix: run the hub with a home directory "
                "it can write to."
            ),
            "secret_unusable": (
                "The access key of {name} (secret {secret!r}) holds characters no key "
                "has, such as a line break. Copy the key again and enter it anew."
            ),
            "header_unusable": (
                "The header {header} set for {name} holds characters no header can carry, "
                "such as a line break or a space at its end. Fix: correct it in palaia's "
                "config.yaml (headers, or value_template under auth)."
            ),
            "header_name_unusable": (
                "One of the headers set for {name} has a name no header can have. Fix: "
                "correct it in palaia's config.yaml (headers, or header under auth)."
            ),
            "secret_missing": (
                "{name} needs a secret called {secret!r}, which is "
                "not stored yet. Fix: add it under Settings (it is written once "
                "and never shown again)."
            ),
        },
        "de": {
            "not_configured": "Unter {key!r} ist kein externer Server eingerichtet.",
            "not_checked": "Noch nicht geprüft.",
            "held": (
                "Noch nicht verbunden — palaia verbindet es, sobald es geprüft hat, dass sein "
                "Container die Version ausführt, die du freigegeben hast."
            ),
            "switched_off": "Ausgeschaltet — nichts ist verbunden.",
            "sign_in_needed": "Anmeldung nötig — melde dich auf der Seite Add-ons dort an.",
            "no_answer": (
                "Keine Antwort innerhalb von {seconds} Sekunden. Prüf, ob er läuft und "
                "erreichbar ist."
            ),
            "connected_one": "Verbunden — 1 Tool ({ms} ms).",
            "connected_many": "Verbunden — {count} Tools ({ms} ms).",
            "no_sign_in_store": (
                "{name} braucht eine Anmeldung, aber dieser Hub speichert keine Anmeldungen. "
                "Starte den Hub mit einem Home-Verzeichnis, in das er schreiben kann."
            ),
            "route_unavailable": (
                "{name} wird nicht gestartet: Die Netzwerkroute von palaia ist gerade nicht "
                "nutzbar, und palaia startet es nicht stattdessen über die eigene Verbindung "
                "des Servers. Warum, steht unter Einstellungen › Netzwerkroute."
            ),
            "no_secret_store": (
                "{name} braucht das gespeicherte Geheimnis {secret!r}, aber dieser Hub hat "
                "keinen Geheimnisspeicher. Starte den Hub mit einem Home-Verzeichnis, in das "
                "er schreiben kann."
            ),
            "secret_unusable": (
                "Der Zugangsschlüssel von {name} (Geheimnis {secret!r}) enthält Zeichen, die "
                "kein Schlüssel hat, etwa einen Zeilenumbruch. Kopiere ihn noch einmal und "
                "gib ihn neu ein."
            ),
            "header_unusable": (
                "Der für {name} eingestellte Header {header} enthält Zeichen, die kein Header "
                "haben kann, etwa einen Zeilenumbruch oder ein Leerzeichen am Ende. Lösung: "
                "korrigiere ihn in palaias config.yaml (headers, oder value_template unter "
                "auth)."
            ),
            "header_name_unusable": (
                "Einer der für {name} eingestellten Header hat einen Namen, den kein Header "
                "haben kann. Lösung: korrigiere ihn in palaias config.yaml (headers, oder "
                "header unter auth)."
            ),
            "secret_missing": (
                "{name} braucht ein Geheimnis namens {secret!r}, das noch nicht gespeichert "
                "ist. Lege es unter Einstellungen an (es wird einmal geschrieben und nie "
                "wieder angezeigt)."
            ),
        },
        "es": {
            "not_configured": "No hay ningún servidor externo configurado bajo {key!r}.",
            "not_checked": "Aún sin comprobar.",
            "held": (
                "Aún sin conectar: palaia lo conecta en cuanto haya comprobado que su "
                "contenedor ejecuta la versión que aprobaste."
            ),
            "switched_off": "Apagado: no hay nada conectado.",
            "sign_in_needed": (
                "Hace falta iniciar sesión: inicia sesión en él en la página Complementos."
            ),
            "no_answer": (
                "No respondió en {seconds} segundos. Comprueba que esté en marcha y se "
                "pueda alcanzar."
            ),
            "connected_one": "Conectado: 1 herramienta ({ms} ms).",
            "connected_many": "Conectado: {count} herramientas ({ms} ms).",
            "no_sign_in_store": (
                "{name} necesita un inicio de sesión, pero este hub no guarda inicios de "
                "sesión. Ejecuta el hub con un directorio de usuario en el que pueda escribir."
            ),
            "route_unavailable": (
                "{name} no se inicia: la ruta de red de palaia no se puede usar ahora, y "
                "palaia no lo inicia en su lugar con la conexión propia del servidor. El "
                "motivo está en Ajustes › Ruta de red."
            ),
            "no_secret_store": (
                "{name} necesita el secreto guardado {secret!r}, pero este hub no tiene "
                "almacén de secretos. Ejecuta el hub con un directorio de usuario en el que "
                "pueda escribir."
            ),
            "secret_unusable": (
                "La clave de acceso de {name} (secreto {secret!r}) contiene caracteres que "
                "ninguna clave tiene, como un salto de línea. Cópiala otra vez y vuelve a "
                "introducirla."
            ),
            "header_unusable": (
                "La cabecera {header} configurada para {name} contiene caracteres que ninguna "
                "cabecera puede llevar, como un salto de línea o un espacio al final. "
                "Solución: corrígela en el config.yaml de palaia (headers, o value_template "
                "en auth)."
            ),
            "header_name_unusable": (
                "Una de las cabeceras configuradas para {name} tiene un nombre que ninguna "
                "cabecera puede tener. Solución: corrígelo en el config.yaml de palaia "
                "(headers, o header en auth)."
            ),
            "secret_missing": (
                "{name} necesita un secreto llamado {secret!r}, que aún no está guardado. "
                "Añádelo en Ajustes (se escribe una vez y no se vuelve a mostrar)."
            ),
        },
        "fr": {
            "not_configured": "Aucun serveur externe n'est configuré sous {key!r}.",
            "not_checked": "Pas encore vérifié.",
            "held": (
                "Pas encore connecté : palaia le connecte dès qu'il a vérifié que son "
                "conteneur exécute la version que tu as approuvée."
            ),
            "switched_off": "Désactivé : rien n'est connecté.",
            "sign_in_needed": ("Connexion nécessaire : connecte-toi-y sur la page Modules."),
            "no_answer": (
                "Pas de réponse en {seconds} secondes. Vérifie qu'il tourne et qu'il est joignable."
            ),
            "connected_one": "Connecté : 1 outil ({ms} ms).",
            "connected_many": "Connecté : {count} outils ({ms} ms).",
            "no_sign_in_store": (
                "{name} nécessite une connexion, mais ce hub ne conserve aucune connexion. "
                "Lance le hub avec un répertoire personnel où il peut écrire."
            ),
            "route_unavailable": (
                "{name} n'est pas lancé : la route réseau de palaia est inutilisable pour "
                "l'instant, et palaia ne le lance pas à la place sur la connexion propre du "
                "serveur. La raison est dans Réglages › Route réseau."
            ),
            "no_secret_store": (
                "{name} nécessite le secret enregistré {secret!r}, mais ce hub n'a pas de "
                "stockage de secrets. Lance le hub avec un répertoire personnel où il peut "
                "écrire."
            ),
            "secret_unusable": (
                "La clé d'accès de {name} (secret {secret!r}) contient des caractères "
                "qu'aucune clé n'a, comme un saut de ligne. Copie-la à nouveau et "
                "ressaisis-la."
            ),
            "header_unusable": (
                "L'en-tête {header} défini pour {name} contient des caractères qu'aucun "
                "en-tête ne peut porter, comme un saut de ligne ou une espace à la fin. "
                "Solution : corrige-le dans le config.yaml de palaia (headers, ou "
                "value_template sous auth)."
            ),
            "header_name_unusable": (
                "L'un des en-têtes définis pour {name} a un nom qu'aucun en-tête ne peut "
                "avoir. Solution : corrige-le dans le config.yaml de palaia (headers, ou "
                "header sous auth)."
            ),
            "secret_missing": (
                "{name} nécessite un secret nommé {secret!r}, qui n'est pas encore "
                "enregistré. Ajoute-le dans Réglages (il est écrit une fois et jamais "
                "réaffiché)."
            ),
        },
        "it": {
            "not_configured": "Nessun server esterno configurato con {key!r}.",
            "not_checked": "Non ancora controllato.",
            "held": (
                "Non ancora collegato: palaia lo collega appena ha verificato che il suo "
                "container esegue la versione che hai approvato."
            ),
            "switched_off": "Spento: nulla è collegato.",
            "sign_in_needed": ("Serve l'accesso: accedi sulla pagina Componenti aggiuntivi."),
            "no_answer": (
                "Nessuna risposta entro {seconds} secondi. Controlla che sia in esecuzione e "
                "raggiungibile."
            ),
            "connected_one": "Connesso: 1 strumento ({ms} ms).",
            "connected_many": "Connesso: {count} strumenti ({ms} ms).",
            "no_sign_in_store": (
                "{name} richiede un accesso, ma questo hub non conserva accessi. Avvia l'hub "
                "con una home directory in cui può scrivere."
            ),
            "route_unavailable": (
                "{name} non viene avviato: il percorso di rete di palaia ora non è "
                "utilizzabile, e palaia non lo avvia al suo posto con la connessione del "
                "server. Il motivo è in Impostazioni › Percorso di rete."
            ),
            "no_secret_store": (
                "{name} richiede il segreto salvato {secret!r}, ma questo hub non ha un "
                "archivio dei segreti. Avvia l'hub con una home directory in cui può "
                "scrivere."
            ),
            "secret_unusable": (
                "La chiave di accesso di {name} (segreto {secret!r}) contiene caratteri che "
                "nessuna chiave ha, come un'interruzione di riga. Copiala di nuovo e "
                "inseriscila un'altra volta."
            ),
            "header_unusable": (
                "L'intestazione {header} impostata per {name} contiene caratteri che nessuna "
                "intestazione può avere, come un'interruzione di riga o uno spazio alla fine. "
                "Soluzione: correggila nel config.yaml di palaia (headers, o value_template "
                "sotto auth)."
            ),
            "header_name_unusable": (
                "Una delle intestazioni impostate per {name} ha un nome che nessuna "
                "intestazione può avere. Soluzione: correggilo nel config.yaml di palaia "
                "(headers, o header sotto auth)."
            ),
            "secret_missing": (
                "{name} richiede un segreto chiamato {secret!r}, che non è ancora salvato. "
                "Aggiungilo in Impostazioni (viene scritto una volta e non viene più "
                "mostrato)."
            ),
        },
    },
)

_NOT_CHECKED = _T.later("not_checked")
_SWITCHED_OFF = _T.later("switched_off")
_SIGN_IN_NEEDED = _T.later("sign_in_needed")
_HELD = _T.later("held")

#: What a status looks like before the first probe has run (English; the
#: status itself also keeps a :class:`~palaia_hub.i18n.Text` for the dashboard).
UNKNOWN_DETAIL = _NOT_CHECKED.render("en")

#: The status of a server that wants a sign-in palaia does not have (SPEC-706).
SIGN_IN_NEEDED_DETAIL = _SIGN_IN_NEEDED.render("en")


class UpstreamNotConfiguredError(KeyError):
    """No upstream is registered under that key."""


class UpstreamCredentialError(RuntimeError):
    """An upstream references a secret that is missing or unreadable.

    Its message names the *secret's name* and what to do about it — never
    the value. ``text`` says the same in the language the dashboard asks for.
    """

    def __init__(self, text: Text) -> None:
        super().__init__(text.render("en"))
        self.text = text


@dataclass(frozen=True, slots=True)
class UpstreamStatus:
    """One upstream's last known reachability — the shape REST returns.

    ``detail`` is the "clear one-line status" the SPEC asks for: plain
    language, no stack trace, and never a credential (the probe's own
    exception text is normalized by :func:`one_line` before it lands here).
    """

    key: str
    display_name: str
    namespace: str
    kind: str
    enabled: bool
    target: str
    up: bool
    detail: str
    checked_at: float | None = None
    tools: tuple[str, ...] = ()
    #: ``detail`` for a person reading the dashboard, in their language, where
    #: palaia wrote it (a probe's own error words are not translated).
    detail_text: Text | None = None
    #: The server answered, and refused the credentials it was sent (HTTP
    #: 401 or 403): a wrong key, not an outage (#1092).
    sign_in_refused: bool = False

    @property
    def localized_detail(self) -> str:
        """``detail`` in the language of the request being served."""
        return str(self.detail_text) if self.detail_text is not None else self.detail

    @property
    def tool_count(self) -> int:
        return len(self.tools)


def _session_lost(exc: McpError) -> bool:
    """The server no longer knows the session (it restarted): the MCP client
    turns its 404 into this error, and the server never ran the request."""
    return exc.error.code == 32600 and exc.error.message == "Session terminated"


class _StatefulUpstreamClient(StatefulProxyClient[ClientTransport]):
    """One session per client session with palaia, renewed when it is lost.

    A container add-on that restarted (an update, a crash, the supervisor
    starting it again) has forgotten every session. The request that finds
    out never ran there, so it is sent once more on a new session, and that
    session is kept for the client's next calls (#493).
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._renewing = asyncio.Lock()

    async def _again_if_lost(self, call: Callable[[], Awaitable[Any]]) -> Any:
        lost = self._session_state.session_task
        try:
            return await call()
        except McpError as exc:
            if not _session_lost(exc):
                raise
        # Concurrent calls of one client may all find the session lost; only
        # the first renews it, the others use the session it opened.
        async with self._renewing:
            if self._session_state.session_task is lost:
                await self._disconnect(force=True)
                # fastmcp 3.4.11 leaves `_connect` unannotated; it is what
                # `async with` runs.
                await self._connect()  # type: ignore[no-untyped-call]
        return await call()

    def new(self) -> _StatefulUpstreamClient:
        client = super().new()
        assert isinstance(client, _StatefulUpstreamClient)
        # Each client session's copy renews its own session.
        client._renewing = asyncio.Lock()
        return client

    async def call_tool_mcp(self, *args: Any, **kwargs: Any) -> Any:
        parent = super().call_tool_mcp
        return await self._again_if_lost(lambda: parent(*args, **kwargs))

    async def list_tools(self, *args: Any, **kwargs: Any) -> Any:
        parent = super().list_tools
        return await self._again_if_lost(lambda: parent(*args, **kwargs))

    async def list_resources(self, *args: Any, **kwargs: Any) -> Any:
        parent = super().list_resources
        return await self._again_if_lost(lambda: parent(*args, **kwargs))

    async def list_resource_templates(self, *args: Any, **kwargs: Any) -> Any:
        parent = super().list_resource_templates
        return await self._again_if_lost(lambda: parent(*args, **kwargs))

    async def read_resource(self, *args: Any, **kwargs: Any) -> Any:
        parent = super().read_resource
        return await self._again_if_lost(lambda: parent(*args, **kwargs))

    async def list_prompts(self, *args: Any, **kwargs: Any) -> Any:
        parent = super().list_prompts
        return await self._again_if_lost(lambda: parent(*args, **kwargs))

    async def get_prompt(self, *args: Any, **kwargs: Any) -> Any:
        parent = super().get_prompt
        return await self._again_if_lost(lambda: parent(*args, **kwargs))


@dataclass
class _Connection:
    """Cached per-upstream transport + client, so one child process serves
    every call to a ``stdio`` upstream."""

    transport: ClientTransport
    client: Client[ClientTransport]
    proxy: FastMCPProxy | None = None
    #: For a ``stateful`` upstream: hands each client session with palaia
    #: its own session to the server, kept until that client session ends.
    stateful: _StatefulUpstreamClient | None = None


def _disable_inbound_header_forwarding(transport: ClientTransport) -> None:
    """Keep the connecting client's own headers off the upstream's wire.

    ``create_proxy`` flips ``forward_incoming_headers`` on for every HTTP/SSE
    transport it is handed (fastmcp 3.4.11, ``server/providers/proxy.py``),
    and the transport then sends the *inbound* request's ``Authorization``
    header — the client's palaia ``plt_`` token or OAuth JWT — plus every
    other non-hop-by-hop inbound header to the upstream, unless a configured
    header of the same name overrides it. palaia's credentials for an
    upstream are exactly the ones its ``auth:`` names, and nothing else
    (issue #314): a third-party server never gets to see what a client used
    to authenticate to *this* hub.

    Called after ``create_proxy`` on purpose: that is where the flag is
    switched on, and the proxy's per-request ``client.new()`` is a shallow
    copy sharing this very transport object, so the value set here is the
    one every forwarded call reads. A ``stdio`` transport has no such flag
    and is left alone.
    """
    if isinstance(transport, StreamableHttpTransport | SSETransport):
        transport.forward_incoming_headers = False


#: The answers of a server that refuses the credentials it was sent.
_REFUSED_SIGN_IN = frozenset({401, 403})


def refuses_sign_in(exc: BaseException) -> bool:
    """Whether ``exc`` is, or was caused by, a 401 or 403 answer (#1092).

    The MCP client raises the transport's :class:`httpx.HTTPStatusError`,
    possibly inside an exception group or as the cause of another error.
    """
    seen: set[int] = set()
    pending: list[BaseException] = [exc]
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, httpx.HTTPStatusError):
            if current.response.status_code in _REFUSED_SIGN_IN:
                return True
        if isinstance(current, BaseExceptionGroup):
            pending.extend(current.exceptions)
        for linked in (current.__cause__, current.__context__):
            if linked is not None:
                pending.append(linked)
    return False


#: What a header may be named (RFC 9110 section 5.1: a token).
_HEADER_NAME_RE = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")


def is_header_text(value: str) -> bool:
    """Whether ``value`` can be sent as a header, as an access key is:
    printable ASCII without space around it."""
    return bool(value) and value.isascii() and value.isprintable() and value == value.strip()


def one_line(exc: BaseException) -> str:
    """Collapse an exception into one plain-language line, credential-free.

    Only the exception *type* and its own message are used — never a repr of
    the client, transport or headers, any of which could carry a token.
    """
    if "Illegal header value" in str(exc):  # it goes on to quote the header
        return "a request header holds characters it must not"
    message = str(exc).strip().splitlines()
    text = message[0] if message else exc.__class__.__name__
    if len(text) > 200:
        text = text[:197] + "..."
    return text or exc.__class__.__name__


class UpstreamService:
    """The upstream registry: configs, credentials, proxies and health.

    Args:
        upstreams: every configured upstream (see
            :func:`palaia_hub.upstream.models.check_namespace_conflicts` —
            the caller validates the set before handing it over).
        secret_store: where an ``http`` upstream's bearer token and a
            ``stdio`` upstream's injected environment come from. ``None``
            means no upstream may reference a secret; one that does is
            reported down with a plain-language reason rather than
            crashing the hub.
        publish: optional ``(event name, data)`` sink for
            ``gateway.upstream.up``/``down`` — called only on a *change*
            of state, so a healthy upstream does not emit an event per
            probe.
        oauth: the sign-ins of ``oauth`` upstreams (SPEC-706). ``None``
            reports every such upstream down with a plain reason.
    """

    def __init__(
        self,
        upstreams: Iterable[UpstreamConfig] = (),
        *,
        secret_store: SecretStore | None = None,
        publish: Callable[[str, dict[str, object]], None] | None = None,
        oauth: UpstreamOAuth | None = None,
    ) -> None:
        self._configs: dict[str, UpstreamConfig] = {u.key: u for u in upstreams}
        self._secret_store = secret_store
        self._publish = publish
        self._oauth = oauth
        self._status: dict[str, UpstreamStatus] = {
            key: self._unknown_status(cfg) for key, cfg in self._configs.items()
        }
        self._connections: dict[str, _Connection] = {}
        self._lock = asyncio.Lock()
        #: Keys kept disconnected until their owner releases them: a
        #: container add-on palaia has not checked yet (#1091).
        self._held: set[str] = set()

    # ------------------------------------------------------------- registry

    @property
    def oauth(self) -> UpstreamOAuth | None:
        """The sign-ins of ``oauth`` upstreams, if this hub keeps any."""
        return self._oauth

    @property
    def configs(self) -> Mapping[str, UpstreamConfig]:
        """Snapshot of every configured upstream, keyed by ``key``."""
        return dict(self._configs)

    def config(self, key: str) -> UpstreamConfig:
        try:
            return self._configs[key]
        except KeyError as exc:
            raise UpstreamNotConfiguredError(_T("not_configured", key=key)) from exc

    def statuses(self) -> list[UpstreamStatus]:
        """Every upstream's last known status, ordered by key."""
        return [self._status[key] for key in sorted(self._status)]

    def status(self, key: str) -> UpstreamStatus:
        self.config(key)  # raises UpstreamNotConfiguredError for an unknown key
        return self._status[key]

    def is_up(self, key: str) -> bool:
        """Whether ``key`` was reachable at its last probe."""
        status = self._status.get(key)
        return status is not None and status.up

    def hold(self, key: str) -> None:
        """Keep ``key`` disconnected until :meth:`release`: no probe connects
        to it, so no profile mounts it (#1091).

        A container add-on is held from the start until palaia has checked
        that its container runs the approved version; until then whatever
        answers at its address is not asked for tools. A hold outlives a
        re-registration and goes with :meth:`unregister`.
        """
        self._held.add(key)
        if key in self._configs:
            self._replace_status(key, up=False, detail=_HELD, tools=())

    def release(self, key: str) -> None:
        """End a :meth:`hold`; the next probe connects again."""
        self._held.discard(key)

    def is_held(self, key: str) -> bool:
        return key in self._held

    async def register(self, upstream: UpstreamConfig) -> UpstreamStatus:
        """Add or replace an upstream, dropping any cached connection to it."""
        async with self._lock:
            await self._drop_connection(upstream.key)
            self._configs[upstream.key] = upstream
            self._status[upstream.key] = self._unknown_status(upstream)
        return await self.probe(upstream.key)

    async def unregister(self, key: str) -> None:
        """Remove an upstream and reap its connection (if any)."""
        async with self._lock:
            self._configs.pop(key, None)
            self._status.pop(key, None)
            self._held.discard(key)
            await self._drop_connection(key)
            if self._oauth is not None:
                self._oauth.forget(key)

    # ---------------------------------------------------------------- health

    async def probe(self, key: str) -> UpstreamStatus:
        """Reachability probe: connect, initialize, ``tools/list``.

        Never raises for an unreachable upstream — the failure becomes the
        returned status's ``detail``. Publishes
        ``gateway.upstream.up``/``down`` when the state changed.
        """
        config = self.config(key)
        if not config.enabled:
            status = self._replace_status(key, up=False, detail=_SWITCHED_OFF, tools=())
            return status
        if key in self._held:
            return self._replace_status(key, up=False, detail=_HELD, tools=())
        if config.oauth is not None and (
            self._oauth is None or not self._oauth.is_signed_in(config.key)
        ):
            # SPEC-706: nothing to send without a sign-in, so nothing is sent.
            return self._replace_status(key, up=False, detail=_SIGN_IN_NEEDED, tools=())
        started = time.time()
        try:
            client = await self._client_for(config)
        except SecretStoreError as exc:
            return self._replace_status(key, up=False, detail=exc.message, tools=())
        except UpstreamCredentialError as exc:
            return self._replace_status(key, up=False, detail=exc.text, tools=())
        try:
            async with asyncio.timeout(config.connect_timeout + 2):
                async with client:
                    tools = await client.list_tools()
        except TimeoutError:
            return self._replace_status(
                key,
                up=False,
                detail=_T.later("no_answer", seconds=f"{config.connect_timeout:g}"),
                tools=(),
            )
        except Exception as exc:  # noqa: BLE001 — every failure is "down", with a reason
            if config.oauth is not None and (
                self._oauth is None or not self._oauth.is_signed_in(config.key)
            ):
                return self._replace_status(key, up=False, detail=_SIGN_IN_NEEDED, tools=())
            return self._replace_status(
                key,
                up=False,
                detail=one_line(exc),
                tools=(),
                sign_in_refused=refuses_sign_in(exc),
            )
        if key in self._held:
            # Held while this probe was out: what answered is not connected.
            return self._replace_status(key, up=False, detail=_HELD, tools=())
        names = tuple(sorted(tool.name for tool in tools))
        elapsed = time.time() - started
        ms = f"{elapsed * 1000:.0f}"
        detail = (
            _T.later("connected_one", ms=ms)
            if len(names) == 1
            else _T.later("connected_many", count=len(names), ms=ms)
        )
        return self._replace_status(key, up=True, detail=detail, tools=names)

    async def probe_all(self) -> list[UpstreamStatus]:
        """Probe every configured upstream concurrently. One removed while
        its probe was out has no status any more and is left out."""

        async def probe(key: str) -> None:
            with contextlib.suppress(UpstreamNotConfiguredError):
                await self.probe(key)

        await asyncio.gather(*(probe(key) for key in sorted(self._configs)))
        return self.statuses()

    # ---------------------------------------------------------------- mounts

    async def proxy_for(self, key: str) -> FastMCPProxy:
        """The client-backed proxy server for ``key``, built once and cached.

        Plain object construction — no network round-trip, so a caller may
        mount this into a profile without risking a blocked startup even
        when the upstream is down (see the module docstring).
        """
        config = self.config(key)
        async with self._lock:
            connection = self._connections.get(key)
            if connection is None:
                connection = await self._build_connection(config)
                self._connections[key] = connection
            if connection.proxy is None:
                if connection.stateful is not None:
                    connection.proxy = FastMCPProxy(
                        client_factory=connection.stateful.new_stateful,
                        name=f"palaia-upstream-{config.key}",
                    )
                else:
                    connection.proxy = create_proxy(
                        connection.client, name=f"palaia-upstream-{config.key}"
                    )
                _disable_inbound_header_forwarding(connection.transport)
                if config.untrusted_content:
                    connection.proxy.add_middleware(UntrustedContentMiddleware(config.display_name))
            return connection.proxy

    async def open_client(self, key: str, *, timeout: float) -> Client[ClientTransport]:
        """A connected client of its own for ``key``, for the caller to close.

        For long work (a live import, issue #1301) that must neither wait
        for nor hold up the tools mounted from the same server. The
        configured credential or sign-in is used as for every other call.
        """
        config = self.config(key)
        connection = await self._build_connection(
            config.model_copy(
                update={"connect_timeout": max(config.connect_timeout, timeout), "stateful": False}
            )
        )
        _disable_inbound_header_forwarding(connection.transport)
        await connection.client.__aenter__()  # type: ignore[no-untyped-call]
        return connection.client

    def needs_sign_in(self, key: str) -> bool:
        """Whether ``key`` uses a sign-in its owner has not made (or it ended)."""
        return self.config(key).oauth is not None and (
            self._oauth is None or not self._oauth.is_signed_in(key)
        )

    # ------------------------------------------------------------- teardown

    async def aclose(self) -> None:
        """Close every cached transport — this is what reaps ``stdio`` children."""
        async with self._lock:
            for key in list(self._connections):
                await self._drop_connection(key)

    # ------------------------------------------------------------- internals

    def _unknown_status(self, config: UpstreamConfig) -> UpstreamStatus:
        return UpstreamStatus(
            key=config.key,
            display_name=config.display_name,
            namespace=config.mount_namespace,
            kind=config.kind,
            enabled=config.enabled,
            target=config.target,
            up=False,
            detail=_NOT_CHECKED.render("en") if config.enabled else _SWITCHED_OFF.render("en"),
            detail_text=_NOT_CHECKED if config.enabled else _SWITCHED_OFF,
        )

    def _replace_status(
        self,
        key: str,
        *,
        up: bool,
        detail: str | Text,
        tools: tuple[str, ...],
        sign_in_refused: bool = False,
    ) -> UpstreamStatus:
        config = self.config(key)  # raises when it was removed meanwhile
        detail_text = detail if isinstance(detail, Text) else None
        detail = detail.render("en") if isinstance(detail, Text) else detail
        previous = self._status.get(key)
        status = UpstreamStatus(
            key=config.key,
            display_name=config.display_name,
            namespace=config.mount_namespace,
            kind=config.kind,
            enabled=config.enabled,
            target=config.target,
            up=up,
            detail=detail,
            checked_at=time.time(),
            tools=tools,
            detail_text=detail_text,
            sign_in_refused=sign_in_refused,
        )
        self._status[key] = status
        changed = previous is None or previous.up != up or previous.checked_at is None
        if changed and self._publish is not None:
            self._publish(
                EVENT_UP if up else EVENT_DOWN,
                {
                    "upstream": config.key,
                    "display_name": config.display_name,
                    "namespace": config.mount_namespace,
                    "kind": config.kind,
                    "detail": detail,
                    "tool_count": len(tools),
                },
            )
        if not up:
            logger.warning(
                "external server %r (%s) is unavailable: %s",
                config.key,
                config.display_name,
                detail,
            )
        else:
            logger.info(
                "external server %r (%s) is available: %s",
                config.key,
                config.display_name,
                detail,
            )
        return status

    async def _client_for(self, config: UpstreamConfig) -> Client[ClientTransport]:
        """The cached client for ``config``, built on first use.

        Deliberately *not* rebuilt per call, even though a ``stdio`` child's
        environment and an HTTP transport's headers are fixed at construction
        time and would therefore keep serving a rotated secret: rebuilding
        here would respawn the child process on every health probe, and the
        proxy already mounted into a profile would still be holding the old
        client anyway. Invalidation is an explicit event instead —
        :meth:`register` (a server edited through REST) and
        :func:`palaia_hub.upstream.api.build_secret_change_hook` (a secret's
        value replaced) both drop the connection and let the profile be
        rebuilt around a fresh one.
        """
        async with self._lock:
            connection = self._connections.get(config.key)
            if connection is not None:
                return connection.client
            connection = await self._build_connection(config)
            self._connections[config.key] = connection
            return connection.client

    async def _build_connection(self, config: UpstreamConfig) -> _Connection:
        if config.kind == "http":
            headers = self._headers(config)
            assert config.url is not None  # guaranteed by UpstreamConfig's validator
            auth = None
            if config.oauth is not None:
                if self._oauth is None:
                    raise UpstreamCredentialError(
                        _T.later("no_sign_in_store", name=config.display_name)
                    )
                # SPEC-706: the token is looked up (and renewed) per request,
                # so a sign-in or renewal needs no new connection.
                auth = self._oauth.auth(config.key)
            transport: ClientTransport = StreamableHttpTransport(
                config.url,
                headers=headers or None,
                auth=auth,
                httpx_client_factory=mcp_client_factory,
            )
        else:
            env = dict(config.env)
            for env_var, secret_name in sorted(config.env_secrets.items()):
                env[env_var] = self._require_secret(config, secret_name)
            # SPEC-709: a program started here follows the hub's network
            # route through the proxy variables. A route that cannot be used
            # starts nothing, never a program on the server's own connection.
            try:
                env.update(process_route_env())
            except RouteUnavailable as exc:
                raise UpstreamCredentialError(
                    _T.later("route_unavailable", name=config.display_name)
                ) from exc
            assert config.command is not None  # guaranteed by UpstreamConfig's validator
            transport = StdioTransport(
                command=config.command,
                args=list(config.args),
                env=env or None,
                cwd=config.cwd,
            )
        client: Client[ClientTransport] = Client(
            transport,
            timeout=config.connect_timeout,
            init_timeout=config.connect_timeout,
        )
        stateful = None
        if config.stateful:
            # No handler is forwarded to the connecting client, the same as
            # the stateless path's plain Client: an upstream never gets to
            # ask a client's model for text (sampling), ask its person
            # something (elicitation) or read its roots through palaia.
            stateful = _StatefulUpstreamClient(
                transport,
                timeout=config.connect_timeout,
                init_timeout=config.connect_timeout,
                roots=None,
                sampling_handler=None,
                elicitation_handler=None,
                log_handler=None,
                progress_handler=None,
            )
        return _Connection(transport=transport, client=client, stateful=stateful)

    def _require_secret(self, config: UpstreamConfig, name: str) -> str:
        if self._secret_store is None:
            raise UpstreamCredentialError(
                _T.later("no_secret_store", name=config.display_name, secret=name)
            )
        value = self._secret_store.get(name)
        if value is None:
            raise UpstreamCredentialError(
                _T.later("secret_missing", name=config.display_name, secret=name)
            )
        return value

    def _headers(self, config: UpstreamConfig) -> dict[str, str]:
        """The headers every request to ``config`` carries, complete.

        One that cannot be sent is refused here, without its value: the HTTP
        client would refuse it with an error that quotes the header, key
        included, and that error ends up in the log (issue #1310)."""

        def unusable(header: str) -> UpstreamCredentialError:
            return UpstreamCredentialError(
                _T.later("header_unusable", name=config.display_name, header=header)
            )

        headers = dict(config.headers)
        if config.auth is not None:
            secret = self._header_secret(config, config.auth.secret_name)
            try:
                value = config.auth.value_template.format(secret=secret)
            except (LookupError, ValueError, AttributeError) as exc:
                raise unusable(config.auth.header) from exc  # another field in the template
            headers[config.auth.header] = value
        for name, value in headers.items():
            if not _HEADER_NAME_RE.fullmatch(name):
                # Not named: a whole "Name: value" may stand there.
                raise UpstreamCredentialError(
                    _T.later("header_name_unusable", name=config.display_name)
                )
            if value and not is_header_text(value.replace("\t", " ")):
                raise unusable(name)
        return headers

    def _header_secret(self, config: UpstreamConfig, name: str) -> str:
        """The secret as it goes into a request header. One that cannot is
        named here, before the header around it is looked at."""
        value = self._require_secret(config, name).strip()
        if not is_header_text(value):
            raise UpstreamCredentialError(
                _T.later("secret_unusable", name=config.display_name, secret=name)
            )
        return value

    async def _drop_connection(self, key: str) -> None:
        """Close and forget ``key``'s cached transport. Caller holds the lock."""
        connection = self._connections.pop(key, None)
        if connection is None:
            return
        if connection.stateful is not None:
            try:
                await connection.stateful.clear()  # type: ignore[no-untyped-call]
            except Exception as exc:  # noqa: BLE001 — shutdown must not raise
                logger.warning("closing the sessions to %r did not finish cleanly: %s", key, exc)
        try:
            # `ClientTransport.close()` carries no annotations in fastmcp
            # 3.4.11 (it is `async def close(self):`), so mypy's strict mode
            # calls this an untyped call. It is the documented teardown —
            # for a StdioTransport it is what terminates the child process.
            await connection.transport.close()  # type: ignore[no-untyped-call]
        except Exception as exc:  # noqa: BLE001 — shutdown must not raise
            logger.warning("closing the connection to %r did not finish cleanly: %s", key, exc)


__all__ = [
    "EVENT_DOWN",
    "EVENT_UP",
    "SIGN_IN_NEEDED_DETAIL",
    "UNKNOWN_DETAIL",
    "UpstreamCredentialError",
    "UpstreamNotConfiguredError",
    "UpstreamService",
    "UpstreamStatus",
]
