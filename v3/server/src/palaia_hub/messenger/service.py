"""Async facade over :class:`MessengerStore`: authorization, addressing,
ref validation, ``message.*`` events (SPEC-403 deliverables #3–#5).

Same shape as :class:`palaia_hub.directory.service.DirectoryService` — the
gateway tool family and the REST mirror both call this, never the store, so
there is exactly one place that turns a lock-guarded SQLite call into an
``asyncio.to_thread`` call and publishes the resulting event.

**Where authorization lives.** Two different questions, answered in two
different places, deliberately:

* *May this client use the messenger at all?* — a token scope
  (``messenger:send`` / ``messenger:read``), checked in the tool wrapper
  (:mod:`palaia_hub.gateway.messenger_tools`) before any call reaches here.
* *Is this caller who they say they are?* — the **SPEC-402 session
  secret**, checked here, on every single call. No second credential is
  minted: the directory already issues exactly one secret per session, and
  the messenger reuses it. This is the SPEC's deliverable #4 in one
  sentence: *a scope alone must not read another session's inbox*, because
  a scope says what a client may do and only the secret says which session
  it is.

Both sides of every call are fenced by that secret:

* ``send`` proves the ``from`` handle. Without this the sender field would
  be pure self-assertion and any client with the scope could write mail
  signed by somebody else. (The SPEC names the scope as the requirement for
  sending; proving the sender handle is an *addition* on top of it, not a
  replacement — see the PR notes.)
* ``check``/``ack``/``thread`` prove the reader, and every one of them is
  additionally narrowed to rows where the caller is the recipient (``ack``)
  or a participant (``thread``). An id from somebody else's inbox is
  refused with :class:`~palaia_hub.messenger.models.NotYourEnvelopeError`,
  not answered.

**Events never carry a body.** All three (`message.sent`,
`message.received`, `message.expired`) are published from
:meth:`~palaia_hub.messenger.models.EnvelopeMetadata.of`, the one shape
that has no body field at all — so the SPEC's contract ("carrying envelope
metadata, never the body") is a property of a class rather than a rule
every call site has to remember.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Collection
from typing import Any, Protocol

from ..directory.models import (
    DirectoryError,
    QueryResult,
    SessionRecord,
)
from ..i18n import define_messages
from ..notifications.store import NotificationStore
from .models import (
    APP_PREFIX,
    MAX_BROADCAST_RECIPIENTS,
    OWNER_HANDLE,
    AckResult,
    BroadcastError,
    CheckResult,
    DeliveryState,
    EndConversationResult,
    Envelope,
    EnvelopeDetailResult,
    EnvelopeMetadata,
    EnvelopeNotFoundError,
    FlowsResult,
    InboxItem,
    InvalidEnvelopeError,
    MessageType,
    NotYourEnvelopeError,
    RefValidator,
    SendResult,
    SessionAuthError,
    StaleRecipientError,
    ThreadMetadataResult,
    ThreadResult,
    UnknownRecipientError,
    UnresolvableRefError,
    Urgency,
    broadcast_query,
    check_refs,
    session_choice,
)
from .store import DEFAULT_FLOW_LIMIT, MessengerStore

logger = logging.getLogger("palaia_hub.messenger.service")

Publisher = Callable[[str, dict[str, Any]], None]

#: Told the recipient handle of every envelope as it lands in an inbox
#: (issue #1084): how a Claude Code channel session waiting on the hub
#: learns that it has mail without polling. A handle only — never the body.
ArrivalWatcher = Callable[[str], None]


# What the owner reads when the dashboard's compose form is refused. Texts that
# only an agent's own session meets (its session secret, another session's
# envelopes) stay English.
_T = define_messages(
    "messenger_service",
    {
        "en": {
            "broadcast_not_reply": (
                "a broadcast cannot be a reply. Fix: reply to the one envelope you "
                "are answering (its type may be anything else), or send a fresh "
                "broadcast with reply_to unset."
            ),
            "owner_to_owner": (
                "the owner cannot send to 'owner'. Fix: address a session handle from "
                "the directory, or broadcast to a scope."
            ),
            "refs_not_checkable": (
                "this hub cannot validate memory:// references (no vault index is "
                "wired into the messenger), so it refuses to carry {refs}. Fix: "
                "send the message without refs, or ask the operator to run the hub "
                "with its vaults open."
            ),
            "refs_unresolvable": (
                "these refs resolve to nothing you can read: {missing}. Fix: write "
                "the note first (the memory tools' write), then reference its real "
                "permalink — a recipient cannot follow a reference that points "
                "nowhere, which is the whole reason refs exists."
            ),
            "reply_target_missing": (
                "reply_to names no envelope ({reply_to!r}). Fix: reply to an id "
                "messenger_check gave you — an envelope past its expires_at is gone."
            ),
            "to_empty": (
                "to is empty. Fix: address this message to a handle from "
                "directory_list/directory_query, 'owner' for the hub's owner, or set "
                "type='broadcast' and put a directory query in to."
            ),
            "unknown_recipient": (
                "no session is registered at handle {handle!r}, so there is no "
                "inbox to deliver to. Fix: run directory_list or directory_query to "
                "find a live handle ({reason})."
            ),
            "stale_recipient": (
                "session {handle!r} is stale — it has missed its heartbeat, so it "
                "may already be gone and would never read this. Fix: pick a live "
                "session with directory_query, or broadcast to the scope instead of "
                "one handle."
            ),
            "broadcast_query_empty": (
                "a broadcast needs a directory query in to. Fix: '*' for every live "
                "session, 'capability:review' for a capability tag, or any substring "
                "of the scope you mean (e.g. 'billing service')."
            ),
            "broadcast_nobody": (
                "broadcast query {query!r} matched no live session other than your "
                "own. Fix: widen the query (directory_query with the same value "
                "shows you exactly who it would reach), or address one handle "
                "directly."
            ),
            "broadcast_too_many": (
                "broadcast query {query!r} matched {count} live sessions; the "
                "hard cap is {limit}. Nothing was sent — a "
                "broadcast that silently reached half its audience is worse than "
                "none. Fix: narrow the query (a scope substring or "
                "'capability:<tag>'), or write it to memory once and let the others "
                "recall it."
            ),
            "envelope_not_found": "no envelope {envelope_id!r} (never sent, or expired away).",
            "no_open_app": (
                "No session of {name} is open right now, so nothing was sent. Open {name} and "
                "connect it to palaia, then send the message again."
            ),
            "no_open_project": (
                "No AI app is working on “{name}” right now, so nothing was sent. Open one for "
                "this project, then send the message again."
            ),
            "session_over": (
                "The AI app session {handle} is over, so nothing was sent. In a rule, choose the "
                "AI app or the project instead: palaia then finds the open session."
            ),
        },
        "de": {
            "broadcast_not_reply": (
                "Eine Rundmeldung kann keine Antwort sein. Lösung: Antworte auf die eine "
                "Nachricht, die du beantwortest (ihr Typ darf alles andere sein), oder "
                "schick eine neue Rundmeldung ohne reply_to."
            ),
            "owner_to_owner": (
                "Der Inhaber kann nicht an 'owner' senden. Lösung: Adressiere ein "
                "Sitzungs-Handle aus dem Verzeichnis oder sende eine Rundmeldung an einen "
                "Bereich."
            ),
            "refs_not_checkable": (
                "Dieser Hub kann memory://-Verweise nicht prüfen (kein Gedächtnis-Index ist "
                "an den Messenger angeschlossen) und trägt deshalb {refs} nicht mit. "
                "Lösung: Schick die Nachricht ohne refs oder bitte den Betreiber, den Hub "
                "mit geöffneten Gedächtnissen zu starten."
            ),
            "refs_unresolvable": (
                "Diese refs führen zu nichts, was du lesen kannst: {missing}. Lösung: "
                "Schreib zuerst die Notiz (mit dem Schreiben der Gedächtnis-Tools) und "
                "verweise dann auf ihren echten Permalink — ein Empfänger kann einem Verweis "
                "ins Leere nicht folgen, und genau dafür gibt es refs."
            ),
            "reply_target_missing": (
                "reply_to nennt keine Nachricht ({reply_to!r}). Lösung: Antworte auf eine ID, "
                "die dir messenger_check gegeben hat — eine Nachricht nach ihrem expires_at "
                "ist weg."
            ),
            "to_empty": (
                "to ist leer. Lösung: Adressiere die Nachricht an ein Handle aus "
                "directory_list/directory_query, an 'owner' für den Inhaber des Hubs, oder "
                "setze type='broadcast' und gib in to eine Verzeichnis-Abfrage an."
            ),
            "unknown_recipient": (
                "Unter dem Handle {handle!r} ist keine Sitzung registriert, deshalb gibt es "
                "keinen Posteingang zum Zustellen. Lösung: Führ directory_list oder "
                "directory_query aus, um ein aktives Handle zu finden ({reason})."
            ),
            "stale_recipient": (
                "Die Sitzung {handle!r} ist veraltet — sie hat ihren Heartbeat verpasst, ist "
                "vielleicht schon weg und würde das nie lesen. Lösung: Such mit "
                "directory_query eine aktive Sitzung aus oder sende eine Rundmeldung an den "
                "Bereich statt an ein einzelnes Handle."
            ),
            "broadcast_query_empty": (
                "Eine Rundmeldung braucht in to eine Verzeichnis-Abfrage. Lösung: '*' für jede "
                "aktive Sitzung, 'capability:review' für einen Fähigkeits-Tag oder ein "
                "beliebiger Teil des gemeinten Bereichs (z. B. 'billing service')."
            ),
            "broadcast_nobody": (
                "Die Rundmeldungs-Abfrage {query!r} hat keine aktive Sitzung außer deiner eigenen "
                "gefunden. Lösung: Mach die Abfrage weiter (directory_query mit demselben "
                "Wert zeigt dir genau, wen sie erreichen würde) oder adressiere ein Handle "
                "direkt."
            ),
            "broadcast_too_many": (
                "Die Rundmeldungs-Abfrage {query!r} hat {count} aktive Sitzungen gefunden; die "
                "harte Grenze liegt bei {limit}. Es wurde nichts gesendet — eine Rundmeldung, die "
                "stillschweigend nur die Hälfte erreicht, ist schlimmer als keiner. Lösung: "
                "Grenz die Abfrage ein (ein Teil des Bereichs oder 'capability:<tag>') oder "
                "schreib es einmal ins Gedächtnis und lass die anderen es abrufen."
            ),
            "envelope_not_found": (
                "Es gibt keine Nachricht {envelope_id!r} (nie gesendet oder abgelaufen)."
            ),
            "no_open_app": (
                "Gerade ist keine Sitzung von {name} offen, deshalb wurde nichts gesendet. Öffne "
                "{name}, verbinde es mit palaia und sende die Nachricht noch einmal."
            ),
            "no_open_project": (
                "Gerade arbeitet keine KI-App an „{name}“, deshalb wurde nichts gesendet. Öffne "
                "eine für dieses Projekt und sende die Nachricht noch einmal."
            ),
            "session_over": (
                "Die KI-App-Sitzung {handle} ist beendet, deshalb wurde nichts gesendet. Wähl in "
                "einer Regel stattdessen die KI-App oder das Projekt: Dann findet palaia die "
                "offene Sitzung."
            ),
        },
        "es": {
            "broadcast_not_reply": (
                "Una difusión no puede ser una respuesta. Solución: responde al sobre que "
                "estás contestando (su tipo puede ser cualquier otro), o envía una difusión "
                "nueva sin reply_to."
            ),
            "owner_to_owner": (
                "El propietario no puede enviar a 'owner'. Solución: dirígete a un handle de "
                "sesión del directorio, o haz una difusión a un ámbito."
            ),
            "refs_not_checkable": (
                "Este hub no puede validar referencias memory:// (no hay ningún índice de "
                "memorias conectado al mensajero), así que se niega a llevar {refs}. "
                "Solución: envía el mensaje sin refs, o pide al operador que ejecute el hub "
                "con sus memorias abiertas."
            ),
            "refs_unresolvable": (
                "Estas refs no llevan a nada que puedas leer: {missing}. Solución: escribe "
                "primero la nota (con la escritura de las herramientas de memoria) y luego "
                "haz referencia a su permalink real; un destinatario no puede seguir una "
                "referencia que no apunta a nada, que es justo para lo que existe refs."
            ),
            "reply_target_missing": (
                "reply_to no nombra ningún sobre ({reply_to!r}). Solución: responde a un id "
                "que te dio messenger_check; un sobre pasado su expires_at ya no existe."
            ),
            "to_empty": (
                "to está vacío. Solución: dirige este mensaje a un handle de "
                "directory_list/directory_query, a 'owner' para el propietario del hub, o "
                "pon type='broadcast' e indica una consulta de directorio en to."
            ),
            "unknown_recipient": (
                "No hay ninguna sesión registrada en el handle {handle!r}, así que no hay "
                "bandeja de entrada a la que entregar. Solución: ejecuta directory_list o "
                "directory_query para encontrar un handle activo ({reason})."
            ),
            "stale_recipient": (
                "La sesión {handle!r} está obsoleta: ha perdido su latido, puede que ya no "
                "exista y nunca leería esto. Solución: elige una sesión activa con "
                "directory_query, o haz una difusión al ámbito en lugar de a un solo handle."
            ),
            "broadcast_query_empty": (
                "Una difusión necesita una consulta de directorio en to. Solución: '*' para "
                "todas las sesiones activas, 'capability:review' para una etiqueta de "
                "capacidad, o cualquier fragmento del ámbito que quieras (p. ej. 'billing "
                "service')."
            ),
            "broadcast_nobody": (
                "La consulta de difusión {query!r} no encontró ninguna sesión activa aparte "
                "de la tuya. Solución: amplía la consulta (directory_query con el mismo valor "
                "te muestra exactamente a quién llegaría) o dirígete a un handle directamente."
            ),
            "broadcast_too_many": (
                "La consulta de difusión {query!r} encontró {count} sesiones activas; el "
                "límite estricto es {limit}. No se envió nada: una difusión que llega "
                "en silencio a la mitad de su audiencia es peor que ninguna. Solución: "
                "acota la consulta (un fragmento de ámbito o 'capability:<tag>'), o "
                "escríbelo una vez en la memoria y deja que los demás lo recuperen."
            ),
            "envelope_not_found": (
                "No hay ningún sobre {envelope_id!r} (nunca enviado, o caducado)."
            ),
            "no_open_app": (
                "Ahora no hay ninguna sesión de {name} abierta, así que no se ha enviado nada. "
                "Abre {name}, conéctalo a palaia y vuelve a enviar el mensaje."
            ),
            "no_open_project": (
                "Ahora ninguna app de IA trabaja en «{name}», así que no se ha enviado nada. "
                "Abre una para este proyecto y vuelve a enviar el mensaje."
            ),
            "session_over": (
                "La sesión {handle} de la app de IA ha terminado, así que no se ha enviado nada. "
                "En una regla, elige mejor la app de IA o el proyecto: así palaia encuentra la "
                "sesión abierta."
            ),
        },
        "fr": {
            "broadcast_not_reply": (
                "Une diffusion ne peut pas être une réponse. Solution : réponds à l'enveloppe "
                "à laquelle tu réponds (son type peut être n'importe quel autre), ou envoie "
                "une nouvelle diffusion sans reply_to."
            ),
            "owner_to_owner": (
                "Le propriétaire ne peut pas écrire à 'owner'. Solution : adresse un handle de "
                "session de l'annuaire, ou fais une diffusion vers un périmètre."
            ),
            "refs_not_checkable": (
                "Ce hub ne peut pas valider les références memory:// (aucun index de "
                "mémoires n'est branché sur la messagerie), il refuse donc de transporter "
                "{refs}. Solution : envoie le message sans refs, ou demande à l'opérateur de "
                "lancer le hub avec ses mémoires ouvertes."
            ),
            "refs_unresolvable": (
                "Ces refs ne mènent à rien que tu puisses lire : {missing}. Solution : écris "
                "d'abord la note (avec l'écriture des outils de mémoire), puis référence son "
                "vrai permalien — un destinataire ne peut pas suivre une référence qui ne "
                "pointe nulle part, ce qui est toute la raison d'être de refs."
            ),
            "reply_target_missing": (
                "reply_to ne désigne aucune enveloppe ({reply_to!r}). Solution : réponds à un "
                "id que messenger_check t'a donné — une enveloppe au-delà de son expires_at "
                "n'existe plus."
            ),
            "to_empty": (
                "to est vide. Solution : adresse ce message à un handle de "
                "directory_list/directory_query, à 'owner' pour le propriétaire du hub, ou "
                "mets type='broadcast' et une requête d'annuaire dans to."
            ),
            "unknown_recipient": (
                "Aucune session n'est enregistrée au handle {handle!r}, il n'y a donc pas de "
                "boîte de réception où livrer. Solution : lance directory_list ou "
                "directory_query pour trouver un handle actif ({reason})."
            ),
            "stale_recipient": (
                "La session {handle!r} est périmée — elle a manqué son battement de cœur, elle "
                "n'existe peut-être plus et ne lirait jamais ceci. Solution : choisis une "
                "session active avec directory_query, ou fais une diffusion vers le périmètre "
                "au lieu d'un seul handle."
            ),
            "broadcast_query_empty": (
                "Une diffusion a besoin d'une requête d'annuaire dans to. Solution : '*' pour "
                "toutes les sessions actives, 'capability:review' pour une étiquette de "
                "capacité, ou un fragment du périmètre voulu (p. ex. 'billing service')."
            ),
            "broadcast_nobody": (
                "La requête de diffusion {query!r} n'a trouvé aucune session active autre que "
                "la tienne. Solution : élargis la requête (directory_query avec la même valeur "
                "te montre exactement qui elle atteindrait), ou adresse directement un handle."
            ),
            "broadcast_too_many": (
                "La requête de diffusion {query!r} a trouvé {count} sessions actives ; la "
                "limite stricte est de {limit}. Rien n'a été envoyé — une diffusion qui "
                "n'atteint en silence que la moitié de son public est pire qu'aucune. "
                "Solution : restreins la requête (un fragment de périmètre ou "
                "'capability:<tag>'), ou écris-le une fois dans la mémoire et laisse les "
                "autres le rappeler."
            ),
            "envelope_not_found": (
                "Aucune enveloppe {envelope_id!r} (jamais envoyée, ou expirée)."
            ),
            "no_open_app": (
                "Aucune session de {name} n'est ouverte en ce moment, rien n'a donc été envoyé. "
                "Ouvre {name}, connecte-le à palaia, puis renvoie le message."
            ),
            "no_open_project": (
                "Aucune app d'IA ne travaille sur « {name} » en ce moment, rien n'a donc été "
                "envoyé. Ouvres-en une pour ce projet, puis renvoie le message."
            ),
            "session_over": (
                "La session {handle} de l'app d'IA est terminée, rien n'a donc été envoyé. Dans "
                "une règle, choisis plutôt l'app d'IA ou le projet : palaia trouve alors la "
                "session ouverte."
            ),
        },
        "it": {
            "broadcast_not_reply": (
                "Un annuncio a tutti non può essere una risposta. Soluzione: rispondi alla busta a "
                "cui stai rispondendo (il suo tipo può essere qualsiasi altro), oppure invia "
                "un nuovo annuncio a tutti senza reply_to."
            ),
            "owner_to_owner": (
                "Il proprietario non può inviare a 'owner'. Soluzione: indirizza un handle di "
                "sessione dalla rubrica, oppure invia un annuncio a tutti in un ambito."
            ),
            "refs_not_checkable": (
                "Questo hub non può validare i riferimenti memory:// (nessun indice delle "
                "memorie è collegato al messenger), quindi rifiuta di portare {refs}. "
                "Soluzione: invia il messaggio senza refs, oppure chiedi all'operatore di "
                "avviare l'hub con le sue memorie aperte."
            ),
            "refs_unresolvable": (
                "Questi refs non portano a nulla che tu possa leggere: {missing}. Soluzione: "
                "scrivi prima la nota (con la scrittura degli strumenti di memoria), poi "
                "rimanda al suo permalink reale: un destinatario non può seguire un "
                "riferimento che non punta a nulla, ed è proprio per questo che esiste refs."
            ),
            "reply_target_missing": (
                "reply_to non indica alcuna busta ({reply_to!r}). Soluzione: rispondi a un id "
                "che ti ha dato messenger_check: una busta oltre il suo expires_at non c'è "
                "più."
            ),
            "to_empty": (
                "to è vuoto. Soluzione: indirizza il messaggio a un handle di "
                "directory_list/directory_query, a 'owner' per il proprietario dell'hub, "
                "oppure imposta type='broadcast' e metti una query della rubrica in to."
            ),
            "unknown_recipient": (
                "Nessuna sessione è registrata all'handle {handle!r}, quindi non c'è una "
                "casella a cui consegnare. Soluzione: esegui directory_list o "
                "directory_query per trovare un handle attivo ({reason})."
            ),
            "stale_recipient": (
                "La sessione {handle!r} è scaduta: ha perso il suo heartbeat, potrebbe già "
                "non esserci più e non leggerebbe mai questo. Soluzione: scegli una sessione "
                "attiva con directory_query, oppure invia un annuncio a tutti nell'ambito invece "
                "che a "
                "un solo handle."
            ),
            "broadcast_query_empty": (
                "Un annuncio a tutti ha bisogno di una query della rubrica in to. Soluzione: '*' "
                "per "
                "ogni sessione attiva, 'capability:review' per un tag di capacità, oppure una "
                "parte dell'ambito che intendi (es. 'billing service')."
            ),
            "broadcast_nobody": (
                "La query dell'annuncio a tutti {query!r} non ha trovato alcuna sessione attiva "
                "oltre "
                "alla tua. Soluzione: allarga la query (directory_query con lo stesso valore "
                "ti mostra esattamente chi raggiungerebbe), oppure indirizza direttamente un "
                "handle."
            ),
            "broadcast_too_many": (
                "La query dell'annuncio a tutti {query!r} ha trovato {count} sessioni attive; il "
                "limite massimo è {limit}. Non è stato inviato nulla: un annuncio a tutti che "
                "raggiunge in silenzio solo metà del suo pubblico è peggio di nessuno. "
                "Soluzione: restringi la query (una parte dell'ambito o 'capability:<tag>'), "
                "oppure scrivilo una volta nella memoria e lascia che gli altri lo richiamino."
            ),
            "envelope_not_found": ("Nessuna busta {envelope_id!r} (mai inviata, o scaduta)."),
            "no_open_app": (
                "In questo momento nessuna sessione di {name} è aperta, quindi non è stato "
                "inviato nulla. Apri {name}, collegalo a palaia e invia di nuovo il messaggio."
            ),
            "no_open_project": (
                "In questo momento nessuna app di AI lavora a «{name}», quindi non è stato "
                "inviato nulla. Aprine una per questo progetto e invia di nuovo il messaggio."
            ),
            "session_over": (
                "La sessione {handle} dell'app di AI è terminata, quindi non è stato inviato "
                "nulla. In una regola scegli invece l'app di AI o il progetto: così palaia trova "
                "la sessione aperta."
            ),
        },
    },
)


class SessionLookup(Protocol):
    """What the messenger needs of the SPEC-402 directory.

    A protocol, not the concrete
    :class:`~palaia_hub.directory.service.DirectoryService`, for the same
    reason :class:`~palaia_hub.messenger.models.RefValidator` is one: the
    real thing is passed in production, a small fake in a unit test, and
    the messenger states its requirement instead of inheriting a whole
    package's surface.
    """

    async def verify(self, handle: str, session_secret: str) -> SessionRecord:
        """The session at ``handle``, if ``session_secret`` matches it."""
        ...

    async def get(self, handle: str) -> SessionRecord:
        """The session at ``handle``, secret unchecked (addressing a peer)."""
        ...

    async def query(
        self, *, scope_contains: str | None = None, capability: str | None = None
    ) -> QueryResult:
        """Sessions matching a directory query (a broadcast's recipients)."""
        ...


class MessengerService:
    """Messenger operations backing the ``messenger_*`` tool family and the
    ``/api/messenger`` REST mirror.

    Args:
        store: the hub's one messenger database.
        directory: the SPEC-402 session directory, for authenticating a
            caller's handle and for resolving a recipient (or a broadcast
            query) to live sessions.
        ref_validator: resolves an envelope's ``memory://`` refs. ``None``
            means this hub cannot check them, and a send carrying refs is
            then **refused** rather than accepted unchecked — fail-closed,
            because an unvalidated ref is exactly the dangling pointer the
            body cap's escape hatch cannot afford.
        publish: the event sink. ``None`` (or left unset) runs a fully
            working messenger that simply publishes nothing, same as
            ``StashService``/``DirectoryService``.
        notifications: the dashboard notification center; an envelope sent
            to ``'owner'`` (issue #365) raises one notification there so the
            owner learns about it without polling the inbox.
    """

    def __init__(
        self,
        store: MessengerStore,
        directory: SessionLookup,
        *,
        ref_validator: RefValidator | None = None,
        publish: Publisher | None = None,
        notifications: NotificationStore | None = None,
    ) -> None:
        self._store = store
        self._directory = directory
        self._ref_validator = ref_validator
        #: Where an envelope addressed to the owner raises a notification
        #: (issue #365) — the dashboard's notification center. ``None``
        #: keeps the inbox readable over ``GET /api/messenger/inbox`` only.
        self._notifications = notifications
        #: Public and reassignable, same reason as ``StashService.publish``:
        #: ``palaia_hub.app.create_app`` builds the service before it has an
        #: event bus in hand.
        self.publish = publish
        self._watchers: list[ArrivalWatcher] = []

    def watch(self, watcher: ArrivalWatcher) -> None:
        """Call ``watcher`` with the recipient handle of every envelope that
        lands in an inbox from now on (issue #1084). In process and
        synchronous, on the event loop that ran the send; a watcher that
        raises is logged and does not fail the send."""
        self._watchers.append(watcher)

    def _tell_watchers(self, recipient: str) -> None:
        for watcher in self._watchers:
            try:
                watcher(recipient)
            except Exception:  # noqa: BLE001 - a watcher must not fail the send
                logger.exception("an arrival watcher failed for %s", recipient)

    # -- events ----------------------------------------------------------

    def _emit(self, event_type: str, data: dict[str, Any]) -> None:
        if self.publish is not None:
            self.publish(event_type, data)

    def _emit_expired(self, expired: list[EnvelopeMetadata]) -> None:
        """``message.expired``, once per envelope the sweep just deleted."""
        for metadata in expired:
            self._emit("message.expired", metadata.model_dump())

    def _notify_owner(self, item: InboxItem) -> None:
        if self._notifications is None:
            return
        envelope = item.envelope
        try:
            self._notifications.create(
                title=f"Message from {envelope.from_}: {envelope.subject}",
                body=envelope.body,
                source="messenger",
            )
        except Exception:  # noqa: BLE001 - a notification must not fail the send
            logger.exception("could not raise a notification for envelope %s", envelope.id)

    # -- authorization ---------------------------------------------------

    async def _authenticate(self, handle: str, session_secret: str) -> SessionRecord:
        try:
            return await self._directory.verify(handle, session_secret)
        except DirectoryError as exc:
            # Re-raised as a messenger error so every caller of this module
            # catches exactly one exception family. The directory's own
            # message already names the fault precisely ("no session
            # registered at handle X" / "session secret does not match") —
            # and identically for both, so a wrong secret cannot be told
            # apart from an unknown handle by the error it produces.
            raise SessionAuthError(
                f"{exc} Fix: use the handle and session_secret this session got "
                "from directory_register — the messenger reads only your own inbox."
            ) from exc

    # -- send ------------------------------------------------------------

    async def send(
        self,
        *,
        sender: str,
        session_secret: str,
        message_type: MessageType,
        to: str,
        subject: str,
        body: str = "",
        urgency: Urgency = "normal",
        expects_reply: bool = False,
        refs: list[str] | None = None,
        reply_to: str | None = None,
        ttl_seconds: float | None = None,
        readable_vaults: frozenset[str] | None = None,
    ) -> SendResult:
        """Validate, address and store one envelope (or a broadcast's fan-out).

        Order matters and is deliberate: the caller is authenticated first,
        then the cheap structural checks, then the refs (an index read),
        then the directory resolution, and only then is anything written.
        Nothing lands in an inbox until every check has passed — a partially
        delivered broadcast is not a state this store can reach.
        """
        await self._authenticate(sender, session_secret)
        return await self._send(
            sender=sender,
            message_type=message_type,
            to=to,
            subject=subject,
            body=body,
            urgency=urgency,
            expects_reply=expects_reply,
            refs=refs,
            reply_to=reply_to,
            ttl_seconds=ttl_seconds,
            readable_vaults=readable_vaults,
            fence_reply=True,
        )

    async def send_as_owner(
        self,
        *,
        message_type: MessageType,
        to: str,
        subject: str,
        body: str = "",
        urgency: Urgency = "normal",
        expects_reply: bool = False,
        refs: list[str] | None = None,
        reply_to: str | None = None,
        ttl_seconds: float | None = None,
        readable_vaults: frozenset[str] | None = None,
        delivery: str = "",
    ) -> SendResult:
        """Owner control: send as the hub's owner (SPEC-405 deliverable #2,
        MASTERPLAN §5.4 trust rule #7 — "the human can ... join in").

        No SPEC-402 session secret is checked here — there is no session to
        prove one for. This is safe only because of who calls it, and there
        are exactly three callers, none of which lets an MCP client choose
        what gets sent as the owner:

        1. :mod:`palaia_hub.messenger_api`'s ``POST /api/messenger/send``,
           which sits behind the owner's signed-in session and CSRF token
           (:mod:`palaia_hub.admin_session`): a *stronger* proof of "this
           really is the owner" than a session secret is of "this really is
           session X", not a weaker substitute for it.
        2. The Telegram connector's ``kind: messenger`` route
           (:meth:`palaia_hub.telegram.service.TelegramService.handle_update`,
           running since issue #439). There is no request to authenticate
           there: the recipient, envelope type and urgency all come from a
           route the *operator* wrote into ``config.yaml``, and the
           Telegram message supplies only the subject line and the body —
           which names the Telegram sender — never the address, ``refs`` or
           ``reply_to``. It is the owner's standing instruction to relay one
           chat to one recipient, and the relayed words are a human's, not
           the owner's own; the threat model's Telegram section (B7) is
           where that residual risk is stated.
        3. An automation's ``messenger`` action
           (:class:`palaia_hub.automations.dispatcher.AutomationDispatcher`,
           issue #1103): the recipient, type and urgency are the ones the
           owner saved in the automation; the event fills the subject and the
           body.

        ``delivery`` is the caller's durable id for this one message, the
        same on every attempt at it. A message stored under it before is not
        stored again, whatever became of it or of its recipients since, and
        the result then names no envelope.

        The sender is always :data:`~palaia_hub.messenger.models.OWNER_HANDLE`,
        and a reply is not fenced to a thread the owner already took part in
        — reading along and then answering is exactly trust rule #7's "join
        in", so the fence :meth:`send` applies to an ordinary session does
        not apply here. A fourth caller needs the same kind of argument
        written down here before it is added.
        """
        return await self._send(
            sender=OWNER_HANDLE,
            message_type=message_type,
            to=to,
            subject=subject,
            body=body,
            urgency=urgency,
            expects_reply=expects_reply,
            refs=refs,
            reply_to=reply_to,
            ttl_seconds=ttl_seconds,
            readable_vaults=readable_vaults,
            fence_reply=False,
            delivery=delivery,
        )

    async def _send(
        self,
        *,
        sender: str,
        message_type: MessageType,
        to: str,
        subject: str,
        body: str,
        urgency: Urgency,
        expects_reply: bool,
        refs: list[str] | None,
        reply_to: str | None,
        ttl_seconds: float | None,
        readable_vaults: frozenset[str] | None,
        fence_reply: bool,
        delivery: str = "",
    ) -> SendResult:
        """The validate-address-store pipeline shared by :meth:`send` (an
        authenticated session, fenced to threads it took part in) and
        :meth:`send_as_owner` (the owner — through the dashboard's own gate,
        or an operator-written Telegram route — never fenced) — one
        implementation of "what a send actually does", not two copies that
        could drift.
        """
        taken = await asyncio.to_thread(self._store.is_taken, delivery) if delivery else False
        if taken:
            # Before anything is checked: the recipient may be gone by now,
            # and the message was delivered all the same.
            logger.info("messenger: %s was delivered before; not sent again", delivery)
            return SendResult(envelopes=[], recipients=[], broadcast_query=None)
        clean_refs = check_refs(refs)
        self._check_refs_resolve(clean_refs, readable_vaults)
        parent = await self._reply_target(reply_to)
        if (
            fence_reply
            and parent is not None
            and sender
            not in (
                parent.envelope.from_,
                parent.recipient,
            )
        ):
            raise NotYourEnvelopeError(
                f"envelope {reply_to!r} is not yours to reply to — you are neither "
                "its sender nor its recipient. Fix: reply only to envelopes "
                "messenger_check handed you."
            )
        if parent is not None and message_type == "broadcast":
            raise InvalidEnvelopeError(_T.later("broadcast_not_reply"))
        if sender == OWNER_HANDLE and to.strip() == OWNER_HANDLE:
            raise InvalidEnvelopeError(_T.later("owner_to_owner"))
        if message_type == "broadcast":
            recipients = await self._broadcast_recipients(sender, to)
            addressed_to = to.strip()
            broadcast: str | None = addressed_to
        else:
            # Only the owner's own sends name an app or a project; a session
            # picks its peer from the directory itself.
            chosen = to if fence_reply else await self._chosen_session(to)
            recipient = await self._directed_recipient(chosen, for_owner=not fence_reply)
            recipients = [recipient]
            addressed_to = recipient
            broadcast = None

        items, expired = await asyncio.to_thread(
            self._store.create,
            type=message_type,
            sender=sender,
            addressed_to=addressed_to,
            recipients=recipients,
            subject=subject,
            urgency=urgency,
            expects_reply=expects_reply,
            body=body,
            refs=clean_refs,
            reply_to=reply_to,
            ttl_seconds=ttl_seconds,
            delivery=delivery,
        )
        self._emit_expired(expired)
        for item in items:
            self._emit("message.sent", EnvelopeMetadata.of(item).model_dump())
            if item.recipient == OWNER_HANDLE:
                self._notify_owner(item)
            else:
                self._tell_watchers(item.recipient)
        return SendResult(
            envelopes=[item.envelope for item in items],
            recipients=[item.recipient for item in items],
            broadcast_query=broadcast,
        )

    async def forget_deliveries(self, keep: Collection[str]) -> int:
        """Drop the old receipts of messages sent under a ``delivery`` id,
        except for those that can still be sent again (``keep``)."""
        return await asyncio.to_thread(self._store.forget_deliveries, keep)

    def _check_refs_resolve(self, refs: list[str], readable_vaults: frozenset[str] | None) -> None:
        if not refs:
            return
        if self._ref_validator is None:
            raise UnresolvableRefError(_T.later("refs_not_checkable", refs=refs))
        missing = self._ref_validator.unresolvable(refs, readable_vaults=readable_vaults)
        if missing:
            raise UnresolvableRefError(_T.later("refs_unresolvable", missing=missing))

    async def _reply_target(self, reply_to: str | None) -> InboxItem | None:
        """The envelope ``reply_to`` names, or ``None`` — no participant
        fence here (that is :meth:`_send`'s job, via ``fence_reply``): an
        ordinary session's reply may only answer a thread it took part in,
        but the owner's :meth:`send_as_owner` may reply to anything (trust
        rule #7's "join in"), and this helper is what both share.
        """
        if reply_to is None:
            return None
        item, expired = await asyncio.to_thread(self._store.item, reply_to)
        self._emit_expired(expired)
        if item is None:
            raise EnvelopeNotFoundError(_T.later("reply_target_missing", reply_to=reply_to))
        return item

    async def _chosen_session(self, to: str) -> str:
        """The handle of the open session ``to`` means now, when it names an
        AI app or a project (issue #1390); else ``to`` itself."""
        found = await self._directory.query()
        is_choice, handle = session_choice(to, found.sessions)
        if not is_choice:
            return to
        if handle is None:
            name = to.partition(":")[2].strip()
            by_app = to.strip().lower().startswith(APP_PREFIX)
            raise UnknownRecipientError(
                _T.later("no_open_app" if by_app else "no_open_project", name=name)
            )
        return handle

    async def _directed_recipient(self, to: str, *, for_owner: bool = False) -> str:
        """The recipient handle, refusing an unknown or stale session in
        plain language (SPEC-403 deliverable #3)."""
        handle = to.strip()
        if not handle:
            raise InvalidEnvelopeError(_T.later("to_empty"))
        if handle == OWNER_HANDLE:
            # The owner has no directory row (there is no session to
            # register) but does have an inbox (issue #365): the dashboard
            # reads it, and every envelope for it raises a notification.
            return OWNER_HANDLE
        try:
            session = await self._directory.get(handle)
        except DirectoryError as exc:
            if for_owner:
                raise UnknownRecipientError(_T.later("session_over", handle=handle)) from exc
            raise UnknownRecipientError(
                _T.later("unknown_recipient", handle=handle, reason=str(exc))
            ) from exc
        if session.status == "stale":
            if for_owner:
                raise StaleRecipientError(_T.later("session_over", handle=handle))
            raise StaleRecipientError(_T.later("stale_recipient", handle=handle))
        return session.handle

    async def _broadcast_recipients(self, sender: str, to: str) -> list[str]:
        """Resolve a broadcast's directory query, capped hard at
        :data:`~palaia_hub.messenger.models.MAX_BROADCAST_RECIPIENTS`.

        Over the cap is a **loud error**, never a silent truncation: a
        broadcast that reached 20 of 40 sessions and reported success is
        indistinguishable from one that reached everybody, and the sender
        would never learn which half missed it.
        """
        query = to.strip()
        if not query:
            raise InvalidEnvelopeError(_T.later("broadcast_query_empty"))
        scope_contains, capability = broadcast_query(query)
        result = await self._directory.query(scope_contains=scope_contains, capability=capability)
        recipients = [
            session.handle
            for session in result.sessions
            if session.handle != sender and session.status != "stale"
        ]
        if not recipients:
            raise BroadcastError(_T.later("broadcast_nobody", query=to))
        if len(recipients) > MAX_BROADCAST_RECIPIENTS:
            raise BroadcastError(
                _T.later(
                    "broadcast_too_many",
                    query=to,
                    count=len(recipients),
                    limit=MAX_BROADCAST_RECIPIENTS,
                )
            )
        return recipients

    # -- read ------------------------------------------------------------

    async def check(self, handle: str, session_secret: str) -> CheckResult:
        """Every envelope for ``handle`` that is not acked yet.

        New ones are marked delivered; ones delivered by an earlier call and
        still unacked come back again (at-least-once, issue #340), listed in
        ``redelivered`` so a client can tell a repeat from news. Fires
        ``message.received`` once per envelope, on the call that first
        delivers it — metadata only, which is the SPEC's contract test: the
        body reaches the recipient through this call's *result*, and never
        travels the bus.
        """
        await self._authenticate(handle, session_secret)
        items, expired, newly_delivered = await asyncio.to_thread(self._store.check, handle)
        self._emit_expired(expired)
        for item in items:
            if item.envelope.id in newly_delivered:
                self._emit("message.received", EnvelopeMetadata.of(item).model_dump())
        return CheckResult(
            handle=handle,
            envelopes=[item.envelope for item in items],
            redelivered=[
                item.envelope.id for item in items if item.envelope.id not in newly_delivered
            ],
        )

    async def owner_inbox(self) -> CheckResult:
        """The owner's inbox (issue #365) — everything sent ``to='owner'``
        and not acked yet, bodies included ("bodies only for the owner via
        the admin surface"). Reading marks envelopes delivered, as
        :meth:`check` does for a session. No secret: the one caller,
        ``GET /api/messenger/inbox``, sits behind the owner's signed-in
        session."""
        items, expired, newly_delivered = await asyncio.to_thread(self._store.check, OWNER_HANDLE)
        self._emit_expired(expired)
        for item in items:
            if item.envelope.id in newly_delivered:
                self._emit("message.received", EnvelopeMetadata.of(item).model_dump())
        return CheckResult(
            handle=OWNER_HANDLE,
            envelopes=[item.envelope for item in items],
            redelivered=[
                item.envelope.id for item in items if item.envelope.id not in newly_delivered
            ],
        )

    async def owner_ack(self, envelope_id: str) -> AckResult:
        """Close one envelope in the owner's inbox (issue #365)."""
        return await self._ack_as(OWNER_HANDLE, envelope_id)

    async def ack(self, handle: str, session_secret: str, envelope_id: str) -> AckResult:
        """Close one envelope in the caller's own inbox."""
        await self._authenticate(handle, session_secret)
        return await self._ack_as(handle, envelope_id)

    async def _ack_as(self, recipient: str, envelope_id: str) -> AckResult:
        item, expired, newly_delivered = await asyncio.to_thread(
            self._store.ack, envelope_id, recipient
        )
        self._emit_expired(expired)
        if newly_delivered:
            # Acked without a prior check (issue #396): the envelope still
            # reached its recipient, so the delivery event fires here.
            delivered = EnvelopeMetadata.of(item).model_copy(update={"state": "delivered"})
            self._emit("message.received", delivered.model_dump())
        return AckResult(id=item.envelope.id, acked=True, state=item.state)

    async def thread(self, handle: str, session_secret: str, envelope_id: str) -> ThreadResult:
        """One envelope's reply chain, narrowed to the caller's own copies.

        The narrowing is the fence: a thread can contain envelopes addressed
        to third parties (a handoff answered by somebody else), and this
        caller has no claim on those bodies. They are filtered out rather
        than the whole call being refused, so a legitimate participant still
        sees their own half of the conversation.
        """
        await self._authenticate(handle, session_secret)
        items, expired = await asyncio.to_thread(self._store.thread, envelope_id)
        self._emit_expired(expired)
        mine = [item for item in items if handle in (item.envelope.from_, item.recipient)]
        if not mine:
            raise NotYourEnvelopeError(
                f"envelope {envelope_id!r} is not part of any thread you took part "
                "in. Fix: pass an id from your own messenger_check result."
            )
        # The thread's true root (issue #396) — the same id
        # ``thread_metadata`` reports, not the caller's first own copy.
        return ThreadResult(
            root_id=items[0].envelope.id, envelopes=[item.envelope for item in mine]
        )

    # -- REST mirror (the owner's admin surface) --------------------------

    async def outbox(self, handle: str) -> FlowsResult:
        """One sender's outbox (SPEC-403 deliverable #2's "sender outbox
        view"), as metadata: what this handle sent, and how far each copy
        got — ``pending`` (nobody has checked yet), ``delivered``, ``acked``.

        Read-side only, and bodies withheld like every other listing here.
        A broadcast shows one row per recipient, which is the whole point of
        an outbox view: "who actually got this" is a question a fan-out
        raises and a single ``SendResult`` cannot answer later.
        """
        items, expired = await asyncio.to_thread(self._store.outbox, handle)
        self._emit_expired(expired)
        return FlowsResult(flows=[EnvelopeMetadata.of(item) for item in items])

    async def flows(
        self,
        *,
        handle: str | None = None,
        message_type: MessageType | None = None,
        state: DeliveryState | None = None,
        limit: int = DEFAULT_FLOW_LIMIT,
    ) -> FlowsResult:
        """Recent message flows as metadata — SPEC-403 deliverable #6, the
        feed SPEC-405's observability screen reads. No bodies."""
        items, expired = await asyncio.to_thread(
            self._store.flows,
            handle=handle,
            message_type=message_type,
            state=state,
            limit=limit,
        )
        self._emit_expired(expired)
        return FlowsResult(flows=[EnvelopeMetadata.of(item) for item in items])

    async def thread_metadata(self, envelope_id: str) -> ThreadMetadataResult:
        """One thread as metadata — no bodies, no session secret needed
        (this surface is already behind the admin session gate)."""
        items, expired = await asyncio.to_thread(self._store.thread, envelope_id)
        self._emit_expired(expired)
        return ThreadMetadataResult(
            root_id=items[0].envelope.id if items else envelope_id,
            flows=[EnvelopeMetadata.of(item) for item in items],
        )

    async def envelope_detail(self, envelope_id: str) -> EnvelopeDetailResult:
        """One envelope **with** its body — the owner's read (deliverable
        #6: "bodies only for the owner via the admin surface")."""
        item, expired = await asyncio.to_thread(self._store.item, envelope_id)
        self._emit_expired(expired)
        if item is None:
            raise EnvelopeNotFoundError(_T.later("envelope_not_found", envelope_id=envelope_id))
        return EnvelopeDetailResult(item=item)

    async def end_conversation(self, envelope_id: str) -> EndConversationResult:
        """Owner control: expire a thread's undelivered envelopes (SPEC-405
        deliverable #2, MASTERPLAN §5.4 trust rule #7 — "shut a conversation
        down"). See :meth:`~palaia_hub.messenger.store.MessengerStore.
        expire_thread` for exactly what "undelivered" excludes. Fires
        ``message.expired`` for every envelope this call itself expired, and
        for whatever the routine TTL sweep found on the way in — both are
        the same event, because both mean the same thing to whoever would
        have received them: this envelope will not be delivered.
        """
        root_id, thread_expired, swept = await asyncio.to_thread(
            self._store.expire_thread, envelope_id
        )
        self._emit_expired(swept)
        self._emit_expired(thread_expired)
        return EndConversationResult(root_id=root_id, expired=thread_expired)

    async def expire_inbox(self, handle: str) -> list[EnvelopeMetadata]:
        """Hub control: expire what waits unacked in ``handle``'s inbox,
        because the hub's own session behind it is gone for good (a deleted
        palaia agent, issue #1146), so a later owner of the same handle never
        reads it. Fires ``message.expired`` for each, and for whatever the
        routine TTL sweep found on the way in."""
        expired, swept = await asyncio.to_thread(self._store.expire_inbox, handle)
        self._emit_expired(swept)
        self._emit_expired(expired)
        return expired

    async def sweep(self) -> list[EnvelopeMetadata]:
        """Run the TTL sweep alone and fire ``message.expired`` for each.

        The store already sweeps on every call, so nothing depends on this
        being invoked — it exists so a hub (or a test) can make expiry
        happen at a moment of its choosing instead of at whatever moment the
        next reader happens to arrive.
        """
        expired = await asyncio.to_thread(self._store.sweep)
        self._emit_expired(expired)
        return expired


def envelope_summary(envelope: Envelope) -> str:
    """One compact line for an envelope: type, urgency, sender, subject, refs.

    The messenger's text rendering is compact **by design** (SPEC-403
    deliverable #3) — a session polling its inbox should pay for a subject
    line, not for every body it has not decided to read yet. Shared by the
    tool family and the tests so the rule has one implementation.
    """
    parts = [f"[{envelope.type}/{envelope.urgency} from {envelope.from_}] {envelope.subject}"]
    if envelope.expects_reply:
        parts.append("(reply expected)")
    if envelope.refs:
        parts.append(f"refs: {', '.join(envelope.refs)}")
    return " ".join(parts)


__all__ = ["ArrivalWatcher", "MessengerService", "Publisher", "SessionLookup", "envelope_summary"]
