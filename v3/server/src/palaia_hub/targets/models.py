"""Agent targets: the outside agents and services palaia can hand work to
(issue #1103).

palaia is a hub for AI tools. Wherever it hands something to an agent (an
automation's *Then*, a Telegram rule's destination), the owner picks the
connection that fits from every one that is technically possible. The
built-in ones (a palaia agent, the messenger, a vault's inbox, a Claude Code
session through palaia-channel) need no configuration of their own. The ones
in this module reach a service outside palaia and need an address and a
credential, so they are configured once, under a name, and every automation
and Telegram rule that uses one names it.

**One record per target, one class per kind.** :data:`TargetConfig` is a
discriminated union over ``kind``. A new way of reaching an agent (MCP
Events, the OpenAI Agents or Responses API, Gemini Interactions, xAI, a CLI
on a device, an ACP adapter) is a new model here plus an adapter registered
in :mod:`palaia_hub.targets.adapters`; nothing that *uses* a target changes,
because automations and Telegram rules only ever hold a target's name.

**No credential ever appears here.** A target names the secrets that hold
its token or key (``*_secret`` fields, :class:`HeaderSpec.secret`); the hub
reads them from the encrypted secret store for one call and never writes
them anywhere else. ``targets.yaml`` is plain text and carries names only.
A header that conventionally carries a credential (``Authorization``,
``X-Api-Key``, ...) is refused with a plain value for the same reason.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
from collections.abc import Iterator
from contextvars import ContextVar
from typing import Annotated, Literal
from urllib.parse import unquote_plus, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..i18n import define_messages


class TargetConfigError(ValueError):
    """A target that cannot be saved, said in a sentence of palaia's own.

    The sentence never quotes what was sent: a token pasted into the wrong
    field (a routine id, a plain header value, an address) must not come
    back in the refusal, which goes into REST answers, the admin journal and
    the ``admin.action`` event. :mod:`palaia_hub.targets.routes` passes only
    these sentences on; any other validation error is answered without
    detail (:mod:`palaia_hub.security.quiet_validation`).
    """


#: A target's name: what automations and Telegram rules refer to it by.
#: Checked with ``fullmatch``: ``$`` alone would also accept a trailing
#: newline.
NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")

#: Names the REST surface uses below ``/api/targets/`` for itself
#: (``GET /api/targets/kinds``): a target with one could not be read by name.
RESERVED_NAMES = frozenset({"kinds"})

#: An HTTP header name (RFC 9110 token characters). Checked with
#: ``fullmatch``: ``$`` alone would also accept a trailing newline.
_HEADER_NAME_RE = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,128}")

#: Control characters a header part must not hold (RFC 9110 field values
#: allow a tab, nothing else below space, and no DEL): a line break would end
#: the header and start another.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0a-\x1f\x7f]")

#: Headers whose value is a credential by convention: they take their value
#: from the secret store only, never from ``targets.yaml``.
CREDENTIAL_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "x-api-key",
        "api-key",
        "cookie",
        "x-auth-token",
        "private-token",
    }
)

#: Headers palaia sets itself on every call; a target cannot override them.
RESERVED_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "content-type",
        "transfer-encoding",
        "connection",
        "idempotency-key",
    }
)

#: Query parameters whose value is a credential by convention: an address
#: carrying one belongs in the secret store (``url_secret``), not in plain
#: ``targets.yaml``.
CREDENTIAL_QUERY_PARAMS = frozenset(
    {
        "token",
        "access_token",
        "auth_token",
        "api_key",
        "apikey",
        "api-key",
        "key",
        "secret",
        "client_secret",
        "password",
        "passwd",
        "pwd",
        "auth",
        "signature",
        "sig",
    }
)


def _raw_url_parts(url: str) -> tuple[str, str]:
    """``url``'s authority and query, split by text alone: the same parts
    :func:`urllib.parse.urlsplit` finds for an address it accepts, also for
    one it raises on (an unbalanced IPv6 bracket), so no address escapes the
    credential check by not parsing."""
    base = url.partition("#")[0]
    rest = base.partition("://")[2] if "://" in base else base
    netloc = re.split(r"[/?]", rest, maxsplit=1)[0]
    return netloc, base.partition("?")[2]


#: What separates query parameters: ``&``, and ``;``, which some services
#: still read as one.
_QUERY_SEPARATOR_RE = re.compile(r"([&;])")


def _credential_param(piece: str) -> bool:
    return unquote_plus(piece.partition("=")[0]).strip().lower() in CREDENTIAL_QUERY_PARAMS


def url_holds_credential(url: str) -> bool:
    """Whether ``url`` carries a credential by its form: user info
    (``user:pass@host``) or a query parameter named like a token. Decided
    on the text, so an address that does not parse still answers."""
    netloc, query = _raw_url_parts(url)
    if "@" in netloc:
        return True
    return any(_credential_param(piece) for piece in _QUERY_SEPARATOR_RE.split(query))


#: An authority palaia accepts in a plain address: a host name or address,
#: or one bracketed IPv6 address, and an optional port. No user info, no
#: second bracket, no percent sign, backslash or space.
_CLEAN_NETLOC_RE = re.compile(r"(?:\[[0-9A-Fa-f:.]+\]|[^\[\]@:/?#\\%\s]+)(?::[0-9]{1,5})?")

#: Characters no clean address holds anywhere: white space, a backslash
#: (read as ``/`` by some clients, not by others), control characters.
_UNCLEAN_URL_RE = re.compile(r"[\s\\\x00-\x1f\x7f]")


def url_parses_cleanly(url: str) -> bool:
    """Whether ``url`` is an ``http``/``https`` address every reader splits
    the same way: it parses, its port is a number in range, its authority
    is a plain host (:data:`_CLEAN_NETLOC_RE`) and it holds nothing odd
    (:data:`_UNCLEAN_URL_RE`). Only such an address is saved as a plain
    address or shown (:func:`without_credentials`)."""
    if _UNCLEAN_URL_RE.search(url):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port
    except ValueError:
        return False
    return (
        parts.scheme.lower() in ("http", "https")
        and bool(host)
        and _CLEAN_NETLOC_RE.fullmatch(parts.netloc) is not None
    )


def _header_name_is_valid(name: str) -> bool:
    """Whether ``name`` can name a header palaia sends: a clean token, and
    not :data:`HIDDEN`, which would be one by its characters."""
    return name != HIDDEN and _HEADER_NAME_RE.fullmatch(name) is not None


def header_is_credential(name: str) -> bool:
    """Whether a header named ``name`` is treated as carrying a credential
    when shown: a credential header by convention, case-folded, and any
    name that is not a clean token (``"Authorization "``, ``"X-Key:"``),
    whatever it reads like."""
    if not _header_name_is_valid(name):
        return True
    return name.lower() in CREDENTIAL_HEADERS


#: What stands in for a credential a target holds where it does not belong
#: (:func:`without_credentials`), and for a whole address that does not
#: parse cleanly. Never a valid address, header value or name to save.
HIDDEN = "***"


def _url_view(url: str) -> str:
    """``url`` as shown: :data:`HIDDEN` for an address that does not parse
    cleanly (it could hold a credential anywhere); otherwise the address
    with the values of its credential query parameters replaced by
    :data:`HIDDEN`. Still a credential by its form, so it can never be saved
    as a plain address."""
    if not url_parses_cleanly(url):
        return HIDDEN
    if not url_holds_credential(url):
        return url
    parts = urlsplit(url)
    pieces = [
        f"{piece.partition('=')[0]}={HIDDEN}" if _credential_param(piece) else piece
        for piece in _QUERY_SEPARATOR_RE.split(parts.query)
    ]
    return urlunsplit(parts._replace(query="".join(pieces)))


#: How many calls a target accepts per hour unless its owner says otherwise.
DEFAULT_CALLS_PER_HOUR = 20

#: The most any one target or rule may be set to.
MAX_CALLS_PER_HOUR = 1000

#: Claude Code routine ids (``trig_...``), Managed Agents ids, ChatGPT
#: workspace agent API trigger ids (``agtch_...``).
_ROUTINE_ID_RE = re.compile(r"^trig_[A-Za-z0-9]{1,64}$")
_ROUTINE_URL_RE = re.compile(r"/v1/claude_code/routines/(trig_[A-Za-z0-9]{1,64})/fire/?$")
_AGENT_ID_RE = re.compile(r"^agent_[A-Za-z0-9]{1,64}$")
_ENV_ID_RE = re.compile(r"^env_[A-Za-z0-9]{1,64}$")
_SESSION_ID_RE = re.compile(r"^sesn_[A-Za-z0-9]{1,64}$")
_WORKSPACE_TRIGGER_RE = re.compile(r"^agtch_[A-Za-z0-9]{1,64}$")
_WORKSPACE_URL_RE = re.compile(r"/v1/workspace_agents/(agtch_[A-Za-z0-9]{1,64})/trigger/?$")
_CONVERSATION_KEY_RE = re.compile(r"^[A-Za-z0-9._:/@-]{1,200}$")

_T = define_messages(
    "targets_models",
    {
        "en": {
            "bad_name": (
                "this name cannot be used. Fix: use 1-64 lowercase letters, digits, "
                "'_' or '-', starting with a letter or digit."
            ),
            "reserved_name": "the name {name!r} is reserved by palaia. Fix: pick another name.",
            "bad_header_name": (
                "a header name is not valid. Fix: use letters, digits and '-', without spaces or "
                "':'."
            ),
            "header_control": (
                "a header's value or prefix holds a line break or another control character. "
                "Fix: remove it."
            ),
            "content_type_control": (
                "the content type holds a line break or another control character. Fix: remove it."
            ),
            "header_value_or_secret": (
                "each header needs either a value or the name of a stored secret, not both."
            ),
            "header_needs_secret": (
                "header {name!r} carries a credential, so its value must come from the secret "
                "store. Fix: store the value as a secret and name that secret here."
            ),
            "header_reserved": "palaia sets the header {name!r} itself; remove it here.",
            "header_hidden": (
                "a header's prefix is '***', which only stands in for one palaia does not show. "
                "Fix: enter the prefix again, or leave it empty."
            ),
            "prefix_needs_secret": "a prefix is only used together with a secret.",
            "url_or_secret": (
                "an HTTP target needs either an address or the name of a secret that holds the "
                "address, not both."
            ),
            "bad_url": ("the address is not usable. Fix: use a full http:// or https:// address."),
            "url_credential": (
                "the address carries a user name, a password or a token, and a plain address is "
                "stored and shown as it is. Fix: store the whole address as a secret and name "
                "that secret as the address secret (url_secret) instead."
            ),
            "get_no_body": "a GET call sends no body; leave the body empty or pick POST.",
            "bad_routine": (
                "that is not a routine id. Fix: paste the routine's id (trig_...) or its "
                "full fire address from the routine's API trigger."
            ),
            "bad_agent_id": "the agent id is not a Managed Agents agent id (agent_...).",
            "bad_env_id": "the environment id is not a Managed Agents environment id (env_...).",
            "bad_session_id": "the session id is not a Managed Agents session id (sesn_...).",
            "fixed_needs_session": (
                "'one fixed session' needs the session id (sesn_...) to send to."
            ),
            "session_only_fixed": "a session id is only used with 'one fixed session'.",
            "bad_workspace_trigger": (
                "that is not a workspace agent API trigger id. Fix: paste the trigger id "
                "(agtch_...) or the full trigger address from the agent's API channel."
            ),
            "bad_conversation_key": (
                "this conversation key cannot be used. Fix: use up to 200 letters, "
                "digits or . _ : / @ -."
            ),
            "fixed_needs_key": "'one fixed conversation' needs the conversation key to use.",
            "key_only_fixed": "a conversation key is only used with 'one fixed conversation'.",
            "secret_name_empty": "the name of the secret cannot be empty.",
            "body_needs_encoding": (
                "palaia can fill the body's placeholders only for JSON, form "
                "(application/x-www-form-urlencoded), XML or plain text. Fix: pick one of "
                "these content types, or use a body without placeholders."
            ),
        },
        "de": {
            "bad_name": (
                "Dieser Name geht nicht. Lösung: 1–64 Kleinbuchstaben, Ziffern, '_' oder "
                "'-', beginnend mit einem Buchstaben oder einer Ziffer."
            ),
            "reserved_name": (
                "Den Namen {name!r} verwendet palaia selbst. Lösung: Wähl einen anderen Namen."
            ),
            "bad_header_name": (
                "Ein Header-Name ist ungültig. Lösung: Nur Buchstaben, Ziffern und '-', ohne "
                "Leerzeichen und ':'."
            ),
            "header_control": (
                "Der Wert oder das Präfix eines Headers enthält einen Zeilenumbruch oder ein "
                "anderes Steuerzeichen. Lösung: Entferne es."
            ),
            "content_type_control": (
                "Der Inhaltstyp enthält einen Zeilenumbruch oder ein anderes Steuerzeichen. "
                "Lösung: Entferne es."
            ),
            "header_value_or_secret": (
                "Jeder Header braucht entweder einen Wert oder den Namen eines "
                "gespeicherten Geheimnisses, nicht beides."
            ),
            "header_needs_secret": (
                "Der Header {name!r} trägt Zugangsdaten, darum muss sein Wert aus dem "
                "Geheimnisspeicher kommen. Lösung: Speicher den Wert als Geheimnis und nenn "
                "hier dessen Namen."
            ),
            "header_reserved": "Den Header {name!r} setzt palaia selbst; nimm ihn hier heraus.",
            "header_hidden": (
                "Das Präfix eines Headers ist '***'; das steht nur für ein Präfix, das palaia "
                "nicht zeigt. Lösung: Gib das Präfix neu ein oder lass es leer."
            ),
            "prefix_needs_secret": "Ein Präfix gilt nur zusammen mit einem Geheimnis.",
            "url_or_secret": (
                "Ein HTTP-Ziel braucht entweder eine Adresse oder den Namen eines Geheimnisses, "
                "das die Adresse enthält, nicht beides."
            ),
            "bad_url": (
                "Die Adresse ist nicht verwendbar. Lösung: Gib eine vollständige "
                "http://- oder https://-Adresse an."
            ),
            "url_credential": (
                "Die Adresse enthält einen Benutzernamen, ein Passwort oder einen Token, und eine "
                "einfache Adresse wird so gespeichert und angezeigt, wie sie ist. Lösung: "
                "Speicher die ganze Adresse als Geheimnis und nenn stattdessen dieses Geheimnis "
                "als Adress-Geheimnis (url_secret)."
            ),
            "get_no_body": (
                "Ein GET-Aufruf sendet keinen Inhalt; lass den Inhalt leer oder wähl POST."
            ),
            "bad_routine": (
                "Das ist keine Routinen-ID. Lösung: Füg die ID der Routine (trig_...) "
                "oder ihre vollständige Fire-Adresse aus dem API-Trigger der Routine ein."
            ),
            "bad_agent_id": "Die Agent-ID ist keine Agent-ID von Managed Agents (agent_...).",
            "bad_env_id": "Die Umgebungs-ID ist keine Umgebungs-ID von Managed Agents (env_...).",
            "bad_session_id": (
                "Die Sitzungs-ID ist keine Sitzungs-ID von Managed Agents (sesn_...)."
            ),
            "fixed_needs_session": (
                "„Eine feste Sitzung“ braucht die Sitzungs-ID (sesn_...), an die gesendet wird."
            ),
            "session_only_fixed": "Eine Sitzungs-ID gilt nur bei „Eine feste Sitzung“.",
            "bad_workspace_trigger": (
                "Das ist keine API-Trigger-ID eines Workspace-Agenten. Lösung: Füg die "
                "Trigger-ID (agtch_...) oder die vollständige Trigger-Adresse aus dem "
                "API-Kanal des Agenten ein."
            ),
            "bad_conversation_key": (
                "Dieser Gesprächsschlüssel geht nicht. Lösung: Bis zu 200 Buchstaben, "
                "Ziffern oder . _ : / @ -."
            ),
            "fixed_needs_key": "„Ein festes Gespräch“ braucht den Gesprächsschlüssel.",
            "key_only_fixed": "Ein Gesprächsschlüssel gilt nur bei „Ein festes Gespräch“.",
            "secret_name_empty": "Der Name des Geheimnisses darf nicht leer sein.",
            "body_needs_encoding": (
                "palaia kann die Platzhalter im Inhalt nur für JSON, Formular "
                "(application/x-www-form-urlencoded), XML oder reinen Text füllen. Lösung: "
                "Wähl einen dieser Inhaltstypen oder einen Inhalt ohne Platzhalter."
            ),
        },
        "es": {
            "bad_name": (
                "Este nombre no sirve. Solución: usa de 1 a 64 minúsculas, dígitos, '_' "
                "o '-', empezando por una letra o un dígito."
            ),
            "reserved_name": ("El nombre {name!r} lo reserva palaia. Solución: elige otro nombre."),
            "bad_header_name": (
                "Un nombre de cabecera no es válido. Solución: usa letras, dígitos y '-', sin "
                "espacios ni ':'."
            ),
            "header_control": (
                "El valor o el prefijo de una cabecera contiene un salto de línea u otro carácter "
                "de control. Solución: quítalo."
            ),
            "content_type_control": (
                "El tipo de contenido contiene un salto de línea u otro carácter de control. "
                "Solución: quítalo."
            ),
            "header_value_or_secret": (
                "Cada cabecera necesita un valor o el nombre de un secreto guardado, no ambos."
            ),
            "header_needs_secret": (
                "La cabecera {name!r} lleva credenciales, así que su valor debe venir del "
                "almacén de secretos. Solución: guarda el valor como secreto y pon aquí su "
                "nombre."
            ),
            "header_reserved": "palaia pone la cabecera {name!r} por sí mismo; quítala de aquí.",
            "header_hidden": (
                "El prefijo de una cabecera es '***', que solo sustituye a uno que palaia no "
                "muestra. Solución: escribe el prefijo de nuevo o déjalo vacío."
            ),
            "prefix_needs_secret": "Un prefijo solo se usa junto con un secreto.",
            "url_or_secret": (
                "Un destino HTTP necesita una dirección o el nombre de un secreto que contenga "
                "la dirección, no ambos."
            ),
            "bad_url": (
                "La dirección no es utilizable. Solución: usa una dirección completa "
                "http:// o https://."
            ),
            "url_credential": (
                "La dirección lleva un nombre de usuario, una contraseña o un token, y una "
                "dirección simple se guarda y se muestra tal cual. Solución: guarda la dirección "
                "completa como secreto y pon ese secreto como secreto de la dirección "
                "(url_secret)."
            ),
            "get_no_body": "Una llamada GET no envía cuerpo; deja el cuerpo vacío o elige POST.",
            "bad_routine": (
                "Eso no es un id de rutina. Solución: pega el id de la rutina (trig_...) "
                "o su dirección fire completa del disparador de API de la rutina."
            ),
            "bad_agent_id": "El id de agente no es un id de agente de Managed Agents (agent_...).",
            "bad_env_id": "El id de entorno no es un id de entorno de Managed Agents (env_...).",
            "bad_session_id": "El id de sesión no es un id de sesión de Managed Agents (sesn_...).",
            "fixed_needs_session": (
                "«Una sesión fija» necesita el id de sesión (sesn_...) al que enviar."
            ),
            "session_only_fixed": "Un id de sesión solo se usa con «Una sesión fija».",
            "bad_workspace_trigger": (
                "Eso no es un id de disparador de API de un agente de espacio de trabajo. "
                "Solución: pega el id del disparador (agtch_...) o la dirección completa del "
                "canal de API del agente."
            ),
            "bad_conversation_key": (
                "Esta clave de conversación no sirve. Solución: usa hasta 200 letras, "
                "dígitos o . _ : / @ -."
            ),
            "fixed_needs_key": "«Una conversación fija» necesita la clave de conversación.",
            "key_only_fixed": "Una clave de conversación solo se usa con «Una conversación fija».",
            "secret_name_empty": "El nombre del secreto no puede estar vacío.",
            "body_needs_encoding": (
                "palaia solo puede rellenar los marcadores del cuerpo para JSON, formulario "
                "(application/x-www-form-urlencoded), XML o texto plano. Solución: elige uno "
                "de estos tipos de contenido o usa un cuerpo sin marcadores."
            ),
        },
        "fr": {
            "bad_name": (
                "Ce nom ne convient pas. Solution : 1 à 64 minuscules, chiffres, '_' "
                "ou '-', en commençant par une lettre ou un chiffre."
            ),
            "reserved_name": (
                "Le nom {name!r} est réservé par palaia. Solution : choisis un autre nom."
            ),
            "bad_header_name": (
                "Un nom d'en-tête n'est pas valide. Solution : lettres, chiffres et '-' seulement,"
                " sans espace ni ':'."
            ),
            "header_control": (
                "La valeur ou le préfixe d'un en-tête contient un saut de ligne ou un autre "
                "caractère de contrôle. Solution : retire-le."
            ),
            "content_type_control": (
                "Le type de contenu contient un saut de ligne ou un autre caractère de contrôle. "
                "Solution : retire-le."
            ),
            "header_value_or_secret": (
                "Chaque en-tête a besoin d'une valeur ou du nom d'un secret enregistré, "
                "pas des deux."
            ),
            "header_needs_secret": (
                "L'en-tête {name!r} transporte des identifiants, sa valeur doit donc venir du "
                "stock de secrets. Solution : enregistre la valeur comme secret et indique ici "
                "son nom."
            ),
            "header_reserved": "palaia pose l'en-tête {name!r} lui-même ; retire-le d'ici.",
            "header_hidden": (
                "Le préfixe d'un en-tête est '***', qui remplace seulement un préfixe que palaia "
                "ne montre pas. Solution : saisis à nouveau le préfixe ou laisse-le vide."
            ),
            "prefix_needs_secret": "Un préfixe ne sert qu'avec un secret.",
            "url_or_secret": (
                "Une cible HTTP a besoin d'une adresse ou du nom d'un secret qui contient "
                "l'adresse, pas des deux."
            ),
            "bad_url": (
                "L'adresse n'est pas utilisable. Solution : utilise une adresse "
                "complète http:// ou https://."
            ),
            "url_credential": (
                "L'adresse contient un nom d'utilisateur, un mot de passe ou un jeton, et une "
                "adresse simple est enregistrée et affichée telle quelle. Solution : enregistre "
                "l'adresse entière comme secret et indique plutôt ce secret comme secret de "
                "l'adresse (url_secret)."
            ),
            "get_no_body": (
                "Un appel GET n'envoie pas de contenu ; laisse le contenu vide ou choisis POST."
            ),
            "bad_routine": (
                "Ce n'est pas un identifiant de routine. Solution : colle l'identifiant "
                "de la routine (trig_...) ou son adresse fire complète, depuis le déclencheur "
                "API de la routine."
            ),
            "bad_agent_id": (
                "L'identifiant d'agent n'est pas un identifiant d'agent Managed Agents (agent_...)."
            ),
            "bad_env_id": (
                "L'identifiant d'environnement n'est pas un identifiant Managed Agents (env_...)."
            ),
            "bad_session_id": (
                "L'identifiant de session n'est pas un identifiant Managed Agents (sesn_...)."
            ),
            "fixed_needs_session": (
                "« Une session fixe » a besoin de l'identifiant de session (sesn_...) visé."
            ),
            "session_only_fixed": "Un identifiant de session ne sert qu'avec « Une session fixe ».",
            "bad_workspace_trigger": (
                "Ce n'est pas un identifiant de déclencheur API d'agent d'espace de "
                "travail. Solution : colle l'identifiant (agtch_...) ou l'adresse complète du "
                "canal API de l'agent."
            ),
            "bad_conversation_key": (
                "Cette clé de conversation ne convient pas. Solution : jusqu'à 200 "
                "lettres, chiffres ou . _ : / @ -."
            ),
            "fixed_needs_key": "« Une conversation fixe » a besoin de la clé de conversation.",
            "key_only_fixed": (
                "Une clé de conversation ne sert qu'avec « Une conversation fixe »."
            ),
            "secret_name_empty": "Le nom du secret ne peut pas être vide.",
            "body_needs_encoding": (
                "palaia ne peut remplir les espaces réservés du corps que pour JSON, un "
                "formulaire (application/x-www-form-urlencoded), XML ou du texte brut. "
                "Solution : choisis l'un de ces types de contenu, ou un corps sans espace "
                "réservé."
            ),
        },
        "it": {
            "bad_name": (
                "Questo nome non va bene. Soluzione: usa da 1 a 64 lettere minuscole, "
                "cifre, '_' o '-', iniziando con una lettera o una cifra."
            ),
            "reserved_name": (
                "Il nome {name!r} è riservato a palaia. Soluzione: scegli un altro nome."
            ),
            "bad_header_name": (
                "Un nome di intestazione non è valido. Soluzione: usa lettere, cifre e '-', senza "
                "spazi né ':'."
            ),
            "header_control": (
                "Il valore o il prefisso di un'intestazione contiene un a capo o un altro "
                "carattere di controllo. Soluzione: toglilo."
            ),
            "content_type_control": (
                "Il tipo di contenuto contiene un a capo o un altro carattere di controllo. "
                "Soluzione: toglilo."
            ),
            "header_value_or_secret": (
                "Ogni intestazione ha bisogno di un valore o del nome di un segreto "
                "salvato, non di entrambi."
            ),
            "header_needs_secret": (
                "L'intestazione {name!r} contiene credenziali, quindi il suo valore deve venire "
                "dall'archivio dei segreti. Soluzione: salva il valore come segreto e indica "
                "qui il suo nome."
            ),
            "header_reserved": "palaia imposta l'intestazione {name!r} da sé; toglila da qui.",
            "header_hidden": (
                "Il prefisso di un'intestazione è '***', che sta solo per uno che palaia non "
                "mostra. Soluzione: inserisci di nuovo il prefisso o lascialo vuoto."
            ),
            "prefix_needs_secret": "Un prefisso si usa solo insieme a un segreto.",
            "url_or_secret": (
                "Una destinazione HTTP ha bisogno di un indirizzo o del nome di un segreto che "
                "contiene l'indirizzo, non di entrambi."
            ),
            "bad_url": (
                "L'indirizzo non è utilizzabile. Soluzione: usa un indirizzo completo "
                "http:// o https://."
            ),
            "url_credential": (
                "L'indirizzo contiene un nome utente, una password o un token, e un indirizzo "
                "semplice viene salvato e mostrato così com'è. Soluzione: salva l'intero "
                "indirizzo come segreto e indica invece quel segreto come segreto dell'indirizzo "
                "(url_secret)."
            ),
            "get_no_body": (
                "Una chiamata GET non invia contenuto; lascia vuoto il contenuto o scegli POST."
            ),
            "bad_routine": (
                "Questo non è un id di routine. Soluzione: incolla l'id della routine "
                "(trig_...) o il suo indirizzo fire completo dal trigger API della routine."
            ),
            "bad_agent_id": "L'id dell'agente non è un id di agente Managed Agents (agent_...).",
            "bad_env_id": "L'id dell'ambiente non è un id di ambiente Managed Agents (env_...).",
            "bad_session_id": (
                "L'id della sessione non è un id di sessione Managed Agents (sesn_...)."
            ),
            "fixed_needs_session": (
                "«Una sessione fissa» ha bisogno dell'id della sessione (sesn_...) a cui inviare."
            ),
            "session_only_fixed": "Un id di sessione si usa solo con «Una sessione fissa».",
            "bad_workspace_trigger": (
                "Questo non è un id di trigger API di un agente del workspace. Soluzione: "
                "incolla l'id del trigger (agtch_...) o l'indirizzo completo del canale API "
                "dell'agente."
            ),
            "bad_conversation_key": (
                "Questa chiave di conversazione non va bene. Soluzione: fino a 200 "
                "lettere, cifre o . _ : / @ -."
            ),
            "fixed_needs_key": (
                "«Una conversazione fissa» ha bisogno della chiave di conversazione."
            ),
            "key_only_fixed": (
                "Una chiave di conversazione si usa solo con «Una conversazione fissa»."
            ),
            "secret_name_empty": "Il nome del segreto non può essere vuoto.",
            "body_needs_encoding": (
                "palaia può riempire i segnaposto del corpo solo per JSON, modulo "
                "(application/x-www-form-urlencoded), XML o testo semplice. Soluzione: scegli "
                "uno di questi tipi di contenuto o un corpo senza segnaposto."
            ),
        },
    },
)


#: While :func:`collecting_problems` runs: the refusals collected instead of
#: raised. ``None`` otherwise, and every refusal raises.
_PROBLEMS: ContextVar[list[str] | None] = ContextVar("target_problems", default=None)


def _refuse(key: str, **fields: object) -> None:
    """Refuse a target with the sentence ``key``: raise
    :class:`TargetConfigError`, or, while :func:`collecting_problems` runs,
    note the sentence and let validation go on."""
    message = _T(key, **fields)
    problems = _PROBLEMS.get()
    if problems is None:
        raise TargetConfigError(message)
    if message not in problems:
        problems.append(message)


@contextlib.contextmanager
def collecting_problems() -> Iterator[list[str]]:
    """Validate leniently inside the block: a record whose fields have the
    right shape but break a rule (a body type palaia cannot fill, a header
    an earlier build accepted) is built anyway, and the sentences saying
    what is wrong are collected in the list this yields (issue #1196).
    Only :class:`palaia_hub.targets.store.TargetStore` uses this, to load
    such a record switched off instead of refusing to start; a record that
    is wrong in shape still fails."""
    problems: list[str] = []
    token = _PROBLEMS.set(problems)
    try:
        yield problems
    finally:
        _PROBLEMS.reset(token)


def check_name(name: str) -> str:
    """``name`` if it can name a target; :class:`ValueError` otherwise."""
    if not NAME_RE.fullmatch(name):
        _refuse("bad_name")
    if name in RESERVED_NAMES:
        _refuse("reserved_name", name=name)
    return name


def _secret_name(value: str) -> str:
    text = value.strip()
    if not text:
        _refuse("secret_name_empty")
    return text


class HeaderSpec(BaseModel):
    """One header an HTTP target sends: a plain value, or a stored secret.

    ``prefix`` goes in front of the secret's value (``"Bearer "``), so a
    token is stored as the token alone and the scheme stays visible here.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    value: str | None = None
    secret: str | None = None
    prefix: str = ""

    @model_validator(mode="after")
    def _check(self) -> HeaderSpec:
        if not _header_name_is_valid(self.name):
            _refuse("bad_header_name")
        if self.prefix == HIDDEN:
            _refuse("header_hidden")
        if _CONTROL_RE.search(self.value or "") or _CONTROL_RE.search(self.prefix):
            _refuse("header_control")
        lowered = self.name.lower()
        if lowered in RESERVED_HEADERS:
            _refuse("header_reserved", name=self.name)
        if (self.value is None) == (self.secret is None):
            _refuse("header_value_or_secret")
        if self.secret is not None:
            self.secret = _secret_name(self.secret)
        elif lowered in CREDENTIAL_HEADERS:
            _refuse("header_needs_secret", name=self.name)
        if self.prefix and self.secret is None:
            _refuse("prefix_needs_secret")
        return self


class _TargetBase(BaseModel):
    """What every target has, whatever its kind."""

    model_config = ConfigDict(extra="forbid")

    #: The key automations and Telegram rules refer to this target by.
    name: str
    #: What the dashboard shows. ``None`` shows the name.
    label: str | None = None
    #: Switch the target off without deleting it; a call is then refused.
    enabled: bool = True
    #: The most calls this target accepts per hour, from every rule together.
    max_calls_per_hour: int = Field(DEFAULT_CALLS_PER_HOUR, ge=1, le=MAX_CALLS_PER_HOUR)
    created_at: str = ""
    updated_at: str = ""

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        return check_name(value)

    def secret_names(self) -> set[str]:
        """Every secret this target reads. Overridden per kind."""
        return set()

    def session_generation(self) -> str:
        """The provider identity the sessions this target keeps belong to
        (issue #1154): a change of it starts new sessions, a change of
        anything else (a label, a limit) keeps them. Overridden by kinds
        that keep sessions."""
        return ""


#: The placeholders an HTTP target's body template knows.
PLACEHOLDER_RE = re.compile(r"\{\{\s*(text|source|id|event|conversation)\s*\}\}")

#: How a value is put into a body, by the body's media type.
BodyEncoding = Literal["json", "form", "xml", "plain"]


def body_encoding(content_type: str) -> BodyEncoding | None:
    """How a placeholder's value is encoded in a body of ``content_type``,
    or ``None`` for a type palaia has no encoding for.

    A value inserted unencoded into a structured body could add or change
    fields: forwarded text holding ``&admin=1`` in a form, ``</text>`` in
    XML. So each structured type gets its own encoding, and a template with
    placeholders is refused for any other type (a fixed body is fine).
    """
    media = content_type.split(";", 1)[0].strip().lower()
    if media == "application/json" or media.endswith("+json"):
        return "json"
    if media == "application/x-www-form-urlencoded":
        return "form"
    if media in ("application/xml", "text/xml") or media.endswith("+xml"):
        return "xml"
    if media == "text/plain":
        return "plain"
    return None


#: The default body of an HTTP target: the content, labelled, plus where it
#: came from and a stable id a receiver can recognise a retry by.
DEFAULT_HTTP_BODY = (
    '{"text": "{{text}}", "source": "{{source}}", "id": "{{id}}", "untrusted": true}'
)


class HttpTarget(_TargetBase):
    """Any HTTP service: n8n, Make, Zapier, an own endpoint, an agent
    platform's own "fire" address.

    The body is a template: ``{{text}}`` is the forwarded content, already
    labelled as untrusted (:mod:`palaia_hub.targets.framing`); ``{{source}}``
    says where it came from; ``{{id}}`` is the call's stable id, the same on
    a retry, which is also sent as the ``Idempotency-Key`` header. Each value
    is encoded for the content type (:func:`body_encoding`): JSON-escaped, so
    ``"{{text}}"`` stays one valid string whatever the content holds; as one
    form value; XML-escaped. Placeholders in any other structured type are
    refused, since the content could change the body's structure.
    """

    kind: Literal["http"] = "http"
    method: Literal["POST", "PUT", "PATCH", "GET"] = "POST"
    #: The address, when it holds no credential.
    url: str | None = None
    #: The secret holding the address, for services whose address *is* the
    #: credential (Zapier, Make and n8n webhook addresses).
    url_secret: str | None = None
    headers: list[HeaderSpec] = Field(default_factory=list, max_length=20)
    body_template: str = Field(DEFAULT_HTTP_BODY, max_length=20_000)
    content_type: str = "application/json"
    #: Allow an address on the hub's own network (a LAN n8n, say). Off by
    #: default: a target would otherwise reach services inside the network
    #: palaia runs in.
    private_network: bool = False
    #: Retry a failed call. Every retry carries the same ``Idempotency-Key``;
    #: switch this off for a service that would act twice on a retry.
    retry: bool = True
    timeout_seconds: float = Field(15.0, ge=1.0, le=120.0)

    @model_validator(mode="after")
    def _check_http(self) -> HttpTarget:
        if (self.url is None) == (self.url_secret is None):
            _refuse("url_or_secret")
        if self.url is not None:
            url = self.url.strip()
            if not re.match(r"^https?://[^\s/?#]+", url):
                _refuse("bad_url")
            elif url_holds_credential(url):
                _refuse("url_credential")
            elif not url_parses_cleanly(url):
                _refuse("bad_url")
            self.url = url
        if self.url_secret is not None:
            self.url_secret = _secret_name(self.url_secret)
        if _CONTROL_RE.search(self.content_type):
            _refuse("content_type_control")
        if self.method == "GET" and self.body_template.strip():
            _refuse("get_no_body")
        if PLACEHOLDER_RE.search(self.body_template) and body_encoding(self.content_type) is None:
            _refuse("body_needs_encoding")
        return self

    def secret_names(self) -> set[str]:
        names = {h.secret for h in self.headers if h.secret is not None}
        if self.url_secret is not None:
            names.add(self.url_secret)
        return names


class ClaudeRoutineTarget(_TargetBase):
    """A Claude Code routine with an API trigger: every call starts a new
    cloud session (``POST /v1/claude_code/routines/{id}/fire``)."""

    kind: Literal["claude_routine"] = "claude_routine"
    #: The routine's id (``trig_...``). A pasted fire address is reduced to it.
    routine_id: str
    #: The secret holding the routine's own token (``sk-ant-oat01-...``),
    #: shown once when its API trigger is created.
    token_secret: str

    @field_validator("routine_id", mode="before")
    @classmethod
    def _check_routine(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        text = value.strip()
        found = _ROUTINE_URL_RE.search(text)
        if found:
            return found.group(1)
        if not _ROUTINE_ID_RE.match(text):
            _refuse("bad_routine")
        return text

    @field_validator("token_secret")
    @classmethod
    def _check_secret(cls, value: str) -> str:
        return _secret_name(value)

    def secret_names(self) -> set[str]:
        return {self.token_secret}


SessionMode = Literal["new", "per_conversation", "fixed"]


class ClaudeManagedAgentTarget(_TargetBase):
    """A Claude Managed Agents agent (Claude Platform, beta): palaia creates
    a session or continues one and sends a ``user.message`` event; the
    agent's answer can go back to the Telegram chat that asked."""

    kind: Literal["claude_managed_agent"] = "claude_managed_agent"
    #: The secret holding a Claude Platform API key.
    api_key_secret: str
    agent_id: str
    #: Pin one version of the agent; ``None`` uses its latest version.
    agent_version: int | None = Field(None, ge=1)
    environment_id: str
    #: ``new``: a new session for every call. ``per_conversation``: one
    #: session per Telegram chat or per automation, kept and continued.
    #: ``fixed``: always :attr:`session_id`.
    session: SessionMode = "per_conversation"
    session_id: str | None = None
    #: How long palaia waits for the answer of one call before it stops
    #: waiting (the session keeps working; the answer is then not relayed).
    reply_timeout_seconds: int = Field(600, ge=30, le=3600)

    @model_validator(mode="after")
    def _check_ids(self) -> ClaudeManagedAgentTarget:
        self.api_key_secret = _secret_name(self.api_key_secret)
        self.agent_id = self.agent_id.strip()
        self.environment_id = self.environment_id.strip()
        if not _AGENT_ID_RE.match(self.agent_id):
            _refuse("bad_agent_id")
        if not _ENV_ID_RE.match(self.environment_id):
            _refuse("bad_env_id")
        if self.session == "fixed":
            if not self.session_id:
                _refuse("fixed_needs_session")
            else:
                self.session_id = self.session_id.strip()
                if not _SESSION_ID_RE.match(self.session_id):
                    _refuse("bad_session_id")
        elif self.session_id is not None:
            _refuse("session_only_fixed")
        return self

    def secret_names(self) -> set[str]:
        return {self.api_key_secret}

    def session_generation(self) -> str:
        identity = json.dumps(
            [self.agent_id, self.agent_version, self.environment_id, self.api_key_secret]
        )
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]


class ChatGptWorkspaceAgentTarget(_TargetBase):
    """A ChatGPT workspace agent with an API channel (Business and
    Enterprise workspaces): ``POST api.chatgpt.com/v1/workspace_agents/{id}/
    trigger``. The API returns no answer."""

    kind: Literal["chatgpt_workspace_agent"] = "chatgpt_workspace_agent"
    #: The API trigger id of the agent's published API channel (``agtch_...``).
    trigger_id: str
    #: The secret holding a workspace agent access token.
    token_secret: str
    #: ``new``: no conversation key, a new conversation each call.
    #: ``per_conversation``: one per Telegram chat or automation.
    #: ``fixed``: always :attr:`conversation_key`.
    conversation: SessionMode = "per_conversation"
    conversation_key: str | None = None

    @field_validator("trigger_id", mode="before")
    @classmethod
    def _check_trigger(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        text = value.strip()
        found = _WORKSPACE_URL_RE.search(text)
        if found:
            return found.group(1)
        if not _WORKSPACE_TRIGGER_RE.match(text):
            _refuse("bad_workspace_trigger")
        return text

    @model_validator(mode="after")
    def _check_conversation(self) -> ChatGptWorkspaceAgentTarget:
        self.token_secret = _secret_name(self.token_secret)
        if self.conversation == "fixed":
            key = (self.conversation_key or "").strip()
            if not key:
                _refuse("fixed_needs_key")
            if not _CONVERSATION_KEY_RE.match(key):
                _refuse("bad_conversation_key")
            self.conversation_key = key
        elif self.conversation_key is not None:
            _refuse("key_only_fixed")
        return self

    def secret_names(self) -> set[str]:
        return {self.token_secret}


TargetConfig = Annotated[
    HttpTarget | ClaudeRoutineTarget | ClaudeManagedAgentTarget | ChatGptWorkspaceAgentTarget,
    Field(discriminator="kind"),
]


def without_credentials(target: TargetConfig) -> TargetConfig:
    """``target`` for every view of it (REST, admin tools): a credential it
    holds where only a secret's name belongs replaced by :data:`HIDDEN`.

    Only a record loaded switched off from a ``targets.yaml`` it is not valid
    in can hold one (issue #1196): a plain value of a credential header, an
    address with a password or a token. The store keeps the record as it is,
    so the file still holds the original until the owner saves the target
    valid; what is shown stays refused if it is sent back unchanged.

    It fails closed (issue #1269): a header whose name is not a clean token
    shows neither its name, value nor prefix, also where it names a secret;
    a credential header shows no plain value, and a prefix only in front of a
    secret and without control characters; and an address that does not
    parse cleanly is hidden as a whole (:func:`_url_view`)."""
    if not isinstance(target, HttpTarget):
        return target
    headers = [_header_view(header) for header in target.headers]
    url = _url_view(target.url) if target.url is not None else None
    if url == target.url and headers == target.headers:
        return target
    return target.model_copy(update={"headers": headers, "url": url})


def _header_view(header: HeaderSpec) -> HeaderSpec:
    if not header_is_credential(header.name):
        return header
    update: dict[str, str] = {}
    clean_name = _header_name_is_valid(header.name)
    if not clean_name:
        update["name"] = HIDDEN
    if header.value is not None:
        update["value"] = HIDDEN
    # A prefix is shown only where it is one: in front of a secret's value,
    # in a header that breaks no rule. Anywhere else it may be the credential.
    prefix_is_valid = (
        clean_name
        and header.value is None
        and header.secret is not None
        and not _CONTROL_RE.search(header.prefix)
    )
    if header.prefix and not prefix_is_valid:
        update["prefix"] = HIDDEN
    return header.model_copy(update=update) if update else header


TargetKind = Literal["http", "claude_routine", "claude_managed_agent", "chatgpt_workspace_agent"]

#: How a retry of a failed call behaves for a kind.
#:
#: * ``safe``: the service recognises a retry (an idempotency key) and does
#:   not act twice.
#: * ``keyed``: palaia sends an ``Idempotency-Key``; whether the service
#:   honours it is up to the service.
#: * ``only_if_not_received``: the service has no idempotency key, so palaia
#:   retries only when the call certainly did not arrive (no connection, or
#:   the service said "too many requests"). Any other failure is final,
#:   because a retry could start a second run.
RetryKind = Literal["safe", "keyed", "only_if_not_received"]


class KindInfo(BaseModel):
    """What one kind of target can do, for the dashboard and MCP tools."""

    model_config = ConfigDict(extra="forbid")

    kind: TargetKind
    #: Whether the target's answer comes back to palaia, so a Telegram rule
    #: can relay it into the chat that asked.
    can_reply: bool
    retry: RetryKind
    #: Whether every call starts a new run or session on the service.
    new_run_per_call: bool


class TargetInfo(BaseModel):
    """The REST view of a target: its configuration (secret *names* only,
    never a value) and what its kind can do."""

    model_config = ConfigDict(extra="forbid")

    target: TargetConfig
    capabilities: KindInfo
    #: Secrets this target names that the secret store does not hold.
    missing_secrets: list[str] = Field(default_factory=list)
    #: What is wrong with a target loaded from a ``targets.yaml`` it is not
    #: valid in (issue #1196): it is switched off and never called until it is
    #: saved valid again. ``None`` for a valid target.
    problem: str | None = None


__all__ = [
    "CREDENTIAL_HEADERS",
    "CREDENTIAL_QUERY_PARAMS",
    "DEFAULT_CALLS_PER_HOUR",
    "DEFAULT_HTTP_BODY",
    "HIDDEN",
    "MAX_CALLS_PER_HOUR",
    "ChatGptWorkspaceAgentTarget",
    "ClaudeManagedAgentTarget",
    "ClaudeRoutineTarget",
    "HeaderSpec",
    "HttpTarget",
    "KindInfo",
    "RetryKind",
    "SessionMode",
    "TargetConfig",
    "TargetInfo",
    "TargetKind",
    "PLACEHOLDER_RE",
    "BodyEncoding",
    "TargetConfigError",
    "body_encoding",
    "check_name",
    "collecting_problems",
    "header_is_credential",
    "url_holds_credential",
    "url_parses_cleanly",
    "without_credentials",
]
