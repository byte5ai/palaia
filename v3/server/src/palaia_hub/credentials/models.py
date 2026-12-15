"""What a credential is (SPEC-705 "The credential"): its shape, never its value.

A credential is a named entry with one or more secret *values* (a key ID and
a secret, a token) and everything that says how and where they are used:

* :class:`Binding` — the hosts (HTTPS only, exact names) and optional path
  prefixes it may be sent to, and its *form* there: the headers or query
  parameter the value goes into.
* ``env`` — the environment variables programs read it from, each filled with
  a placeholder (:mod:`palaia_hub.credentials.placeholders`).
* :class:`Rule` — allow, block, or allow up to N per day, per method and path.
* :class:`Grant` — who may use it: a device or an AI-app connection (a
  profile). Open for a third kind (palaia agents, SPEC-704).
* ``paused`` and ``size_limit_mb``.

Nothing in these models can hold a value: the values live in the secret store
(:mod:`palaia_hub.upstream.secrets`, under its reserved names) and are typed
in only through the dashboard's write-only form.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from .addresses import is_address_literal
from .paths import canonical_path, is_plain

#: The largest size limit a credential can have, in MB. The cloud entry's body
#: limit for ``/gateway`` (``deploy/nginx.conf.template``) is exactly this, so
#: nginx never refuses what the hub would accept; a test keeps both equal.
MAX_SIZE_LIMIT_MB = 1024
#: The size limit of a new credential, in MB (SPEC-705: default 100 MB).
DEFAULT_SIZE_LIMIT_MB = 100

#: A credential's name: lowercase letters, digits and dashes. It travels in
#: URLs, in placeholders (``palaia:<name>``) and in the secret store's names.
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
#: A value field's key, used in header templates as ``{key}``.
FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
#: An HTTP header name (RFC 9110 token).
HEADER_RE = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]{1,64}$")
#: An environment variable name.
ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
#: Environment variables a credential's placeholder may never go into, in any
#: case (issue #942): ``palaia run`` sets them itself, or they decide where a
#: program's requests go and whom it trusts. The device program keeps the
#: same list (``v3/device/internal/run/env.go``, ``Reserved``; a test keeps
#: them equal) and leaves such a name out for a credential saved before.
RESERVED_ENV = frozenset(
    {
        "HTTPS_PROXY",
        "HTTP_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
        "CURL_CA_BUNDLE",
        "NODE_EXTRA_CA_CERTS",
        "NODE_USE_ENV_PROXY",
        "CURL_HOME",
        "PATH",
        "HOME",
    }
)
#: A host name: exact, lowercase, no wildcard, no port, no address literal.
HOST_RE = re.compile(
    r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$"
)
_TEMPLATE_FIELD_RE = re.compile(r"\{([^{}]*)\}")

#: Who may be granted a credential. SPEC-704's palaia agents become a third
#: kind (``"agent"``) when that SPEC is built; nothing else changes.
GrantKind = Literal["device", "profile"]

#: Headers a credential's form may never name: the transport owns them, or
#: the gateway itself does.
FORBIDDEN_FORM_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "upgrade",
        "te",
        "trailer",
        "keep-alive",
        "proxy-authorization",
        "proxy-connection",
        "cookie",
    }
)


#: Validation context of a credential read back from the store
#: (:data:`STORED`). Checks added after a release (issues #933, #965) refuse
#: only what the owner saves from now on: a credential saved before keeps
#: loading, so one stricter check never takes a hub's credentials away.
STORED = {"stored": True}


def _stored(info: ValidationInfo) -> bool:
    return isinstance(info.context, dict) and bool(info.context.get("stored"))


def template_fields(template: str) -> list[str]:
    """The ``{field}`` names a header or query template uses, in order."""
    return _TEMPLATE_FIELD_RE.findall(template)


class ValueField(BaseModel):
    """One secret value a credential holds (e.g. ``key_id``, ``secret``)."""

    model_config = ConfigDict(extra="forbid")

    key: str
    label: str = Field(min_length=1, max_length=80)

    @field_validator("key")
    @classmethod
    def _check_key(cls, value: str) -> str:
        if not FIELD_RE.match(value):
            raise ValueError("this is not a usable field name: use lowercase letters, digits and _")
        return value


class HeaderForm(BaseModel):
    """A header the credential goes into: ``Authorization: Bearer {token}``."""

    model_config = ConfigDict(extra="forbid")

    name: str
    template: str = Field(min_length=1, max_length=512)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if not HEADER_RE.match(value) or value.lower() in FORBIDDEN_FORM_HEADERS:
            raise ValueError("this header cannot carry a credential")
        if value.lower().startswith("x-palaia-"):
            raise ValueError("X-Palaia-* headers belong to palaia itself")
        return value


class QueryForm(BaseModel):
    """A query parameter the credential goes into: ``?api_key={key}``."""

    model_config = ConfigDict(extra="forbid")

    param: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    template: str = Field(min_length=1, max_length=512)


#: Why a prefix that :func:`_check_prefix` refuses can never match.
_UNPLAIN_PREFIX = (
    "a path may not contain //, . or .. segments, or an encoded / or \\: palaia never "
    "sends a credential to such a path, so this one could never match"
)


def _sendable_path(path: str) -> bool:
    """Whether ``path`` starts with ``/`` and can be sent as one (SPEC-705).

    A prefix the gateway could never send (a raw ``?``, ``#`` or space) is
    refused when it is saved, not silently never matched.
    """
    if not path.startswith("/") or any(c in path for c in "?# "):
        return False
    try:
        canonical_path(path)
    except ValueError:
        return False
    return True


def _plain_prefix(path: str) -> bool:
    """Whether a sendable ``path`` is one the gateway sends credentials to (issue #965).

    The gateway refuses a target with ``//``, a dot segment or an encoded
    slash (:func:`palaia_hub.credentials.paths.is_plain`); a prefix that
    holds one is refused when saved, never kept to match nothing.
    """
    return is_plain(canonical_path(path))


class Binding(BaseModel):
    """Where the credential may be sent, and in which form.

    ``headers`` lists every header form the service accepts. The gateway
    replaces each one the request carries; when the request carries none, it
    inserts the first (the service's default form). The Higgsfield preset
    lists ``Authorization: Key {key_id}:{secret}`` (its Python SDK) and
    ``hf-api-key``/``hf-secret`` (its JavaScript SDK).

    ``private_network`` lets the gateway send the credential to a host whose
    addresses are on a private network (the owner's own service); off, such
    a host is refused (:mod:`palaia_hub.credentials.addresses`).
    """

    model_config = ConfigDict(extra="forbid")

    hosts: list[str] = Field(min_length=1, max_length=16)
    path_prefixes: list[str] = Field(default_factory=lambda: ["/"], max_length=32)
    headers: list[HeaderForm] = Field(default_factory=list, max_length=8)
    query: QueryForm | None = None
    private_network: bool = False

    @field_validator("hosts")
    @classmethod
    def _check_hosts(cls, value: list[str], info: ValidationInfo) -> list[str]:
        hosts: list[str] = []
        for raw in value:
            host = raw.strip().lower().rstrip(".")
            if (
                not HOST_RE.match(host)
                or host.rsplit(".", 1)[-1].isdigit()
                # ``0x7f.0x0.0x0.0x1`` matches HOST_RE, and a resolver reads
                # it as 127.0.0.1: an address, not a name (issue #933). One
                # saved before still loads; the gateway checks its address.
                or (is_address_literal(host) and not _stored(info))
            ):
                raise ValueError(
                    "every entry must be a host name. Enter the exact name, like "
                    "api.example.com (no https://, no path, no *)"
                )
            if host not in hosts:
                hosts.append(host)
        return hosts

    @field_validator("path_prefixes")
    @classmethod
    def _check_paths(cls, value: list[str], info: ValidationInfo) -> list[str]:
        paths: list[str] = []
        for raw in value or ["/"]:
            path = raw.strip()
            if not _sendable_path(path) or "\\" in path or ".." in path:
                raise ValueError("every entry must be a path. A path starts with /, like /v1/")
            if not _plain_prefix(path) and not _stored(info):
                raise ValueError(_UNPLAIN_PREFIX)
            if path not in paths:
                paths.append(path)
        return paths or ["/"]

    @model_validator(mode="after")
    def _check_form(self) -> Binding:
        if not self.headers and self.query is None:
            raise ValueError("a credential needs a header or a query parameter to go into")
        names = [h.name.lower() for h in self.headers]
        if len(set(names)) != len(names):
            raise ValueError("each header may appear only once")
        return self


class EnvVar(BaseModel):
    """An environment variable programs read the credential from.

    ``placeholder`` is the fixed, non-secret value the variable gets on a
    device (:mod:`palaia_hub.credentials.placeholders`); it is computed, never
    entered.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    placeholder: str

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str, info: ValidationInfo) -> str:
        if not ENV_RE.match(value):
            raise ValueError("this is not an environment variable name")
        if value.upper() in RESERVED_ENV and not _stored(info):
            raise ValueError("this environment variable is needed for something else")
        return value


RuleAction = Literal["allow", "block", "limit"]


class Rule(BaseModel):
    """A limit on method and path for one credential.

    The most specific rule that matches a request decides: the longest path
    prefix, then a named method over ``*``. No matching rule means allowed.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]{1,16}$")
    method: str = "*"
    path_prefix: str = "/"
    action: RuleAction = "allow"
    per_day: int | None = Field(default=None, ge=1, le=1_000_000)

    @field_validator("method")
    @classmethod
    def _check_method(cls, value: str) -> str:
        method = value.strip().upper() or "*"
        if method != "*" and not re.match(r"^[A-Z]{1,16}$", method):
            raise ValueError("this is not an HTTP method")
        return method

    @field_validator("path_prefix")
    @classmethod
    def _check_path(cls, value: str, info: ValidationInfo) -> str:
        if not _sendable_path(value):
            raise ValueError("this is not a path. A path starts with /")
        if not _plain_prefix(value) and not _stored(info):
            raise ValueError(_UNPLAIN_PREFIX)
        return value

    @model_validator(mode="after")
    def _check_limit(self) -> Rule:
        if self.action == "limit" and self.per_day is None:
            raise ValueError("a daily limit needs a number of requests per day")
        if self.action != "limit":
            self.per_day = None
        return self


class Grant(BaseModel):
    """One caller allowed to use a credential.

    A grant to an AI-app connection (``kind="profile"``) names the connection
    by its path *and* the generation of it the owner granted
    (:mod:`palaia_hub.gateway.generations`): a connection deleted and created
    again under the same path is a new one, and the old grant does not reach
    it. A grant without a generation never counts for a profile.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: GrantKind
    id: str = Field(min_length=1, max_length=128)
    generation: str | None = Field(default=None, max_length=64)

    def names(self, other: Grant) -> bool:
        """Whether ``other`` is a grant to the same caller, whatever its generation."""
        return self.kind == other.kind and self.id == other.id


class Credential(BaseModel):
    """A credential's whole shape, as stored beside its values."""

    model_config = ConfigDict(extra="forbid")

    name: str
    purpose: str = Field(default="", max_length=300)
    preset: str = "custom"
    fields: list[ValueField] = Field(min_length=1, max_length=4)
    binding: Binding
    env: list[EnvVar] = Field(default_factory=list, max_length=8)
    rules: list[Rule] = Field(default_factory=list, max_length=64)
    grants: list[Grant] = Field(default_factory=list)
    paused: bool = False
    size_limit_mb: int = Field(default=DEFAULT_SIZE_LIMIT_MB, ge=1, le=MAX_SIZE_LIMIT_MB)
    created_at: float = 0.0
    updated_at: float = 0.0
    #: When the value was last typed in; ``None`` while it has none yet.
    value_set_at: float | None = None

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if not NAME_RE.match(value):
            raise ValueError(
                "this is not a usable name: use lowercase letters, digits and -, "
                "starting with a letter or digit (at most 63 characters)"
            )
        return value

    @model_validator(mode="after")
    def _check_templates(self) -> Credential:
        keys = [f.key for f in self.fields]
        if len(set(keys)) != len(keys):
            raise ValueError("each value field needs its own name")
        templates = [h.template for h in self.binding.headers]
        if self.binding.query is not None:
            templates.append(self.binding.query.template)
        for template in templates:
            for used in template_fields(template):
                if used not in keys:
                    raise ValueError("the form uses a placeholder that is not one of the values")
        env_names = [e.name for e in self.env]
        if len(set(env_names)) != len(env_names):
            raise ValueError("each environment variable may appear only once")
        rule_ids = [r.id for r in self.rules]
        if len(set(rule_ids)) != len(rule_ids):
            raise ValueError("each rule needs its own id")
        return self

    def granted_to(self, kind: str, caller_id: str, generation: str | None = None) -> bool:
        """Whether the caller may use this credential.

        A profile counts only in the generation it was granted in:
        ``generation`` is the profile's current one, ``None`` when it does
        not exist (then nothing matches).
        """
        return any(
            g.kind == kind
            and g.id == caller_id
            and (kind != "profile" or (g.generation is not None and g.generation == generation))
            for g in self.grants
        )


__all__ = [
    "DEFAULT_SIZE_LIMIT_MB",
    "STORED",
    "MAX_SIZE_LIMIT_MB",
    "RESERVED_ENV",
    "Binding",
    "Credential",
    "EnvVar",
    "Grant",
    "GrantKind",
    "HeaderForm",
    "QueryForm",
    "Rule",
    "RuleAction",
    "ValueField",
    "template_fields",
]
