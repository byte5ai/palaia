"""palaia's official add-on catalog, loaded online and signed (issue #409).

The catalog of palaia's own add-ons (today Browser, Finance and X) is the
file ``data/starter-index.json``. It ships inside every release, and the
same file on palaia's ``main`` branch is the online catalog: every hub
loads it from :data:`OFFICIAL_CATALOG_URLS`, so a new add-on version
reaches hubs as soon as the catalog change is merged, without a palaia
release (SPEC-303, "The official catalog online").

Trust comes from the signature, not from the address. The file carries an
Ed25519 ``signature`` over its canonical JSON (the same encoding as the
curated index, :func:`~palaia_hub.market.curated.canonical_bytes`); CI
signs it with a key only GitHub Actions holds and checks that the copy on
``main`` verifies (``v3/tools/official_catalog.py``). The hub accepts a
downloaded catalog only when:

* it verifies against :data:`OFFICIAL_CATALOG_PUBLIC_KEY`, pinned here in
  code (never in ``config.yaml``, never over REST);
* every entry installs an image published by palaia
  (:data:`OFFICIAL_IMAGE_PREFIX`), so even a stolen signing key cannot
  point a hub at somebody else's image;
* its ``generated_at`` is not older than the catalog this hub already has:
  neither the copy bundled with its release nor the last online copy it
  verified. An old signed catalog replayed from a cache or a mirror would
  otherwise roll add-ons back to versions with known problems.

Any address may serve it; the hub asks them in order and takes the first
catalog that passes. When none does (no network, a refused document), the
hub keeps the newest catalog it trusts, the last verified online copy or
the bundled one, and says so in its status: the dashboard and the admin MCP
tools show where the list comes from and why it is not current. Nothing is
ever installed from a catalog that did not pass.

An entry may say which palaia version it needs (``min_hub_version``). A hub
older than that keeps the entry of its own release for that add-on (or
leaves it out, when its release has none), so an add-on version that needs
a newer hub never reaches an older one. That is decided on the raw entry,
before it is parsed, and an entry this hub cannot read is treated the same
way: one entry never costs a hub the whole catalog (issue #1363).

Hubs up to 3.1.0-rc8 do refuse the whole catalog for one entry they cannot
read, whatever its ``min_hub_version`` says, and they load the same file. So
the file on ``main`` must stay readable for them: CI loads it with every
published stable version before it is signed (``v3/tools/official_catalog.py``).

The download takes the hub's network route (SPEC-709, issue #1242): the
client is :func:`~palaia_hub.netroute.transport.routed_client`.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict

from .. import __version__
from ..config import palaia_home
from ..i18n import define_messages
from ..netroute.transport import routed_client
from ..security.files import harden_file
from ..update import _parse_version
from .cache import DiskCache
from .curated import (
    DEFAULT_MAX_BYTES,
    DEFAULT_TIMEOUT_SECONDS,
    FetchFailure,
    IndexVerificationError,
    check_index_shape,
    download_document,
    index_entries,
    load_starter_index,
    verify_index_document,
)
from .models import MarketEntry

logger = logging.getLogger("palaia_hub.market.official")

#: Where hubs load the official catalog from, in this order. Both serve the
#: file ``v3/server/src/palaia_hub/market/data/starter-index.json`` of
#: palaia's ``main`` branch: get.palaia.ai through the palaia website (once it
#: serves the name ``addons``; until then it answers 404 and the next address
#: is asked), raw GitHub directly. The path is public: never move the file.
OFFICIAL_CATALOG_URLS: tuple[str, ...] = (
    "https://get.palaia.ai/addons",
    "https://raw.githubusercontent.com/byte5ai/palaia/main/"
    "v3/server/src/palaia_hub/market/data/starter-index.json",
)

#: The Ed25519 public key (raw 32 bytes, base64) the official catalog is
#: signed with. Its private half exists only as the GitHub Actions secret
#: ``OFFICIAL_CATALOG_SIGNING_KEY`` of byte5ai/palaia (v3/tools/README.md).
OFFICIAL_CATALOG_PUBLIC_KEY = "dONu5/6u5YiF+vBAgnuTTcoFZv4nYFrF8Vcb24L9WyU="

#: Every image an official catalog entry installs is published here.
OFFICIAL_IMAGE_PREFIX = "ghcr.io/byte5ai/"

#: ``generated_at`` of an official catalog: UTC to the second, so that
#: comparing two of them as text compares them in time.
GENERATED_AT_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

#: The entry field naming the oldest palaia that may install it.
MIN_HUB_VERSION_FIELD = "min_hub_version"

DEFAULT_TTL_SECONDS = 3600.0
DEFAULT_FAILURE_TTL_SECONDS = 300.0
LAST_GOOD_RELATIVE_PATH = "market_official_catalog.json"
CACHE_RELATIVE_PATH = "market_official_cache"

#: Where the catalog in use comes from: ``online`` (loaded and verified on
#: the last check), ``saved`` (the last verified online copy, because the
#: last check failed) or ``bundled`` (the copy shipped with this release).
CatalogSource = Literal["online", "saved", "bundled"]


_T = define_messages(
    "market_official",
    {
        "en": {
            "online": (
                "palaia's official add-ons are up to date: the catalog of {generated} was "
                "loaded online and its signature checked."
            ),
            "saved": (
                "palaia could not load the current catalog of its official add-ons, so it shows "
                "the last one it loaded online, from {generated}. Newer add-on versions may be "
                "missing until it loads again."
            ),
            "bundled": (
                "palaia could not load the current catalog of its official add-ons, so it shows "
                "the catalog that came with this palaia version, from {generated}. Newer add-on "
                "versions may be missing until it loads again."
            ),
            "bundled_ok": (
                "palaia's official add-ons are up to date: the catalog of {generated} that came "
                "with this palaia version is the newest one."
            ),
            "held_back": (
                "Some add-ons stay at the version that came with this palaia version, because "
                "their newer version needs a newer palaia: {ids}."
            ),
        },
        "de": {
            "online": (
                "Die offiziellen Add-ons von palaia sind aktuell: Der Katalog vom {generated} "
                "wurde online geladen und seine Signatur geprüft."
            ),
            "saved": (
                "palaia konnte den aktuellen Katalog seiner offiziellen Add-ons nicht laden und "
                "zeigt deshalb den zuletzt online geladenen vom {generated}. Neuere Versionen "
                "von Add-ons können fehlen, bis er wieder lädt."
            ),
            "bundled": (
                "palaia konnte den aktuellen Katalog seiner offiziellen Add-ons nicht laden und "
                "zeigt deshalb den Katalog, der mit dieser palaia-Version kam, vom {generated}. "
                "Neuere Versionen von Add-ons können fehlen, bis er wieder lädt."
            ),
            "bundled_ok": (
                "Die offiziellen Add-ons von palaia sind aktuell: Der Katalog vom {generated}, "
                "der mit dieser palaia-Version kam, ist der neueste."
            ),
            "held_back": (
                "Einige Add-ons bleiben bei der Version, die mit dieser palaia-Version kam, weil "
                "ihre neuere Version ein neueres palaia braucht: {ids}."
            ),
        },
        "es": {
            "online": (
                "Los complementos oficiales de palaia están al día: el catálogo del {generated} "
                "se cargó en línea y se comprobó su firma."
            ),
            "saved": (
                "palaia no pudo cargar el catálogo actual de sus complementos oficiales, así que "
                "muestra el último que cargó en línea, del {generated}. Pueden faltar versiones "
                "más nuevas de complementos hasta que vuelva a cargar."
            ),
            "bundled": (
                "palaia no pudo cargar el catálogo actual de sus complementos oficiales, así que "
                "muestra el catálogo que vino con esta versión de palaia, del {generated}. Pueden "
                "faltar versiones más nuevas de complementos hasta que vuelva a cargar."
            ),
            "bundled_ok": (
                "Los complementos oficiales de palaia están al día: el catálogo del {generated} "
                "que vino con esta versión de palaia es el más reciente."
            ),
            "held_back": (
                "Algunos complementos se quedan en la versión que vino con esta versión de "
                "palaia, porque su versión más nueva necesita un palaia más nuevo: {ids}."
            ),
        },
        "fr": {
            "online": (
                "Les modules officiels de palaia sont à jour : le catalogue du {generated} a été "
                "chargé en ligne et sa signature vérifiée."
            ),
            "saved": (
                "palaia n'a pas pu charger le catalogue actuel de ses modules officiels ; il "
                "affiche donc le dernier chargé en ligne, du {generated}. Des versions plus "
                "récentes de modules peuvent manquer jusqu'au prochain chargement réussi."
            ),
            "bundled": (
                "palaia n'a pas pu charger le catalogue actuel de ses modules officiels ; il "
                "affiche donc le catalogue livré avec cette version de palaia, du {generated}. "
                "Des versions plus récentes de modules peuvent manquer jusqu'au prochain "
                "chargement réussi."
            ),
            "bundled_ok": (
                "Les modules officiels de palaia sont à jour : le catalogue du {generated} livré "
                "avec cette version de palaia est le plus récent."
            ),
            "held_back": (
                "Certains modules restent à la version livrée avec cette version de palaia, car "
                "leur version plus récente demande un palaia plus récent : {ids}."
            ),
        },
        "it": {
            "online": (
                "I componenti aggiuntivi ufficiali di palaia sono aggiornati: il catalogo del "
                "{generated} è stato caricato online e la sua firma verificata."
            ),
            "saved": (
                "palaia non è riuscito a caricare il catalogo attuale dei suoi componenti "
                "aggiuntivi ufficiali, quindi mostra l'ultimo caricato online, del {generated}. "
                "Le versioni più recenti dei componenti possono mancare finché non si carica "
                "di nuovo."
            ),
            "bundled": (
                "palaia non è riuscito a caricare il catalogo attuale dei suoi componenti "
                "aggiuntivi ufficiali, quindi mostra il catalogo arrivato con questa versione di "
                "palaia, del {generated}. Le versioni più recenti dei componenti possono mancare "
                "finché non si carica di nuovo."
            ),
            "bundled_ok": (
                "I componenti aggiuntivi ufficiali di palaia sono aggiornati: il catalogo del "
                "{generated} arrivato con questa versione di palaia è il più recente."
            ),
            "held_back": (
                "Alcuni componenti restano alla versione arrivata con questa versione di palaia, "
                "perché la loro versione più recente richiede un palaia più recente: {ids}."
            ),
        },
    },
)


class OfficialCatalogStatus(BaseModel):
    """Where the official add-ons on offer come from, for the dashboard and
    the admin MCP tools (``catalog`` in ``/api/market/search`` and
    ``/api/market/curated/refresh``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    #: Where the catalog in use comes from (:data:`CatalogSource`).
    source: CatalogSource
    #: ``generated_at`` of the catalog in use.
    generated_at: str
    #: Whether the last check found a catalog that passed.
    ok: bool
    #: When the hub last asked the addresses (ISO 8601, UTC); empty if never.
    checked_at: str
    #: Why the last check failed, per address; empty when it passed.
    problem: str
    #: The address the last catalog that passed came from; empty if none.
    address: str
    #: Add-ons kept at this release's version because their newer version
    #: needs a newer palaia (``min_hub_version``, or an entry this hub
    #: cannot read).
    held_back: list[str]
    #: The status in one or two sentences, in the language of the request.
    summary: str


@dataclass(frozen=True, slots=True)
class OfficialCatalogResult:
    entries: tuple[MarketEntry, ...]
    status: OfficialCatalogStatus


def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _host(url: str) -> str:
    return urlsplit(url).hostname or url


def _check_entry_policy(raw: Any) -> None:
    """Raise :class:`IndexVerificationError` unless ``raw`` installs an image
    palaia publishes."""
    if not isinstance(raw, dict):
        raise IndexVerificationError("official catalog entry is not a JSON object")
    source = raw.get("source")
    value = source.get("value") if isinstance(source, dict) else None
    if (
        not isinstance(source, dict)
        or source.get("type") != "image"
        or not isinstance(value, str)
        or not value.startswith(OFFICIAL_IMAGE_PREFIX)
    ):
        raise IndexVerificationError(
            f"official catalog entry {raw.get('id')!r} does not install an image published "
            f"under {OFFICIAL_IMAGE_PREFIX} ({source!r})"
        )
    needed = raw.get(MIN_HUB_VERSION_FIELD)
    if needed is not None and not isinstance(needed, str):
        raise IndexVerificationError(
            f"official catalog entry {raw.get('id')!r} has a {MIN_HUB_VERSION_FIELD} "
            "that is not a string"
        )


def _is_usable(raw: Any, hub_version: str) -> bool:
    """Whether a hub of ``hub_version`` can offer this entry of an online
    catalog: it does not ask for a newer hub, and this hub can read it. Asked
    in this order, because an entry for a newer hub may well have fields this
    one does not know (issue #1363)."""
    if not isinstance(raw, dict):
        return False
    if _needs_newer_hub(raw, hub_version):
        return False
    try:
        index_entries({"entries": [raw]}, provenance="official")
    except IndexVerificationError as exc:
        logger.warning("leaving out one entry of the official add-on catalog: %s", exc.reason)
        return False
    return True


def verify_official_document(
    document: dict[str, Any],
    *,
    public_key_b64: str = OFFICIAL_CATALOG_PUBLIC_KEY,
    not_older_than: str | None = None,
    hub_version: str | None = None,
) -> None:
    """Raise :class:`IndexVerificationError` naming why ``document`` is not an
    official catalog to trust: a bad signature, an entry that installs an
    image from elsewhere, or a ``generated_at`` older than ``not_older_than``
    (a rollback).

    A hub names its ``hub_version``: entries it cannot use are left out later
    and do not count here. Without it, for the check before a catalog is
    signed, every entry has to be readable."""
    check_index_shape(document, signed=True)
    generated_at = document["generated_at"]
    if not isinstance(generated_at, str) or not GENERATED_AT_PATTERN.match(generated_at):
        raise IndexVerificationError(
            f"official catalog generated_at {generated_at!r} is not UTC to the second "
            "(YYYY-MM-DDTHH:MM:SSZ)"
        )
    verify_index_document(document, public_key_b64=public_key_b64, known_generated_at=None)
    for raw in document["entries"]:
        if hub_version is None or _is_usable(raw, hub_version):
            _check_entry_policy(raw)
    if not_older_than is not None and generated_at < not_older_than:
        raise IndexVerificationError(
            f"official catalog of {generated_at} is older than the catalog this "
            f"server already has ({not_older_than}); refusing a rollback"
        )
    if hub_version is None:
        index_entries(document, provenance="official")


def _needs_newer_hub(raw: dict[str, Any], hub_version: str) -> bool:
    """Whether ``raw`` asks for a newer palaia than ``hub_version``. The check
    of a new catalog calls this by name in every published version
    (``v3/tools/catalog_on_published_hub.py``): keep the name."""
    needed = raw.get(MIN_HUB_VERSION_FIELD)
    if needed is None:
        return False
    needed_key = _parse_version(str(needed))
    own_key = _parse_version(hub_version)
    if needed_key is None or own_key is None:
        # A version this hub cannot compare is treated as "too new": the
        # safe answer is the entry of its own release.
        return True
    return needed_key > own_key


class OfficialCatalogClient:
    """Load, verify and keep the official catalog.

    Args:
        urls: the addresses to ask, in order (:data:`OFFICIAL_CATALOG_URLS`
            when ``None``). None at all serves the bundled catalog and never
            touches the network.
        public_key_b64: the pinned key (:data:`OFFICIAL_CATALOG_PUBLIC_KEY`).
        client: an ``httpx.AsyncClient`` to reuse (tests); otherwise one on
            the hub's network route is created and owned.
        last_good_path: where the last verified online copy is kept.
        hub_version: this hub's version, for ``min_hub_version``.
        bundled: returns the catalog shipped with this release.
        clock: seconds since the epoch; injectable for tests.
    """

    def __init__(
        self,
        *,
        urls: Sequence[str] | None = None,
        public_key_b64: str = OFFICIAL_CATALOG_PUBLIC_KEY,
        client: httpx.AsyncClient | None = None,
        last_good_path: Path | None = None,
        cache_dir: Path | None = None,
        ttl_seconds: float = DEFAULT_TTL_SECONDS,
        failure_ttl_seconds: float = DEFAULT_FAILURE_TTL_SECONDS,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        max_bytes: int = DEFAULT_MAX_BYTES,
        hub_version: str = __version__,
        bundled: Callable[[], dict[str, Any]] = load_starter_index,
        clock: Callable[[], float] = time.time,
    ) -> None:
        # Read when the client is made, not when this module is imported, so
        # the test suite can empty it: no address means no download at all.
        self.urls = tuple(OFFICIAL_CATALOG_URLS if urls is None else urls)
        self.public_key_b64 = public_key_b64
        self._owns_client = client is None
        # SPEC-709 / issue #1242: the download takes the hub's network route.
        self._client = client or routed_client(timeout=timeout_seconds)
        self.last_good_path = last_good_path or (palaia_home() / LAST_GOOD_RELATIVE_PATH)
        self._cache = DiskCache(cache_dir or (self.last_good_path.parent / CACHE_RELATIVE_PATH))
        self.ttl_seconds = ttl_seconds
        self.failure_ttl_seconds = failure_ttl_seconds
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes
        self.hub_version = hub_version
        self._bundled = bundled
        self._clock = clock

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    # ---------------------------------------------------------------- disk

    def _read_last_good(self) -> dict[str, Any] | None:
        """The last verified online copy, checked again: a copy that no
        longer verifies (damaged, or written for another key) is ignored."""
        try:
            document: Any = json.loads(self.last_good_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            logger.warning("the saved official add-on catalog is unreadable: %s", exc)
            return None
        if not isinstance(document, dict):
            return None
        try:
            verify_official_document(
                document, public_key_b64=self.public_key_b64, hub_version=self.hub_version
            )
        except IndexVerificationError as exc:
            logger.warning("ignoring the saved official add-on catalog: %s", exc.reason)
            return None
        return document

    def _write_last_good(self, document: dict[str, Any]) -> None:
        self.last_good_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.last_good_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(document), encoding="utf-8")
        harden_file(tmp)  # SPEC-502
        tmp.replace(self.last_good_path)
        harden_file(self.last_good_path)

    @property
    def _cache_key(self) -> str:
        return "official#" + "|".join(self.urls) + "#" + self.public_key_b64

    # ------------------------------------------------------------- results

    def _result(
        self,
        *,
        bundled: dict[str, Any],
        last_good: dict[str, Any] | None,
        outcome: dict[str, Any] | None,
    ) -> OfficialCatalogResult:
        """The newest trusted catalog, made fit for this hub, with its status."""
        ok = outcome is None or outcome.get("outcome") == "verified"
        bundled_at = str(bundled.get("generated_at", ""))
        if last_good is not None and str(last_good["generated_at"]) >= bundled_at:
            document = last_good
            source: CatalogSource = "online" if ok else "saved"
        else:
            document = bundled
            source = "bundled"

        bundled_by_id = {
            raw["id"]: raw for raw in bundled.get("entries", []) if isinstance(raw, dict)
        }
        chosen: list[dict[str, Any]] = []
        held_back: list[str] = []
        for raw in document["entries"]:
            if document is bundled or _is_usable(raw, self.hub_version):
                chosen.append(raw)
                continue
            entry_id = raw.get("id") if isinstance(raw, dict) else None
            if isinstance(entry_id, str):
                held_back.append(entry_id)
                if entry_id in bundled_by_id:
                    chosen.append(bundled_by_id[entry_id])
        entries = index_entries({**document, "entries": chosen}, provenance="official")

        generated = str(document.get("generated_at", ""))
        if source == "bundled" and ok:
            summary = _T("bundled_ok", generated=generated)
        else:
            summary = _T(source, generated=generated)
        if held_back:
            summary += " " + _T("held_back", ids=", ".join(held_back))
        status = OfficialCatalogStatus(
            source=source,
            generated_at=generated,
            ok=ok,
            checked_at=_iso(float(outcome["checked_at"])) if outcome else "",
            problem="" if ok or outcome is None else str(outcome.get("problem", "")),
            address=str(outcome.get("address", "")) if outcome else "",
            held_back=held_back,
            summary=summary,
        )
        return OfficialCatalogResult(entries=entries, status=status)

    # --------------------------------------------------------------- fetch

    async def _load_online(
        self, not_older_than: str
    ) -> tuple[dict[str, Any] | None, str, list[str]]:
        """Ask each address in order; the first catalog that passes wins.
        Returns it (or ``None``), the address it came from and the reason
        every address before it was refused."""
        problems: list[str] = []
        for url in self.urls:
            try:
                document = await download_document(
                    self._client, url, timeout=self.timeout_seconds, max_bytes=self.max_bytes
                )
                verify_official_document(
                    document,
                    public_key_b64=self.public_key_b64,
                    not_older_than=not_older_than,
                    hub_version=self.hub_version,
                )
            except FetchFailure as exc:
                problems.append(f"{_host(url)}: {exc.reason}")
            except IndexVerificationError as exc:
                logger.warning("refusing the official add-on catalog from %s: %s", url, exc.reason)
                problems.append(f"{_host(url)}: {exc.reason}")
            else:
                return document, url, problems
        return None, "", problems

    async def get(self, *, force: bool = False) -> OfficialCatalogResult:
        """The official catalog for this hub: from the TTL cache when the
        last check is recent enough, otherwise loaded and verified again.
        ``force`` asks the addresses regardless of the cache."""
        bundled = self._bundled()
        if not self.urls:
            return self._result(bundled=bundled, last_good=None, outcome=None)
        last_good = self._read_last_good()
        now = self._clock()

        cached = self._cache.get(self._cache_key)
        outcome = (
            cached.payload if cached is not None and isinstance(cached.payload, dict) else None
        )
        if not force and outcome is not None:
            age = now - cached.fetched_at if cached is not None else float("inf")
            limit = (
                self.ttl_seconds
                if outcome.get("outcome") == "verified"
                else self.failure_ttl_seconds
            )
            if age < limit:
                return self._result(bundled=bundled, last_good=last_good, outcome=outcome)

        floor = max(
            str(bundled.get("generated_at", "")),
            str(last_good["generated_at"]) if last_good is not None else "",
        )
        document, address, problems = await self._load_online(floor)
        # Read again: another fetch may have saved a newer catalog while this
        # one waited for its answer. Nothing awaits between this read and the
        # write, so no other fetch of the hub comes in between.
        last_good = self._read_last_good()
        if document is not None:
            if last_good is None or str(document["generated_at"]) >= str(last_good["generated_at"]):
                self._write_last_good(document)
                last_good = document
            outcome = {"outcome": "verified", "checked_at": now, "address": address}
        else:
            outcome = {
                "outcome": "failed",
                "checked_at": now,
                "problem": "; ".join(problems),
                "address": outcome.get("address", "") if outcome else "",
            }
            logger.warning(
                "the official add-on catalog could not be loaded: %s", outcome["problem"]
            )
        self._cache.set(self._cache_key, outcome, fetched_at=now)
        return self._result(bundled=bundled, last_good=last_good, outcome=outcome)


def bundled_catalog_result() -> OfficialCatalogResult:
    """The bundled catalog alone, for a market wired without an
    :class:`OfficialCatalogClient` (tests and scripts): no network."""
    bundled = load_starter_index()
    return OfficialCatalogResult(
        entries=index_entries(bundled, provenance="official"),
        status=OfficialCatalogStatus(
            source="bundled",
            generated_at=str(bundled.get("generated_at", "")),
            ok=True,
            checked_at="",
            problem="",
            address="",
            held_back=[],
            summary=_T("bundled_ok", generated=str(bundled.get("generated_at", ""))),
        ),
    )


__all__ = [
    "GENERATED_AT_PATTERN",
    "MIN_HUB_VERSION_FIELD",
    "OFFICIAL_CATALOG_PUBLIC_KEY",
    "OFFICIAL_CATALOG_URLS",
    "OFFICIAL_IMAGE_PREFIX",
    "CatalogSource",
    "OfficialCatalogClient",
    "OfficialCatalogResult",
    "OfficialCatalogStatus",
    "bundled_catalog_result",
    "verify_official_document",
]
