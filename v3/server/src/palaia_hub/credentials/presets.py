"""Presets and placeholders (SPEC-705 "The credential").

A placeholder is the fixed, non-secret stand-in a program sees in an
environment variable instead of the credential. Its shape follows the
service's own format, so the service's SDK accepts it and sends it — and the
gateway puts the real value in its place on the way out.

* One value: ``palaia:<name>``.
* Higgsfield's ``id:secret`` pair: ``HF_KEY`` and ``HF_CREDENTIALS`` get
  ``palaia-<name>:palaia`` — exactly one colon, because the JavaScript SDK
  (``@higgsfield/client`` 0.2.6, ``auth.js``) splits the value at ``:`` and
  ignores it unless it has exactly two parts. ``HF_API_KEY`` gets
  ``palaia-<name>`` and ``HF_API_SECRET`` gets ``palaia``. The Python SDK
  (``higgsfield-client`` 0.2.0, ``auth.py``) sends ``Authorization: Key
  <HF_KEY>`` unsplit, or ``<HF_API_KEY>:<HF_API_SECRET>``; the JavaScript SDK
  sends the halves as ``hf-api-key`` and ``hf-secret``.

A preset fills a credential's value fields, binding and environment
variables. The owner can still change hosts, paths and variable names, and
the header or query parameter name where the preset leaves it open.

The ``query`` preset is for a service that takes its key only in the URL
(``?api_key=…``): the gateway puts the value into that parameter on the way
out, replacing the placeholder a program sent there, or adding it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .models import Binding, Credential, EnvVar, HeaderForm, QueryForm, ValueField


def single_placeholder(name: str) -> str:
    """The placeholder of a credential with one value."""
    return f"palaia:{name}"


def pair_placeholders(name: str) -> tuple[str, str]:
    """The two halves of an ``id:secret`` placeholder: ``palaia-<name>``, ``palaia``."""
    return f"palaia-{name}", "palaia"


def field_placeholders(credential: Credential) -> dict[str, str]:
    """What stands in for each of ``credential``'s values on a device.

    A Higgsfield key pair: ``palaia-<name>`` for the key ID and ``palaia``
    for the secret; any other credential has one value, ``palaia:<name>``.
    Filled into the credential's forms, these are exactly what a program
    that read the placeholders sends, so the gateway can tell which of two
    credentials on one host a request was meant for.
    """
    if credential.preset == "higgsfield" and len(credential.fields) == 2:
        first, second = pair_placeholders(credential.name)
        return {credential.fields[0].key: first, credential.fields[1].key: second}
    return {f.key: single_placeholder(credential.name) for f in credential.fields}


@dataclass(frozen=True, slots=True)
class Preset:
    """A starting shape for a credential."""

    id: str
    label: str
    description: str
    fields: tuple[ValueField, ...]
    #: ``None``: the owner enters the hosts.
    hosts: tuple[str, ...] | None
    headers: tuple[HeaderForm, ...]
    #: Environment variable name → placeholder, given the credential's name.
    env: Callable[[str], list[EnvVar]]
    #: Default environment variable names the owner may change (custom presets).
    editable_env: bool
    #: Whether the owner chooses the header name (custom header).
    editable_header: bool
    #: The query parameter the value goes into, for a service that takes it
    #: only in the URL. ``None``: the value goes into a header.
    query: QueryForm | None = None
    #: Whether the owner chooses the query parameter's name.
    editable_query_param: bool = False


def _single_env(names: tuple[str, ...]) -> Callable[[str], list[EnvVar]]:
    def build(name: str) -> list[EnvVar]:
        return [EnvVar(name=env, placeholder=single_placeholder(name)) for env in names]

    return build


def _higgsfield_env(name: str) -> list[EnvVar]:
    key, secret = pair_placeholders(name)
    pair = f"{key}:{secret}"
    return [
        EnvVar(name="HF_KEY", placeholder=pair),
        EnvVar(name="HF_CREDENTIALS", placeholder=pair),
        EnvVar(name="HF_API_KEY", placeholder=key),
        EnvVar(name="HF_API_SECRET", placeholder=secret),
    ]


PRESETS: dict[str, Preset] = {
    "bearer": Preset(
        id="bearer",
        label="Bearer token",
        description="A token sent as 'Authorization: Bearer <token>'. Most APIs use this.",
        fields=(ValueField(key="token", label="Token"),),
        hosts=None,
        headers=(HeaderForm(name="Authorization", template="Bearer {token}"),),
        env=_single_env(()),
        editable_env=True,
        editable_header=False,
    ),
    "header": Preset(
        id="header",
        label="Key in a header",
        description="A key sent in a header the service names, like 'X-Api-Key'.",
        fields=(ValueField(key="key", label="Key"),),
        hosts=None,
        headers=(HeaderForm(name="X-Api-Key", template="{key}"),),
        env=_single_env(()),
        editable_env=True,
        editable_header=True,
    ),
    "query": Preset(
        id="query",
        label="Key in the URL",
        description=(
            "A key sent as a query parameter in the address, like '?api_key=<key>', for "
            "services that take it only there."
        ),
        fields=(ValueField(key="key", label="Key"),),
        hosts=None,
        headers=(),
        env=_single_env(()),
        editable_env=True,
        editable_header=False,
        query=QueryForm(param="api_key", template="{key}"),
        editable_query_param=True,
    ),
    "higgsfield": Preset(
        id="higgsfield",
        label="Higgsfield API",
        description=(
            "Higgsfield's API key: a key ID and a key secret, used by Higgsfield's Python "
            "and JavaScript SDKs."
        ),
        fields=(
            ValueField(key="key_id", label="Key ID"),
            ValueField(key="secret", label="Key secret"),
        ),
        hosts=("api.higgsfield.ai",),
        headers=(
            HeaderForm(name="Authorization", template="Key {key_id}:{secret}"),
            HeaderForm(name="hf-api-key", template="{key_id}"),
            HeaderForm(name="hf-secret", template="{secret}"),
        ),
        env=_higgsfield_env,
        editable_env=False,
        editable_header=False,
    ),
}


def preset_binding(
    preset: Preset,
    *,
    hosts: list[str] | None,
    path_prefixes: list[str] | None,
    header_name: str | None,
    query_param: str | None = None,
    private_network: bool = False,
) -> Binding:
    """The binding a preset gives, with the owner's hosts, paths, header or parameter."""
    headers = list(preset.headers)
    if preset.editable_header and header_name:
        headers = [HeaderForm(name=header_name, template=headers[0].template)]
    query = preset.query
    if query is not None and preset.editable_query_param and query_param:
        query = QueryForm(param=query_param, template=query.template)
    return Binding(
        hosts=list(hosts) if hosts else list(preset.hosts or ()),
        path_prefixes=list(path_prefixes) if path_prefixes else ["/"],
        headers=headers,
        query=query,
        private_network=private_network,
    )


def preset_env(preset: Preset, name: str, env_names: list[str] | None) -> list[EnvVar]:
    """A preset's environment variables for the credential called ``name``."""
    if preset.editable_env:
        return [EnvVar(name=env, placeholder=single_placeholder(name)) for env in (env_names or [])]
    return preset.env(name)


__all__ = [
    "PRESETS",
    "Preset",
    "field_placeholders",
    "pair_placeholders",
    "preset_binding",
    "preset_env",
    "single_placeholder",
]
