"""The one merged entry shape (SPEC-303 deliverable #4).

Every add-on the marketplace lists — whatever it came from — round-trips
through :class:`MarketEntry`. The dashboard (SPEC-304) never special-cases
a source: it reads ``provenance`` and ``verified`` off the same shape
every time.

**Naming note** (documented here rather than left implicit, since the SPEC
overloads the word "source"): the SPEC's entry shape names a field
``source`` meaning *where to install this from* — a container image or a
URL. The SPEC's REST endpoint (``/api/market/search?q=&source=``) filters
by a *different* axis: which of palaia's data sources (curated index /
manual) produced the listing. Implementing both under one field name would
make either the entry shape or the query semantics silently wrong, so this
module keeps them as two distinct fields — ``source`` (the install
locator, exactly as deliverable #2 specifies) and ``provenance`` (official |
curated | manual, always present per deliverable #4, and exactly the value
deliverable #3 assigns manual entries: ``provenance: manual``). The
REST layer's ``?source=`` query parameter filters on ``provenance`` — see
:mod:`palaia_hub.market.api` — which is the literal least-deviation
reading of "the same entry shape regardless of source" while keeping the
per-entry install locator unambiguous.

The official MCP registry is no source (owner decision 2026-12-12, see
SPEC-303): no listing from it, no ``registry`` provenance and no
``registry_ref`` locator.

``provenance`` says who stands behind a listing (owner decision 2026-12-23,
SPEC-303): ``official`` for palaia's own add-ons from its signed catalog
(bundled or loaded online), ``curated`` for an index the owner configured,
``manual`` for an entry added by hand. palaia vouches only for its official
add-ons, so ``verified`` is true for ``official`` entries alone, whatever a
configured index says about its own.

An entry's texts are English; ``translations`` holds them in the hub's other
languages (:mod:`palaia_hub.market.localize`). The field is read from a
catalog but never serialized: every REST answer carries the entry already
put into the language of the request.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

EntryKind = Literal["remote", "container", "mcpb", "skill", "plugin"]
#: How a container add-on takes palaia's network route (SPEC-709): ``env``
#: the proxy variables, ``settings`` its own route settings (``ROUTE``,
#: ``PROXY_URL``, ``PROXY_USERNAME``, ``PROXY_PASSWORD``), ``ignored``
#: known not to honour the variables (it gets them all the same, and still
#: has no other way out).
NetworkRouteMode = Literal["env", "settings", "ignored"]
Provenance = Literal["official", "curated", "manual"]
SourceLocatorType = Literal["image", "url"]
#: The source locator rc15 and earlier accepted for a registry listing. A
#: stored entry (a manual row, a curated index or its last verified copy on
#: disk) may still carry it; such an entry is left out on read rather than
#: failing the whole marketplace (rc16 review).
ABOLISHED_LOCATOR = "registry_ref"


def is_abolished_entry(raw: Any) -> bool:
    """Whether a stored entry points at a listing of the official MCP
    registry, which palaia no longer offers (owner decision 2026-12-12,
    SPEC-303)."""
    source = raw.get("source") if isinstance(raw, dict) else None
    return isinstance(source, dict) and source.get("type") == ABOLISHED_LOCATOR


class SourceLocator(BaseModel):
    """Where to actually install this entry from."""

    model_config = ConfigDict(extra="forbid")

    type: SourceLocatorType
    value: str


class ContainerRuntime(BaseModel):
    """How palaia reaches a ``container`` add-on once it runs (ADR-008 Decision 4).

    A container add-on is a long-running MCP server over streamable HTTP.
    ``port`` and ``path`` say where; ``web_port`` is an optional second
    port serving a web view (the browser's screen), which the hub only
    ever proxies behind the owner's dashboard sign-in.
    """

    model_config = ConfigDict(extra="forbid")

    port: int = Field(ge=1, le=65535)
    path: str = Field(default="/mcp", pattern=r"^/[A-Za-z0-9._~/-]*$", max_length=200)
    web_port: int | None = Field(default=None, ge=1, le=65535)
    #: The memory limit it needs, in MiB (#1351); ``None``: 1 GiB.
    memory_mb: int | None = Field(default=None, ge=128, le=4096)


class OptionTranslation(BaseModel):
    """One choice of an ``ordered-list`` setting in another language."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    description: str | None = None


class FieldTranslation(BaseModel):
    """One ``config_schema`` property in another language."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = None
    description: str | None = None
    #: By option ``value`` (an ``ordered-list`` setting's choices).
    options: dict[str, OptionTranslation] = Field(default_factory=dict)


class EntryTranslation(BaseModel):
    """An entry's texts in one other language; what is missing stays English."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    one_liner: str | None = None
    data_note: str | None = None
    #: By ``config_schema`` property name.
    config: dict[str, FieldTranslation] = Field(default_factory=dict)


class MarketEntry(BaseModel):
    """The merged shape every ``/api/market/*`` response uses."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    one_liner: str
    kind: EntryKind
    source: SourceLocator
    config_schema: dict[str, Any] | None = None
    permissions: list[str] = Field(default_factory=list)
    #: Where a ``container`` entry serves MCP; required to install one.
    container: ContainerRuntime | None = None
    #: How a ``container`` add-on takes the network route (SPEC-709).
    network_route: NetworkRouteMode = "env"
    maintainer: str
    verified: bool
    #: Which data source produced this listing. Always
    #: present (SPEC-303 deliverable #4) — see the module docstring.
    provenance: Provenance
    #: What the add-on keeps on this server, in a few words ("your portfolio
    #: and watchlists"); the dashboard names it where data could be lost.
    data_note: str | None = None
    #: The texts in other languages, by language code. Read from a catalog,
    #: never sent: answers carry the entry already localized.
    translations: dict[str, EntryTranslation] = Field(default_factory=dict, exclude=True)


class ManualEntryCreate(BaseModel):
    """Body of a ``POST /api/market/manual`` request (deliverable #3)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    one_liner: str
    kind: EntryKind
    source: SourceLocator
    config_schema: dict[str, Any] | None = None
    permissions: list[str] = Field(default_factory=list)
    container: ContainerRuntime | None = None
    maintainer: str


__all__ = [
    "ABOLISHED_LOCATOR",
    "ContainerRuntime",
    "EntryKind",
    "EntryTranslation",
    "FieldTranslation",
    "ManualEntryCreate",
    "MarketEntry",
    "NetworkRouteMode",
    "OptionTranslation",
    "Provenance",
    "SourceLocator",
    "SourceLocatorType",
    "is_abolished_entry",
]
