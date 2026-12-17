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

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..i18n import define_messages

#: A target's name: what automations and Telegram rules refer to it by.
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

#: An HTTP header name (RFC 9110 token characters).
_HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,128}$")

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
                "the name {name!r} cannot be used. Fix: use 1-64 lowercase letters, digits, "
                "'_' or '-', starting with a letter or digit."
            ),
            "bad_header_name": "{name!r} is not a valid header name.",
            "header_value_or_secret": (
                "header {name!r} needs either a value or the name of a stored secret, not both."
            ),
            "header_needs_secret": (
                "header {name!r} carries a credential, so its value must come from the secret "
                "store. Fix: store the value as a secret and name that secret here."
            ),
            "header_reserved": "palaia sets the header {name!r} itself; remove it here.",
            "prefix_needs_secret": "a prefix is only used together with a secret.",
            "url_or_secret": (
                "an HTTP target needs either an address or the name of a secret that holds the "
                "address, not both."
            ),
            "bad_url": (
                "{url!r} is not a usable address. Fix: use a full http:// or https:// address."
            ),
            "get_no_body": "a GET call sends no body; leave the body empty or pick POST.",
            "bad_routine": (
                "{value!r} is not a routine id. Fix: paste the routine's id (trig_...) or its "
                "full fire address from the routine's API trigger."
            ),
            "bad_agent_id": "{value!r} is not a Managed Agents agent id (agent_...).",
            "bad_env_id": "{value!r} is not a Managed Agents environment id (env_...).",
            "bad_session_id": "{value!r} is not a Managed Agents session id (sesn_...).",
            "fixed_needs_session": (
                "'one fixed session' needs the session id (sesn_...) to send to."
            ),
            "session_only_fixed": "a session id is only used with 'one fixed session'.",
            "bad_workspace_trigger": (
                "{value!r} is not a workspace agent API trigger id. Fix: paste the trigger id "
                "(agtch_...) or the full trigger address from the agent's API channel."
            ),
            "bad_conversation_key": (
                "{value!r} cannot be used as a conversation key. Fix: use up to 200 letters, "
                "digits or . _ : / @ -."
            ),
            "fixed_needs_key": "'one fixed conversation' needs the conversation key to use.",
            "key_only_fixed": "a conversation key is only used with 'one fixed conversation'.",
            "secret_name_empty": "the name of the secret cannot be empty.",
        },
        "de": {
            "bad_name": (
                "Der Name {name!r} geht nicht. Lösung: 1–64 Kleinbuchstaben, Ziffern, '_' oder "
                "'-', beginnend mit einem Buchstaben oder einer Ziffer."
            ),
            "bad_header_name": "{name!r} ist kein gültiger Header-Name.",
            "header_value_or_secret": (
                "Der Header {name!r} braucht entweder einen Wert oder den Namen eines "
                "gespeicherten Geheimnisses, nicht beides."
            ),
            "header_needs_secret": (
                "Der Header {name!r} trägt Zugangsdaten, darum muss sein Wert aus dem "
                "Geheimnisspeicher kommen. Lösung: Speicher den Wert als Geheimnis und nenn "
                "hier dessen Namen."
            ),
            "header_reserved": "Den Header {name!r} setzt palaia selbst; nimm ihn hier heraus.",
            "prefix_needs_secret": "Ein Präfix gilt nur zusammen mit einem Geheimnis.",
            "url_or_secret": (
                "Ein HTTP-Ziel braucht entweder eine Adresse oder den Namen eines Geheimnisses, "
                "das die Adresse enthält, nicht beides."
            ),
            "bad_url": (
                "{url!r} ist keine verwendbare Adresse. Lösung: Gib eine vollständige "
                "http://- oder https://-Adresse an."
            ),
            "get_no_body": (
                "Ein GET-Aufruf sendet keinen Inhalt; lass den Inhalt leer oder wähl POST."
            ),
            "bad_routine": (
                "{value!r} ist keine Routinen-ID. Lösung: Füg die ID der Routine (trig_...) "
                "oder ihre vollständige Fire-Adresse aus dem API-Trigger der Routine ein."
            ),
            "bad_agent_id": "{value!r} ist keine Agent-ID von Managed Agents (agent_...).",
            "bad_env_id": "{value!r} ist keine Umgebungs-ID von Managed Agents (env_...).",
            "bad_session_id": "{value!r} ist keine Sitzungs-ID von Managed Agents (sesn_...).",
            "fixed_needs_session": (
                "„Eine feste Sitzung“ braucht die Sitzungs-ID (sesn_...), an die gesendet wird."
            ),
            "session_only_fixed": "Eine Sitzungs-ID gilt nur bei „Eine feste Sitzung“.",
            "bad_workspace_trigger": (
                "{value!r} ist keine API-Trigger-ID eines Workspace-Agenten. Lösung: Füg die "
                "Trigger-ID (agtch_...) oder die vollständige Trigger-Adresse aus dem "
                "API-Kanal des Agenten ein."
            ),
            "bad_conversation_key": (
                "{value!r} geht nicht als Gesprächsschlüssel. Lösung: Bis zu 200 Buchstaben, "
                "Ziffern oder . _ : / @ -."
            ),
            "fixed_needs_key": "„Ein festes Gespräch“ braucht den Gesprächsschlüssel.",
            "key_only_fixed": "Ein Gesprächsschlüssel gilt nur bei „Ein festes Gespräch“.",
            "secret_name_empty": "Der Name des Geheimnisses darf nicht leer sein.",
        },
        "es": {
            "bad_name": (
                "El nombre {name!r} no sirve. Solución: usa de 1 a 64 minúsculas, dígitos, '_' "
                "o '-', empezando por una letra o un dígito."
            ),
            "bad_header_name": "{name!r} no es un nombre de cabecera válido.",
            "header_value_or_secret": (
                "La cabecera {name!r} necesita un valor o el nombre de un secreto guardado, "
                "no ambos."
            ),
            "header_needs_secret": (
                "La cabecera {name!r} lleva credenciales, así que su valor debe venir del "
                "almacén de secretos. Solución: guarda el valor como secreto y pon aquí su "
                "nombre."
            ),
            "header_reserved": "palaia pone la cabecera {name!r} por sí mismo; quítala de aquí.",
            "prefix_needs_secret": "Un prefijo solo se usa junto con un secreto.",
            "url_or_secret": (
                "Un destino HTTP necesita una dirección o el nombre de un secreto que contenga "
                "la dirección, no ambos."
            ),
            "bad_url": (
                "{url!r} no es una dirección utilizable. Solución: usa una dirección completa "
                "http:// o https://."
            ),
            "get_no_body": "Una llamada GET no envía cuerpo; deja el cuerpo vacío o elige POST.",
            "bad_routine": (
                "{value!r} no es un id de rutina. Solución: pega el id de la rutina (trig_...) "
                "o su dirección fire completa del disparador de API de la rutina."
            ),
            "bad_agent_id": "{value!r} no es un id de agente de Managed Agents (agent_...).",
            "bad_env_id": "{value!r} no es un id de entorno de Managed Agents (env_...).",
            "bad_session_id": "{value!r} no es un id de sesión de Managed Agents (sesn_...).",
            "fixed_needs_session": (
                "«Una sesión fija» necesita el id de sesión (sesn_...) al que enviar."
            ),
            "session_only_fixed": "Un id de sesión solo se usa con «Una sesión fija».",
            "bad_workspace_trigger": (
                "{value!r} no es un id de disparador de API de un agente de espacio de trabajo. "
                "Solución: pega el id del disparador (agtch_...) o la dirección completa del "
                "canal de API del agente."
            ),
            "bad_conversation_key": (
                "{value!r} no sirve como clave de conversación. Solución: usa hasta 200 letras, "
                "dígitos o . _ : / @ -."
            ),
            "fixed_needs_key": "«Una conversación fija» necesita la clave de conversación.",
            "key_only_fixed": "Una clave de conversación solo se usa con «Una conversación fija».",
            "secret_name_empty": "El nombre del secreto no puede estar vacío.",
        },
        "fr": {
            "bad_name": (
                "Le nom {name!r} ne convient pas. Solution : 1 à 64 minuscules, chiffres, '_' "
                "ou '-', en commençant par une lettre ou un chiffre."
            ),
            "bad_header_name": "{name!r} n'est pas un nom d'en-tête valide.",
            "header_value_or_secret": (
                "L'en-tête {name!r} a besoin d'une valeur ou du nom d'un secret enregistré, "
                "pas des deux."
            ),
            "header_needs_secret": (
                "L'en-tête {name!r} transporte des identifiants, sa valeur doit donc venir du "
                "stock de secrets. Solution : enregistre la valeur comme secret et indique ici "
                "son nom."
            ),
            "header_reserved": "palaia pose l'en-tête {name!r} lui-même ; retire-le d'ici.",
            "prefix_needs_secret": "Un préfixe ne sert qu'avec un secret.",
            "url_or_secret": (
                "Une cible HTTP a besoin d'une adresse ou du nom d'un secret qui contient "
                "l'adresse, pas des deux."
            ),
            "bad_url": (
                "{url!r} n'est pas une adresse utilisable. Solution : utilise une adresse "
                "complète http:// ou https://."
            ),
            "get_no_body": (
                "Un appel GET n'envoie pas de contenu ; laisse le contenu vide ou choisis POST."
            ),
            "bad_routine": (
                "{value!r} n'est pas un identifiant de routine. Solution : colle l'identifiant "
                "de la routine (trig_...) ou son adresse fire complète, depuis le déclencheur "
                "API de la routine."
            ),
            "bad_agent_id": (
                "{value!r} n'est pas un identifiant d'agent Managed Agents (agent_...)."
            ),
            "bad_env_id": (
                "{value!r} n'est pas un identifiant d'environnement Managed Agents (env_...)."
            ),
            "bad_session_id": (
                "{value!r} n'est pas un identifiant de session Managed Agents (sesn_...)."
            ),
            "fixed_needs_session": (
                "« Une session fixe » a besoin de l'identifiant de session (sesn_...) visé."
            ),
            "session_only_fixed": "Un identifiant de session ne sert qu'avec « Une session fixe ».",
            "bad_workspace_trigger": (
                "{value!r} n'est pas un identifiant de déclencheur API d'agent d'espace de "
                "travail. Solution : colle l'identifiant (agtch_...) ou l'adresse complète du "
                "canal API de l'agent."
            ),
            "bad_conversation_key": (
                "{value!r} ne convient pas comme clé de conversation. Solution : jusqu'à 200 "
                "lettres, chiffres ou . _ : / @ -."
            ),
            "fixed_needs_key": "« Une conversation fixe » a besoin de la clé de conversation.",
            "key_only_fixed": (
                "Une clé de conversation ne sert qu'avec « Une conversation fixe »."
            ),
            "secret_name_empty": "Le nom du secret ne peut pas être vide.",
        },
        "it": {
            "bad_name": (
                "Il nome {name!r} non va bene. Soluzione: usa da 1 a 64 lettere minuscole, "
                "cifre, '_' o '-', iniziando con una lettera o una cifra."
            ),
            "bad_header_name": "{name!r} non è un nome di intestazione valido.",
            "header_value_or_secret": (
                "L'intestazione {name!r} ha bisogno di un valore o del nome di un segreto "
                "salvato, non di entrambi."
            ),
            "header_needs_secret": (
                "L'intestazione {name!r} contiene credenziali, quindi il suo valore deve venire "
                "dall'archivio dei segreti. Soluzione: salva il valore come segreto e indica "
                "qui il suo nome."
            ),
            "header_reserved": "palaia imposta l'intestazione {name!r} da sé; toglila da qui.",
            "prefix_needs_secret": "Un prefisso si usa solo insieme a un segreto.",
            "url_or_secret": (
                "Una destinazione HTTP ha bisogno di un indirizzo o del nome di un segreto che "
                "contiene l'indirizzo, non di entrambi."
            ),
            "bad_url": (
                "{url!r} non è un indirizzo utilizzabile. Soluzione: usa un indirizzo completo "
                "http:// o https://."
            ),
            "get_no_body": (
                "Una chiamata GET non invia contenuto; lascia vuoto il contenuto o scegli POST."
            ),
            "bad_routine": (
                "{value!r} non è un id di routine. Soluzione: incolla l'id della routine "
                "(trig_...) o il suo indirizzo fire completo dal trigger API della routine."
            ),
            "bad_agent_id": "{value!r} non è un id di agente Managed Agents (agent_...).",
            "bad_env_id": "{value!r} non è un id di ambiente Managed Agents (env_...).",
            "bad_session_id": "{value!r} non è un id di sessione Managed Agents (sesn_...).",
            "fixed_needs_session": (
                "«Una sessione fissa» ha bisogno dell'id della sessione (sesn_...) a cui inviare."
            ),
            "session_only_fixed": "Un id di sessione si usa solo con «Una sessione fissa».",
            "bad_workspace_trigger": (
                "{value!r} non è un id di trigger API di un agente del workspace. Soluzione: "
                "incolla l'id del trigger (agtch_...) o l'indirizzo completo del canale API "
                "dell'agente."
            ),
            "bad_conversation_key": (
                "{value!r} non va bene come chiave di conversazione. Soluzione: fino a 200 "
                "lettere, cifre o . _ : / @ -."
            ),
            "fixed_needs_key": (
                "«Una conversazione fissa» ha bisogno della chiave di conversazione."
            ),
            "key_only_fixed": (
                "Una chiave di conversazione si usa solo con «Una conversazione fissa»."
            ),
            "secret_name_empty": "Il nome del segreto non può essere vuoto.",
        },
    },
)


def check_name(name: str) -> str:
    """``name`` if it can name a target; :class:`ValueError` otherwise."""
    if not NAME_RE.match(name):
        raise ValueError(_T("bad_name", name=name))
    return name


def _secret_name(value: str) -> str:
    text = value.strip()
    if not text:
        raise ValueError(_T("secret_name_empty"))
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
        if not _HEADER_NAME_RE.match(self.name):
            raise ValueError(_T("bad_header_name", name=self.name))
        lowered = self.name.lower()
        if lowered in RESERVED_HEADERS:
            raise ValueError(_T("header_reserved", name=self.name))
        if (self.value is None) == (self.secret is None):
            raise ValueError(_T("header_value_or_secret", name=self.name))
        if self.secret is not None:
            self.secret = _secret_name(self.secret)
        elif lowered in CREDENTIAL_HEADERS:
            raise ValueError(_T("header_needs_secret", name=self.name))
        if self.prefix and self.secret is None:
            raise ValueError(_T("prefix_needs_secret"))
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
    a retry, which is also sent as the ``Idempotency-Key`` header. With a JSON
    content type each value is inserted JSON-escaped, so
    ``"{{text}}"`` stays one valid string whatever the content holds.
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
            raise ValueError(_T("url_or_secret"))
        if self.url is not None:
            url = self.url.strip()
            if not re.match(r"^https?://[^\s/?#]+", url):
                raise ValueError(_T("bad_url", url=self.url))
            self.url = url
        if self.url_secret is not None:
            self.url_secret = _secret_name(self.url_secret)
        if self.method == "GET" and self.body_template.strip():
            raise ValueError(_T("get_no_body"))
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
            raise ValueError(_T("bad_routine", value=value))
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
            raise ValueError(_T("bad_agent_id", value=self.agent_id))
        if not _ENV_ID_RE.match(self.environment_id):
            raise ValueError(_T("bad_env_id", value=self.environment_id))
        if self.session == "fixed":
            if not self.session_id:
                raise ValueError(_T("fixed_needs_session"))
            self.session_id = self.session_id.strip()
            if not _SESSION_ID_RE.match(self.session_id):
                raise ValueError(_T("bad_session_id", value=self.session_id))
        elif self.session_id is not None:
            raise ValueError(_T("session_only_fixed"))
        return self

    def secret_names(self) -> set[str]:
        return {self.api_key_secret}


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
            raise ValueError(_T("bad_workspace_trigger", value=value))
        return text

    @model_validator(mode="after")
    def _check_conversation(self) -> ChatGptWorkspaceAgentTarget:
        self.token_secret = _secret_name(self.token_secret)
        if self.conversation == "fixed":
            key = (self.conversation_key or "").strip()
            if not key:
                raise ValueError(_T("fixed_needs_key"))
            if not _CONVERSATION_KEY_RE.match(key):
                raise ValueError(_T("bad_conversation_key", value=key))
            self.conversation_key = key
        elif self.conversation_key is not None:
            raise ValueError(_T("key_only_fixed"))
        return self

    def secret_names(self) -> set[str]:
        return {self.token_secret}


TargetConfig = Annotated[
    HttpTarget | ClaudeRoutineTarget | ClaudeManagedAgentTarget | ChatGptWorkspaceAgentTarget,
    Field(discriminator="kind"),
]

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


__all__ = [
    "CREDENTIAL_HEADERS",
    "DEFAULT_CALLS_PER_HOUR",
    "DEFAULT_HTTP_BODY",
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
    "check_name",
]
