"""The messenger envelope and its result shapes (SPEC-403 deliverable #1).

**The envelope is the protocol.** Its shape is fixed by the SPEC and
implemented verbatim here — ``{id, type, from, to, subject, urgency,
expects_reply, body, refs, reply_to, created_at, expires_at}``. Nothing may
be added to it casually: two sessions on different providers agree on this
dict and nothing else, so a field that appears on one hub and not another
is a protocol fork. Everything the *hub* knows about an envelope but the
protocol does not — which inbox holds this copy, whether it has been
delivered or acked — lives on :class:`InboxItem` around the envelope, not
inside it.

``from`` is a Python keyword, so the field is spelled ``from_``, validates
from either name (``validation_alias``) and — because ``serialize_by_alias``
is set — always *serializes* as ``from`` (``serialization_alias``). Split
across those two settings rather than one plain ``alias=`` on purpose:
``alias`` also renames the keyword in pydantic's synthesized ``__init__``,
which would make every construction in this package read
``Envelope(**{"from": ...})``. The wire shape is what the SPEC fixed; the
attribute name is an implementation detail of this file.

**The body cap is the token-discipline rule as a mechanism** (MASTERPLAN
§5.4): :data:`MAX_BODY_BYTES` is a hard cap measured in UTF-8 bytes, and
:func:`check_body` refuses an over-long body with an error that names the
fix — write it to memory once and point at it with ``refs`` — rather than
truncating, which would silently lose the half nobody re-read.

**Never the body on the bus.** :class:`EnvelopeMetadata` is the envelope
with its body withheld and the hub's own delivery state added. It is the
one shape the event bus (``message.sent``/``message.received``/
``message.expired``) and the ``/api/messenger`` observability mirror both
use, so "the body never leaves the hub except to its recipient" is one
class's invariant instead of a rule restated at every call site.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, Protocol

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from ..directory.models import SessionRecord
from ..i18n import define_messages

#: The envelope's ``type`` vocabulary, verbatim from SPEC-403 deliverable #1
#: / MASTERPLAN §5.4. Typed messages, not chat: a recipient can route on
#: this without reading a word of the body.
MessageType = Literal["request", "inform", "question", "handoff", "broadcast"]

#: The envelope's ``urgency`` vocabulary.
Urgency = Literal["low", "normal", "high"]

#: Where one envelope copy stands in its recipient's inbox. ``pending`` — it
#: has been sent but the recipient has not run ``messenger_check`` yet;
#: ``delivered`` — a check handed it over (and fired ``message.received``);
#: ``acked`` — the recipient closed it with ``messenger_ack``. Never an
#: input a caller sets directly.
DeliveryState = Literal["pending", "delivered", "acked"]

#: Hard cap on ``subject``, in characters (SPEC-403 deliverable #1).
MAX_SUBJECT_CHARS = 200

#: Hard cap on ``body``, in UTF-8 **bytes** — not characters (SPEC-403
#: deliverable #1). Bytes, because that is what a transport and a token
#: budget actually pay for, and because a cap in characters would let a
#: body of emoji cost four times a body of ASCII.
MAX_BODY_BYTES = 4096

#: Hard cap on ``refs``, in characters of all entries together (issue
#: #1269). The subject and body caps alone left an envelope unbounded: a
#: palaia agent's run takes the oldest waiting message whole, and one with
#: 600 references outgrew what a run can take. With this cap every envelope
#: fits one run (``tests/agents/test_messenger_delivery.py`` holds that).
MAX_REFS_CHARS = 4096

#: Default time-to-live for an envelope: 24 hours (SPEC-403 deliverable #2).
DEFAULT_TTL_SECONDS = 86_400.0

#: The longest TTL a sender may ask for: 7 days (SPEC-403 deliverable #2).
#: An envelope is a message, not a record — anything that should outlive a
#: week belongs in the vault, which is what ``refs`` is for.
MAX_TTL_SECONDS = 604_800.0

#: The most recipients one ``broadcast`` may fan out to (SPEC-403
#: deliverable #2, hard cap). A query resolving to more than this is
#: refused with the count, not silently truncated: a partial broadcast that
#: looks like a whole one is worse than no broadcast.
MAX_BROADCAST_RECIPIENTS = 20

#: The scheme every ``refs`` entry must carry. Required explicitly (the
#: resolver itself would accept a bare permalink) so an envelope's ``refs``
#: is unambiguously a list of addresses and never a list of loose words.
MEMORY_SCHEME = "memory://"

#: ``to`` prefix selecting a capability-tag broadcast rather than the
#: default scope-substring one — see :func:`broadcast_query`.
CAPABILITY_QUERY_PREFIX = "capability:"

#: ``to`` value meaning "every live session in the directory".
EVERYONE_QUERY = "*"

#: The owner's rules name an AI app or a project instead of one session, whose
#: handle ends with it (issue #1390): :func:`session_choice`.
APP_PREFIX = "app:"
PROJECT_PREFIX = "project:"

#: The ``platform`` palaia's own agents have in the directory.
OWN_AGENT_PLATFORM = "palaia"

#: The ``from`` every owner-sent envelope carries (SPEC-405 deliverable #2:
#: "send as owner"). Never a SPEC-402 directory handle — the owner has no
#: session to register, and never needs one: the dashboard's own
#: ``/api/messenger/send`` route is already behind the owner's signed-in
#: session and CSRF token (:mod:`palaia_hub.admin_session`), which is what
#: :meth:`~palaia_hub.messenger.service.MessengerService.send_as_owner`
#: trusts instead of a session secret. (Its one other caller, the Telegram
#: connector's operator-written ``kind: messenger`` route, is argued for in
#: that method's docstring.) A real directory handle can never
#: collide with this value (handles are random
#: :data:`~palaia_hub.directory.store.HANDLE_CHARS`-character tokens, never
#: a plain word), so a recipient can tell "the owner" apart from any agent
#: session on sight.
OWNER_HANDLE = "owner"


class Envelope(BaseModel):
    """One message between two sessions — the fixed protocol shape.

    Every field is server-minted or sender-supplied-and-validated; none is
    optional at rest (``reply_to`` is nullable, not absent). See the module
    docstring for why ``from_`` is spelled with a trailing underscore.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True, serialize_by_alias=True)

    #: Server-minted. Never supplied by a sender — an envelope id is the
    #: only handle a reply, an ack or a thread walk has, so a caller able to
    #: choose one could overwrite or hijack somebody else's message.
    id: str
    type: MessageType
    #: The sender's directory handle (SPEC-402), proven by their session
    #: secret at send time — see :mod:`palaia_hub.messenger.service`.
    from_: str = Field(validation_alias=AliasChoices("from", "from_"), serialization_alias="from")
    #: The recipient handle as *addressed*: a directory handle for every
    #: type but ``broadcast``, and the directory query itself for a
    #: broadcast (so a broadcast copy still says what net it was cast
    #: with). Which inbox this copy actually landed in is
    #: :attr:`InboxItem.recipient`, not this field.
    to: str
    subject: str
    urgency: Urgency
    expects_reply: bool
    body: str
    #: ``memory://`` references, each validated at send time to resolve in
    #: a vault the sender can read (SPEC-403 deliverable #1). This is where
    #: long content goes — once, in the vault — instead of into the body.
    refs: list[str]
    #: The envelope this one answers, or ``None``. The only thread link
    #: there is: :meth:`palaia_hub.messenger.store.MessengerStore.thread`
    #: walks it up to the root and back down again.
    reply_to: str | None
    created_at: float
    expires_at: float

    @property
    def body_bytes(self) -> int:
        return len(self.body.encode("utf-8"))


class InboxItem(BaseModel):
    """One envelope copy in one inbox: the protocol shape plus the hub's own
    delivery bookkeeping.

    Kept deliberately *outside* :class:`Envelope` — see the module
    docstring. A broadcast fans out to one of these per recipient, each
    wrapping its own separately-minted envelope.
    """

    model_config = ConfigDict(extra="forbid")

    envelope: Envelope
    #: The handle whose inbox holds this copy. Equal to ``envelope.to`` for
    #: everything but a broadcast, where ``to`` is the query instead.
    recipient: str
    state: DeliveryState
    delivered_at: float | None
    acked_at: float | None


class EnvelopeMetadata(BaseModel):
    """An envelope with its **body withheld**, plus delivery state.

    The single shape used by every surface that must not carry a body: the
    three ``message.*`` events (SPEC-403 deliverable #5 — "never the body")
    and the ``/api/messenger`` observability mirror (deliverable #6 —
    "bodies only for the owner via the admin surface"). ``body_bytes`` is
    the honest substitute: how much there is to read, without reading it.

    There is no ``body`` field here, and adding one would be a security
    regression, not a feature — the contract test in
    ``tests/messenger/test_service.py`` asserts as much against the live
    event bus.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True, serialize_by_alias=True)

    id: str
    type: MessageType
    from_: str = Field(validation_alias=AliasChoices("from", "from_"), serialization_alias="from")
    to: str
    recipient: str
    subject: str
    urgency: Urgency
    expects_reply: bool
    refs: list[str]
    reply_to: str | None
    created_at: float
    expires_at: float
    state: DeliveryState
    body_bytes: int

    @classmethod
    def of(cls, item: InboxItem) -> EnvelopeMetadata:
        envelope = item.envelope
        return cls(
            id=envelope.id,
            type=envelope.type,
            from_=envelope.from_,
            to=envelope.to,
            recipient=item.recipient,
            subject=envelope.subject,
            urgency=envelope.urgency,
            expects_reply=envelope.expects_reply,
            refs=list(envelope.refs),
            reply_to=envelope.reply_to,
            created_at=envelope.created_at,
            expires_at=envelope.expires_at,
            state=item.state,
            body_bytes=envelope.body_bytes,
        )


# -- results ------------------------------------------------------------------


class SendResult(BaseModel):
    """``messenger_send``'s result: every envelope actually minted.

    One element for a directed message; one per resolved recipient for a
    broadcast (each with its own id — "fans out as individual envelopes",
    SPEC-403 deliverable #2).
    """

    model_config = ConfigDict(extra="forbid")

    envelopes: list[Envelope]
    recipients: list[str]
    #: The directory query a broadcast was resolved from, else ``None``.
    broadcast_query: str | None = None


class CheckResult(BaseModel):
    """``messenger_check``'s result: every envelope in the caller's own inbox
    that is not acked yet — the new ones now marked delivered, plus the ones
    an earlier check already delivered (issue #340)."""

    model_config = ConfigDict(extra="forbid")

    handle: str
    envelopes: list[Envelope]
    #: Ids in ``envelopes`` that an earlier ``check`` already returned and
    #: nobody acked since. Empty on a first read.
    redelivered: list[str] = Field(default_factory=list)


class AckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    acked: bool
    state: DeliveryState


class ThreadResult(BaseModel):
    """``messenger_thread``'s result: one envelope's whole reply chain,
    oldest first, narrowed to the copies the caller took part in."""

    model_config = ConfigDict(extra="forbid")

    root_id: str
    envelopes: list[Envelope]


class FlowsResult(BaseModel):
    """``GET /api/messenger`` — message flows as **metadata only**."""

    model_config = ConfigDict(extra="forbid")

    flows: list[EnvelopeMetadata]


class ThreadMetadataResult(BaseModel):
    """``GET /api/messenger/threads/{id}`` — a thread as metadata only."""

    model_config = ConfigDict(extra="forbid")

    root_id: str
    flows: list[EnvelopeMetadata]


class EndConversationResult(BaseModel):
    """Owner control: "end a conversation" (SPEC-405 deliverable #2,
    MASTERPLAN §5.4 trust rule #7 — "shut a conversation down").

    ``expired`` is only the envelopes this call itself expired — the
    thread's still-``pending`` (undelivered) copies. Delivered/acked copies
    are left alone: the SPEC's own words are "expires the thread's
    undelivered envelopes", not "deletes the conversation's history", and a
    recipient who already has a copy locally is not un-sent to by this
    call. Deliberately not exposed as an MCP tool: the SPEC-304 rule this
    SPEC inherits keeps destructive owner controls dashboard-only, and this
    is one — see :mod:`palaia_hub.messenger_api`.
    """

    model_config = ConfigDict(extra="forbid")

    root_id: str
    expired: list[EnvelopeMetadata]


class EnvelopeDetailResult(BaseModel):
    """``GET /api/messenger/envelopes/{id}`` — the owner's body-bearing read
    (SPEC-403 deliverable #6: "bodies only for the owner via the admin
    surface", which is exactly what ``/api/*`` behind
    :mod:`palaia_hub.admin_session` is)."""

    model_config = ConfigDict(extra="forbid")

    item: InboxItem


# -- errors -------------------------------------------------------------------


# The texts the owner meets in the dashboard's compose form; the same checks
# answer agents through the MCP tools, where they stay English.
_T = define_messages(
    "messenger_models",
    {
        "en": {
            "subject_empty": (
                "subject is empty. Fix: give this message a one-line subject — it is "
                "what a recipient routes on before reading anything else."
            ),
            "subject_too_long": (
                "subject is {size} characters; the limit is {limit}. "
                "Fix: shorten it to one line — the detail belongs in the body, and "
                "anything long belongs in memory with a memory:// reference in refs."
            ),
            "body_too_large": (
                "body is {size} UTF-8 bytes; the hard limit is {limit}. "
                "Fix: write it to memory and reference it — put the long content in "
                "a note with the memory tools' write, then pass that note's "
                "memory:// permalink in refs and keep the body to a short summary. "
                "Messages point at knowledge; they do not carry it."
            ),
            "ref_not_memory": (
                "refs entry {ref!r} is not a memory:// reference. Fix: write it "
                "as {scheme}<permalink> (e.g. "
                "{scheme}projects/api-gateway) — refs addresses notes in "
                "a vault, it is not a free-text field."
            ),
            "refs_too_long": (
                "the references in refs are {size} characters together; the limit is "
                "{limit}. Fix: list them in one memory note and reference that note — "
                "a message points at a few notes, it does not carry a catalogue."
            ),
            "ttl_not_positive": (
                "ttl_seconds must be positive (got {ttl}). Fix: leave it "
                "unset for the {hours}h default."
            ),
            "ttl_too_long": (
                "ttl_seconds is {ttl}; the maximum is "
                "{maximum} (7 days). Fix: a message that must outlive a "
                "week is not a message — write it to memory and reference it."
            ),
            "broadcast_no_capability": (
                "broadcast query {query!r} names no capability. Fix: write "
                "'{prefix}review' to reach every session "
                "tagged 'review'."
            ),
        },
        "de": {
            "subject_empty": (
                "Der Betreff ist leer. Lösung: Gib der Nachricht einen einzeiligen Betreff — "
                "danach richtet sich ein Empfänger, bevor er sonst etwas liest."
            ),
            "subject_too_long": (
                "Der Betreff hat {size} Zeichen; erlaubt sind {limit}. Lösung: Kürz ihn auf "
                "eine Zeile — die Einzelheiten gehören in den Text, und alles Lange gehört "
                "ins Gedächtnis, mit einem memory://-Verweis in refs."
            ),
            "body_too_large": (
                "Der Text hat {size} UTF-8-Bytes; die harte Grenze liegt bei {limit}. "
                "Lösung: Schreib ihn ins Gedächtnis und verweise darauf — leg den langen "
                "Inhalt als Notiz mit dem Schreiben der Gedächtnis-Tools an, gib dann den "
                "memory://-Permalink dieser Notiz in refs an und halte den Text bei einer "
                "kurzen Zusammenfassung. Nachrichten zeigen auf Wissen; sie tragen es nicht."
            ),
            "ref_not_memory": (
                "Der refs-Eintrag {ref!r} ist kein memory://-Verweis. Lösung: Schreib ihn als "
                "{scheme}<permalink> (z. B. {scheme}projects/api-gateway) — refs adressiert "
                "Notizen in einem Gedächtnis und ist kein Freitextfeld."
            ),
            "refs_too_long": (
                "Die Verweise in refs haben zusammen {size} Zeichen; erlaubt sind {limit}. "
                "Lösung: Führ sie in einer Notiz im Gedächtnis auf und verweise auf diese "
                "Notiz — eine Nachricht zeigt auf wenige Notizen, sie trägt keinen Katalog."
            ),
            "ttl_not_positive": (
                "ttl_seconds muss positiv sein (erhalten: {ttl}). Lösung: Lass es leer, dann "
                "gilt der Standard von {hours} Std."
            ),
            "ttl_too_long": (
                "ttl_seconds ist {ttl}; das Maximum ist {maximum} (7 Tage). Lösung: Eine "
                "Nachricht, die länger als eine Woche gelten muss, ist keine Nachricht — "
                "schreib sie ins Gedächtnis und verweise darauf."
            ),
            "broadcast_no_capability": (
                "Die Rundmeldungs-Abfrage {query!r} nennt keine Fähigkeit. Lösung: Schreib "
                "'{prefix}review', um jede Sitzung mit dem Tag 'review' zu erreichen."
            ),
        },
        "es": {
            "subject_empty": (
                "El asunto está vacío. Solución: ponle a este mensaje un asunto de una línea; "
                "es lo que un destinatario usa para decidir antes de leer nada más."
            ),
            "subject_too_long": (
                "El asunto tiene {size} caracteres; el límite es {limit}. Solución: acórtalo "
                "a una línea; el detalle va en el cuerpo, y lo largo va en la memoria con una "
                "referencia memory:// en refs."
            ),
            "body_too_large": (
                "El cuerpo tiene {size} bytes UTF-8; el límite estricto es {limit}. Solución: "
                "escríbelo en la memoria y haz referencia a él: guarda el contenido largo en "
                "una nota con la escritura de las herramientas de memoria, pasa el permalink "
                "memory:// de esa nota en refs y deja el cuerpo en un resumen corto. Los "
                "mensajes apuntan al conocimiento; no lo transportan."
            ),
            "ref_not_memory": (
                "La entrada de refs {ref!r} no es una referencia memory://. Solución: "
                "escríbela como {scheme}<permalink> (p. ej. {scheme}projects/api-gateway); "
                "refs direcciona notas de una memoria, no es un campo de texto libre."
            ),
            "refs_too_long": (
                "Las referencias de refs suman {size} caracteres; el límite es {limit}. "
                "Solución: enuméralas en una nota de la memoria y haz referencia a esa "
                "nota; un mensaje apunta a unas pocas notas, no transporta un catálogo."
            ),
            "ttl_not_positive": (
                "ttl_seconds debe ser positivo (recibido: {ttl}). Solución: déjalo sin "
                "indicar para usar el valor por defecto de {hours} h."
            ),
            "ttl_too_long": (
                "ttl_seconds es {ttl}; el máximo es {maximum} (7 días). Solución: un mensaje "
                "que debe durar más de una semana no es un mensaje; escríbelo en la memoria y "
                "haz referencia a él."
            ),
            "broadcast_no_capability": (
                "La consulta de difusión {query!r} no nombra ninguna capacidad. Solución: "
                "escribe '{prefix}review' para llegar a todas las sesiones con la etiqueta "
                "'review'."
            ),
        },
        "fr": {
            "subject_empty": (
                "L'objet est vide. Solution : donne à ce message un objet d'une ligne — c'est "
                "ce sur quoi un destinataire se base avant de lire quoi que ce soit d'autre."
            ),
            "subject_too_long": (
                "L'objet fait {size} caractères ; la limite est de {limit}. Solution : "
                "raccourcis-le à une ligne — le détail va dans le corps, et tout ce qui est "
                "long va dans la mémoire, avec une référence memory:// dans refs."
            ),
            "body_too_large": (
                "Le corps fait {size} octets UTF-8 ; la limite stricte est de {limit}. "
                "Solution : écris-le dans la mémoire et fais-y référence — mets le long "
                "contenu dans une note avec l'écriture des outils de mémoire, puis donne le "
                "permalien memory:// de cette note dans refs et garde un court résumé comme "
                "corps. Les messages pointent vers le savoir ; ils ne le portent pas."
            ),
            "ref_not_memory": (
                "L'entrée de refs {ref!r} n'est pas une référence memory://. Solution : écris-la "
                "sous la forme {scheme}<permalink> (p. ex. {scheme}projects/api-gateway) — refs "
                "adresse des notes d'une mémoire, ce n'est pas un champ de texte libre."
            ),
            "refs_too_long": (
                "Les références de refs font {size} caractères au total ; la limite est de "
                "{limit}. Solution : liste-les dans une note de la mémoire et fais référence "
                "à cette note — un message pointe vers quelques notes, il ne porte pas un "
                "catalogue."
            ),
            "ttl_not_positive": (
                "ttl_seconds doit être positif (reçu : {ttl}). Solution : laisse-le vide pour "
                "la valeur par défaut de {hours} h."
            ),
            "ttl_too_long": (
                "ttl_seconds vaut {ttl} ; le maximum est de {maximum} (7 jours). Solution : un "
                "message qui doit durer plus d'une semaine n'est pas un message — écris-le dans "
                "la mémoire et fais-y référence."
            ),
            "broadcast_no_capability": (
                "La requête de diffusion {query!r} ne nomme aucune capacité. Solution : écris "
                "'{prefix}review' pour joindre toutes les sessions étiquetées 'review'."
            ),
        },
        "it": {
            "subject_empty": (
                "L'oggetto è vuoto. Soluzione: dai al messaggio un oggetto di una riga: è ciò "
                "su cui un destinatario si basa prima di leggere altro."
            ),
            "subject_too_long": (
                "L'oggetto ha {size} caratteri; il limite è {limit}. Soluzione: accorcialo a "
                "una riga: i dettagli vanno nel corpo, e ciò che è lungo va nella memoria con "
                "un riferimento memory:// in refs."
            ),
            "body_too_large": (
                "Il corpo è di {size} byte UTF-8; il limite massimo è {limit}. Soluzione: "
                "scrivilo nella memoria e rimanda a esso: metti il contenuto lungo in una nota "
                "con la scrittura degli strumenti di memoria, poi passa il permalink memory:// "
                "di quella nota in refs e tieni nel corpo un breve riassunto. I messaggi "
                "indicano la conoscenza; non la trasportano."
            ),
            "ref_not_memory": (
                "La voce di refs {ref!r} non è un riferimento memory://. Soluzione: scrivila "
                "come {scheme}<permalink> (es. {scheme}projects/api-gateway): refs indirizza "
                "note di una memoria, non è un campo di testo libero."
            ),
            "refs_too_long": (
                "I riferimenti in refs sono {size} caratteri in tutto; il limite è {limit}. "
                "Soluzione: elencali in una nota della memoria e rimanda a quella nota: un "
                "messaggio indica poche note, non trasporta un catalogo."
            ),
            "ttl_not_positive": (
                "ttl_seconds deve essere positivo (ricevuto: {ttl}). Soluzione: lascialo "
                "vuoto per il valore predefinito di {hours} h."
            ),
            "ttl_too_long": (
                "ttl_seconds è {ttl}; il massimo è {maximum} (7 giorni). Soluzione: un "
                "messaggio che deve durare più di una settimana non è un messaggio: scrivilo "
                "nella memoria e rimanda a esso."
            ),
            "broadcast_no_capability": (
                "La richiesta dell'annuncio a tutti {query!r} non indica alcuna capacità. "
                "Soluzione: "
                "scrivi '{prefix}review' per raggiungere ogni sessione con il tag 'review'."
            ),
        },
    },
)


class MessengerError(Exception):
    """Raised for a bad messenger call.

    Turned into a ``ToolResult(is_error=True, ...)`` by the gateway layer
    and into a 400/404 by the REST mirror — never an uncaught exception
    (same convention as ``StashError``/``DirectoryError``). Every subclass
    below carries a message that names the fix, not just the fault.
    """


class BodyTooLargeError(MessengerError):
    """The body exceeded :data:`MAX_BODY_BYTES`. The SPEC's "loud error
    naming the fix: write it to memory and reference it"."""


class SubjectTooLongError(MessengerError):
    """The subject exceeded :data:`MAX_SUBJECT_CHARS`."""


class InvalidEnvelopeError(MessengerError):
    """The envelope is structurally wrong before anything is looked up: an
    empty subject, an empty ``to``, a ``refs`` entry that is not a
    ``memory://`` reference, a TTL over :data:`MAX_TTL_SECONDS`."""


class UnresolvableRefError(MessengerError):
    """A ``refs`` entry resolves in no vault the sender can read."""


class UnknownRecipientError(MessengerError):
    """No session is registered at the addressed handle (SPEC-403
    deliverable #3: "refuses a stale/unknown recipient with a plain-language
    error")."""


class StaleRecipientError(MessengerError):
    """The addressed session is past its heartbeat TTL — it may already be
    gone, so the message would rot in an inbox nobody reads."""


class BroadcastError(MessengerError):
    """A broadcast's directory query resolved to nothing, or to more than
    :data:`MAX_BROADCAST_RECIPIENTS` sessions."""


class EnvelopeNotFoundError(MessengerError):
    """No envelope with that id — never sent, or already expired away."""


class SessionAuthError(MessengerError):
    """The caller's handle and session secret do not match a registered
    session — an unknown handle, a wrong secret, or a handle that has aged
    out of the directory.

    The first half of SPEC-403 deliverable #4: *a scope alone must not read
    another session's inbox*. A token's scopes say what a client may do;
    only this credential (the SPEC-402 session secret, reused — never a
    second one) says which session it is.
    """


class NotYourEnvelopeError(MessengerError):
    """The caller is authenticated, but the envelope is not theirs — they
    are neither its sender nor its recipient. The other half of the inbox
    fence: knowing an envelope id is not a claim on it."""


# -- pure validation ----------------------------------------------------------


def check_subject(subject: str) -> str:
    """The subject, stripped — or an error naming the cap it broke."""
    text = subject.strip()
    if not text:
        raise InvalidEnvelopeError(_T("subject_empty"))
    if len(text) > MAX_SUBJECT_CHARS:
        raise SubjectTooLongError(_T("subject_too_long", size=len(text), limit=MAX_SUBJECT_CHARS))
    return text


def check_body(body: str) -> str:
    """The body — or the SPEC's loud, fix-naming error.

    The cap is measured in UTF-8 bytes (:data:`MAX_BODY_BYTES`), and the
    message says both numbers so a caller does not have to guess how far
    over it is.
    """
    size = len(body.encode("utf-8"))
    if size > MAX_BODY_BYTES:
        raise BodyTooLargeError(_T("body_too_large", size=size, limit=MAX_BODY_BYTES))
    return body


def check_refs(refs: list[str] | None) -> list[str]:
    """The refs list, whitespace-trimmed, every entry scheme-qualified, and
    no longer together than :data:`MAX_REFS_CHARS`."""
    cleaned: list[str] = []
    for ref in refs or []:
        text = ref.strip()
        if not text:
            continue
        if not text.lower().startswith(MEMORY_SCHEME):
            raise InvalidEnvelopeError(_T("ref_not_memory", ref=ref, scheme=MEMORY_SCHEME))
        # Issue #396: the test above is case-insensitive; the resolver is
        # not, so `MEMORY://x` is normalised to the scheme it will look up.
        cleaned.append(MEMORY_SCHEME + text[len(MEMORY_SCHEME) :])
    size = sum(len(ref) for ref in cleaned)
    if size > MAX_REFS_CHARS:
        raise InvalidEnvelopeError(_T("refs_too_long", size=size, limit=MAX_REFS_CHARS))
    return cleaned


def check_ttl(ttl_seconds: float | None) -> float:
    """The TTL to apply: the default when unset, or an error over the cap."""
    if ttl_seconds is None:
        return DEFAULT_TTL_SECONDS
    if ttl_seconds <= 0:
        raise InvalidEnvelopeError(
            _T(
                "ttl_not_positive",
                ttl=ttl_seconds,
                hours=f"{DEFAULT_TTL_SECONDS / 3600:.0f}",
            )
        )
    if ttl_seconds > MAX_TTL_SECONDS:
        raise InvalidEnvelopeError(
            _T("ttl_too_long", ttl=f"{ttl_seconds:.0f}", maximum=f"{MAX_TTL_SECONDS:.0f}")
        )
    return float(ttl_seconds)


def broadcast_query(to: str) -> tuple[str | None, str | None]:
    """A broadcast's ``to`` as ``(scope_contains, capability)``.

    The grammar is deliberately tiny, and documented on the tool itself:

    * ``"*"`` — every live session (both filters ``None``).
    * ``"capability:<tag>"`` — sessions carrying that capability tag.
    * anything else — a case-insensitive substring of a session's
      self-reported ``scope`` ("who is working on repo X", MASTERPLAN §5.4).

    Nothing richer, on purpose: a query language here would be a second
    addressing system next to the directory's own
    (:meth:`palaia_hub.directory.service.DirectoryService.query`), and the
    directory is the one place discovery is supposed to live.
    """
    text = to.strip()
    if text == EVERYONE_QUERY:
        return None, None
    if text.lower().startswith(CAPABILITY_QUERY_PREFIX):
        tag = text[len(CAPABILITY_QUERY_PREFIX) :].strip()
        if not tag:
            raise InvalidEnvelopeError(
                _T("broadcast_no_capability", query=to, prefix=CAPABILITY_QUERY_PREFIX)
            )
        return None, tag
    return text, None


def session_choice(to: str, sessions: Sequence[SessionRecord]) -> tuple[bool, str | None]:
    """The one open session a rule's ``to`` means right now (issue #1390).

    * ``"app:<name>"``: a session of that AI app, by the ``platform`` it
      reported (its ``agent_kind`` when it reported none).
    * ``"project:<words>"``: a session whose ``scope`` holds these words.

    Returns ``(is_choice, handle)``. ``is_choice`` is ``False`` for any other
    ``to`` (a handle). Of several open sessions the one heard from last gets
    the message, a working one before an idle one; ``handle`` is ``None`` when
    none is open. palaia's own agents are not AI apps: a rule names an agent
    itself, and its purpose may hold any project's name.
    """
    text = to.strip()
    sessions = [s for s in sessions if s.platform != OWN_AGENT_PLATFORM]
    if text.lower().startswith(APP_PREFIX):
        wanted = text[len(APP_PREFIX) :].strip().casefold()
        matching = [s for s in sessions if (s.platform or s.agent_kind).casefold() == wanted]
    elif text.lower().startswith(PROJECT_PREFIX):
        wanted = text[len(PROJECT_PREFIX) :].strip().casefold()
        matching = [s for s in sessions if wanted in s.scope.casefold()]
    else:
        return False, None
    if not wanted:
        return True, None
    alive = [s for s in matching if s.status != "stale"]
    best = max(alive, key=lambda s: (s.status == "active", s.last_seen_at), default=None)
    return True, None if best is None else best.handle


class RefValidator(Protocol):
    """What the messenger needs of a vault index: "do these refs resolve?".

    A protocol rather than a concrete dependency so
    :mod:`palaia_hub.messenger.service` never imports the recall/index
    stack — the real implementation
    (:class:`palaia_hub.messenger.refs.VaultRefValidator`) does, and a test
    can pass a two-line fake.
    """

    def unresolvable(
        self, refs: list[str], *, readable_vaults: frozenset[str] | None = None
    ) -> list[str]:
        """The subset of ``refs`` that resolves in none of the vaults named
        by ``readable_vaults`` (``None`` — every vault this validator
        knows)."""
        ...


__all__ = [
    "APP_PREFIX",
    "PROJECT_PREFIX",
    "session_choice",
    "CAPABILITY_QUERY_PREFIX",
    "DEFAULT_TTL_SECONDS",
    "EVERYONE_QUERY",
    "MAX_BODY_BYTES",
    "MAX_BROADCAST_RECIPIENTS",
    "MAX_REFS_CHARS",
    "MAX_SUBJECT_CHARS",
    "MAX_TTL_SECONDS",
    "MEMORY_SCHEME",
    "OWNER_HANDLE",
    "AckResult",
    "BodyTooLargeError",
    "BroadcastError",
    "CheckResult",
    "DeliveryState",
    "EndConversationResult",
    "Envelope",
    "EnvelopeDetailResult",
    "EnvelopeMetadata",
    "EnvelopeNotFoundError",
    "FlowsResult",
    "InboxItem",
    "InvalidEnvelopeError",
    "MessageType",
    "MessengerError",
    "NotYourEnvelopeError",
    "RefValidator",
    "SendResult",
    "SessionAuthError",
    "StaleRecipientError",
    "SubjectTooLongError",
    "ThreadMetadataResult",
    "ThreadResult",
    "UnknownRecipientError",
    "UnresolvableRefError",
    "Urgency",
    "broadcast_query",
    "check_body",
    "check_refs",
    "check_subject",
    "check_ttl",
]
