"""The network route's credentials, each stored with its address (SPEC-709
"Consistency").

A proxy password belongs to one proxy address and user name, a Tailscale
auth key to one exit node. Each is stored in the secret store's own table
under exactly that address (:func:`address_key`) and is found only through
it: the route asks for the credential of the address in ``config.yaml`` and
gets that one or none. So whatever is missing, damaged, old or half written,
the worst outcome is "no credential for this address"; another address's
credential is never an answer.

The secrets ``network-proxy-password`` and ``network-tailscale-auth-key`` are
copies: what the owner sees in the list of secrets, and what palaia up to
3.0.0-rc23 reads after a downgrade. The route never uses them. That version
pairs them with whatever address ``config.yaml`` holds, so a copy is taken
away before the address changes and written after it.

A save writes, in this order: (1) the new address's row next to the old
one's, the copy taken away, the change marked open; (2) ``config.yaml``;
(3) the copy of the new address's row, the other rows gone, the change
closed. (1) and (3) are one database transaction each.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import TypeAdapter

from ..i18n import Text, define_messages
from ..state import fs as state_fs
from ..state.errors import StateError
from ..upstream.secrets import (
    RouteCredentialState,
    RouteCredentialWrite,
    SecretInfo,
    SecretStoreError,
)
from .common import PROXY_PASSWORD_SECRET, ROUTE_SECRETS, TAILSCALE_AUTH_KEY_SECRET
from .settings import LEGACY_ID_FIELDS, NetworkSettings

logger = logging.getLogger(__name__)

_T = define_messages(
    "netroute",
    {
        "en": {
            "decide_password": (
                "A password is saved for the proxy address and user name used until now, and it "
                "is not sent to another one. Enter the password for the new ones, or choose "
                "that they need none."
            ),
            "decide_auth_key": (
                "A Tailscale auth key is saved for the exit node used until now. Enter an auth "
                "key for the new one, or choose to go on without one."
            ),
            "password_needs_address": (
                "Set the proxy address first; its password is saved together with it."
            ),
            "auth_key_needs_exit_node": (
                "Set the exit node first; its Tailscale auth key is saved together with it."
            ),
            "stale": (
                "The network route was changed since this page was loaded, so nothing was "
                "saved. Load the current settings and make your change again."
            ),
            "both": "Send either a new credential or its removal, not both.",
        },
        "de": {
            "decide_password": (
                "Für die bisherige Proxy-Adresse mit ihrem Benutzernamen ist ein Passwort "
                "gespeichert, und das wird an keine andere geschickt. Gib das Passwort für die "
                "neuen Angaben ein oder wähle, dass sie keins brauchen."
            ),
            "decide_auth_key": (
                "Für den bisherigen Exit-Node ist ein Tailscale-Auth-Key gespeichert. Gib einen "
                "Auth-Key für den neuen ein oder wähle, ohne einen weiterzumachen."
            ),
            "password_needs_address": (
                "Leg zuerst die Proxy-Adresse fest; ihr Passwort wird zusammen mit ihr gespeichert."
            ),
            "auth_key_needs_exit_node": (
                "Leg zuerst den Exit-Node fest; sein Tailscale-Auth-Key wird zusammen mit ihm "
                "gespeichert."
            ),
            "stale": (
                "Die Netzwerkroute wurde geändert, seit diese Seite geladen wurde; deshalb "
                "wurde nichts gespeichert. Lade die aktuellen Einstellungen und nimm deine "
                "Änderung noch einmal vor."
            ),
            "both": "Schick entweder neue Zugangsdaten oder ihre Entfernung, nicht beides.",
        },
        "es": {
            "decide_password": (
                "Hay una contraseña guardada para la dirección del proxy y el usuario "
                "anteriores, y no se envía a otros. Introduce la contraseña de los nuevos o "
                "indica que no necesitan ninguna."
            ),
            "decide_auth_key": (
                "Hay una clave de autenticación de Tailscale guardada para el nodo de salida "
                "anterior. Introduce una clave para el nuevo o elige seguir sin ninguna."
            ),
            "password_needs_address": (
                "Indica primero la dirección del proxy; su contraseña se guarda junto con ella."
            ),
            "auth_key_needs_exit_node": (
                "Indica primero el nodo de salida; su clave de autenticación de Tailscale se "
                "guarda junto con él."
            ),
            "stale": (
                "La ruta de red cambió desde que se cargó esta página, así que no se guardó "
                "nada. Carga los ajustes actuales y vuelve a hacer tu cambio."
            ),
            "both": "Envía una credencial nueva o su eliminación, no ambas.",
        },
        "fr": {
            "decide_password": (
                "Un mot de passe est enregistré pour l'adresse du proxy et le nom "
                "d'utilisateur précédents, et il n'est envoyé à aucun autre. Saisis le mot de "
                "passe des nouveaux, ou indique qu'ils n'en ont pas besoin."
            ),
            "decide_auth_key": (
                "Une clé d'authentification Tailscale est enregistrée pour le nœud de sortie "
                "précédent. Saisis une clé pour le nouveau, ou choisis de continuer sans clé."
            ),
            "password_needs_address": (
                "Indique d'abord l'adresse du proxy ; son mot de passe est enregistré avec elle."
            ),
            "auth_key_needs_exit_node": (
                "Indique d'abord le nœud de sortie ; sa clé d'authentification Tailscale est "
                "enregistrée avec lui."
            ),
            "stale": (
                "La route réseau a changé depuis le chargement de cette page, rien n'a donc "
                "été enregistré. Charge les réglages actuels et refais ta modification."
            ),
            "both": "Envoie soit un nouvel identifiant, soit sa suppression, pas les deux.",
        },
        "it": {
            "decide_password": (
                "Per l'indirizzo del proxy e il nome utente usati finora è salvata una "
                "password, che non viene inviata ad altri. Inserisci la password dei nuovi "
                "oppure indica che non ne serve una."
            ),
            "decide_auth_key": (
                "Per il nodo di uscita usato finora è salvata una chiave di autenticazione "
                "Tailscale. Inserisci una chiave per quello nuovo oppure scegli di continuare "
                "senza."
            ),
            "password_needs_address": (
                "Imposta prima l'indirizzo del proxy; la sua password viene salvata insieme ad "
                "esso."
            ),
            "auth_key_needs_exit_node": (
                "Imposta prima il nodo di uscita; la sua chiave di autenticazione Tailscale "
                "viene salvata insieme ad esso."
            ),
            "stale": (
                "Il percorso di rete è cambiato da quando questa pagina è stata caricata, "
                "quindi non è stato salvato nulla. Carica le impostazioni attuali e ripeti la "
                "modifica."
            ),
            "both": "Invia una nuova credenziale oppure la sua rimozione, non entrambe.",
        },
    },
)


class RouteChangeRefused(SecretStoreError):
    """A change of the network route palaia does not make; nothing changed.
    Its message says what to do and never holds a value."""


class CredentialDecisionNeeded(RouteChangeRefused):
    """The address changes while a credential is stored for the old one,
    and the request does not say what becomes of it."""

    def __init__(self, name: str) -> None:
        super().__init__(
            _T.later("decide_password" if name == PROXY_PASSWORD_SECRET else "decide_auth_key")
        )
        self.name = name


class NoAddressForCredential(RouteChangeRefused):
    """A credential without the address it would belong to."""

    def __init__(self, name: str) -> None:
        super().__init__(
            _T.later(
                "password_needs_address"
                if name == PROXY_PASSWORD_SECRET
                else "auth_key_needs_exit_node"
            )
        )


class StaleSettings(RouteChangeRefused):
    """The settings changed since the caller read them."""

    def __init__(self) -> None:
        super().__init__(_T.later("stale"))


def said_both_ways() -> Text:
    return _T.later("both")


class CredentialStore(Protocol):
    """The secret store, as far as the route credentials need it."""

    def route_credential(self, name: str, address: str) -> str | None: ...

    def route_credential_state(self, name: str) -> RouteCredentialState: ...

    def write_route_credentials(self, writes: list[RouteCredentialWrite]) -> None: ...

    def is_held(self, name: str) -> bool: ...

    def info(self, name: str) -> SecretInfo | None: ...


def _address(name: str, settings: NetworkSettings) -> list[str | None]:
    if name == PROXY_PASSWORD_SECRET:
        return [settings.proxy_url, settings.proxy_username]
    if name == TAILSCALE_AUTH_KEY_SECRET:
        return [settings.tailscale_exit_node]
    raise ValueError(f"{name} is not a route credential")


def address_key(name: str, settings: NetworkSettings) -> str:
    """What the credential ``name`` of ``settings`` belongs to, hashed: the
    proxy's address and user name, or the exit node."""
    canonical = json.dumps([name, *_address(name, settings)], ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Move:
    """What a change does to one credential."""

    name: str
    old: str
    new: str
    #: The credential of the new address; ``None``: none.
    value: str | None
    #: What the old address had.
    before: str | None
    owner_only: bool


class RouteCredentials:
    """The route credentials of one home. Every write runs under the network
    service's lock."""

    def __init__(self, store: CredentialStore, home: Path) -> None:
        self._store = store
        self._legacy = _TestBuildHome(home)

    def value(self, name: str, settings: NetworkSettings) -> str | None:
        """The credential ``name`` stored for the address in ``settings``."""
        try:
            return self._store.route_credential(name, address_key(name, settings))
        except Exception:  # noqa: BLE001 - unreadable is as good as none
            logger.exception("cannot read the route credential %s", name)
            return None

    # ------------------------------------------------------------- a save

    def plan(
        self,
        old: NetworkSettings,
        new: NetworkSettings,
        credentials: Mapping[str, str | None],
        owner_only: Mapping[str, bool],
    ) -> list[Move]:
        """What changing ``old`` to ``new`` with ``credentials`` (``None`` as
        a value: none from now on) does to each credential.

        Raises :class:`RouteChangeRefused` when an address changes and the
        change does not say what becomes of its credential.
        """
        moves = []
        for name in ROUTE_SECRETS:
            before, after = address_key(name, old), address_key(name, new)
            given = name in credentials
            if not given and before == after:
                continue
            stored = self._store.route_credential_state(name)
            if not given and stored.values.get(before) is not None:
                raise CredentialDecisionNeeded(name)
            value = credentials.get(name)
            if value is not None and not _address(name, new)[0]:
                raise NoAddressForCredential(name)
            owner = owner_only.get(name, False)
            if not given and self._store.is_held(name) and not owner:
                # Not known to be the route's (#986): not touched.
                continue
            moves.append(Move(name, before, after, value, stored.values.get(before), owner))
        return moves

    def begin(self, moves: list[Move]) -> None:
        """Step 1: the new address's credential next to the old one's, and
        no copy an earlier version could pair with the wrong address."""
        self._write(
            moves,
            lambda m: RouteCredentialWrite(
                m.name,
                put={} if m.value is None else {m.new: m.value},
                keep=frozenset({m.old} - {m.new}),
                public=None,
                change_open=True,
                owner_only=m.owner_only,
            ),
        )

    def finish(self, moves: list[Move]) -> None:
        """Step 3: ``config.yaml`` holds the new address."""
        self._write(
            moves,
            lambda m: RouteCredentialWrite(
                m.name,
                put={} if m.value is None else {m.new: m.value},
                keep=frozenset(),
                public=m.value,
                change_open=False,
                owner_only=m.owner_only,
            ),
        )

    def undo(self, moves: list[Move]) -> None:
        """``config.yaml`` still holds the old address: back to its credential."""
        self._write(
            moves,
            lambda m: RouteCredentialWrite(
                m.name,
                put={} if m.before is None else {m.old: m.before},
                # One that could not be read stays as it is.
                keep=frozenset({m.old} - {m.new}),
                public=m.before,
                change_open=False,
                owner_only=m.owner_only,
            ),
        )

    def _write(self, moves: list[Move], step: Any) -> None:
        if moves:
            self._store.write_route_credentials([step(move) for move in moves])

    # ------------------------------------------------------------ a start

    def settle(self, settings: NetworkSettings, route_key: str) -> bool:
        """Bring each credential in line with the address in ``config.yaml``:
        finish what a process end cut off, take over what an earlier version
        stored, and leave no copy that belongs to another address. ``False``
        while one cannot be decided."""
        writes = []
        settled = True
        for name in ROUTE_SECRETS:
            stored = self._store.route_credential_state(name)
            if self._store.is_held(name) or (stored.public_stored and stored.public is None):
                # Not known to be the route's (#986), or not readable now.
                settled = False
                continue
            if stored.change_open is None and not stored.values and not stored.public_stored:
                continue  # Nothing was ever stored: nothing to bring in line.
            address = address_key(name, settings)
            if address in stored.values and stored.values[address] is None:
                if stored.public_stored or stored.change_open is not True:
                    writes.append(RouteCredentialWrite(name, {}, None, None, True))
                continue
            write = self._settled(name, address, stored, settings, route_key)
            if (
                write.put
                or write.public != stored.public
                or stored.change_open is not False
                or (write.keep is not None and write.keep != set(stored.values))
            ):
                writes.append(write)
        if writes:
            self._store.write_route_credentials(writes)
        return settled

    def _settled(
        self,
        name: str,
        address: str,
        stored: RouteCredentialState,
        settings: NetworkSettings,
        route_key: str,
    ) -> RouteCredentialWrite:
        own, public = stored.values.get(address), stored.public
        others = {value for a, value in stored.values.items() if a != address}
        if stored.change_open is None:
            # From before the credentials had a table of their own.
            taken = public is not None and self._legacy.allows(
                name, settings, public, route_key, self._store
            )
            value = public if taken else None
        elif stored.change_open:
            # Cut off between two steps: the address in use has its own row.
            value = own
        elif public is None:
            # The copy was there: an earlier version removed the credential.
            value = None
        elif public == own or public in others or None in others:
            # Another address's (an earlier version changed only the
            # address), or perhaps so: a row that cannot be read.
            value = own
        else:
            # An earlier version stored it since, with this address.
            value = public
        if public is not None and value != public:
            logger.warning(
                "the stored %s is not known to belong to the address in config.yaml, so it is "
                "not used; enter it again under Settings › Network route",
                name,
            )
        if value is None:
            kept = frozenset(a for a in stored.values if a != address)
            return RouteCredentialWrite(name, {}, kept, None, False)
        if value == own:
            return RouteCredentialWrite(name, {}, frozenset({address}), value, False)
        return RouteCredentialWrite(name, {address: value}, frozenset({address}), value, False)

    def forget_test_build(self) -> None:
        """Remove what only the rc24 test builds read."""
        self._legacy.remove()


class _TestBuildHome:
    """What rc24 test builds kept about the route credentials, read once to
    decide whether the stored one belongs to the current address.

    They recorded a keyed hash of each credential for the address it
    belongs to, in ``network-credentials.json`` (at first in
    ``config.yaml``), and stored a new one as ``<name>.staged`` until the
    address was written. Only a credential whose hash is recorded for the
    current address is taken over. A ``….staged`` secret may be a person's
    own: its name counts as a sign of an unfinished change, its value is
    never read, and it is never written or deleted.
    """

    FILENAME = "network-credentials.json"
    _WHAT = "the ids an rc24 test build kept of the route credentials"
    _FIELDS = dict(zip(ROUTE_SECRETS, LEGACY_ID_FIELDS, strict=True))
    _ENTRIES: TypeAdapter[dict[str, dict[str, str]]] = TypeAdapter(dict[str, dict[str, str]])

    def __init__(self, home: Path) -> None:
        self._path = home / self.FILENAME
        self._config_path = home / "config.yaml"

    def ids_in_config(self) -> dict[str, Any]:
        """The ids the first test builds wrote to ``config.yaml``."""
        section = network_section(self._config_path)
        return {field: section[field] for field in LEGACY_ID_FIELDS if field in section}

    def allows(
        self,
        name: str,
        settings: NetworkSettings,
        value: str,
        route_key: str,
        store: CredentialStore,
    ) -> bool:
        """Whether the stored ``value`` may be taken for ``settings``."""
        recorded: Any
        try:
            raw = state_fs.read_bytes(self._path, self._WHAT)
            entries = {} if raw is None else self._ENTRIES.validate_json(raw)
            in_config = self.ids_in_config()
        except (StateError, OSError, ValueError, yaml.YAMLError):
            logger.warning("%s cannot be read; no route credential is taken over", self._path)
            return False
        if entries:
            address = [settings.proxy_url, settings.proxy_username, settings.tailscale_exit_node]
            key = hashlib.sha256(json.dumps(address).encode("ascii")).hexdigest()
            recorded = entries.get(key, {}).get(self._FIELDS[name])
        elif in_config:
            recorded = in_config.get(self._FIELDS[name])
        else:
            # Written by rc23 or earlier, which keeps one address and one
            # credential, unless a change of a test build was left open.
            return store.info(f"{name}.staged") is None
        digest = hmac.new(
            bytes.fromhex(route_key),
            b"palaia-route-credential:" + value.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()[:32]
        return isinstance(recorded, str) and hmac.compare_digest(
            recorded.encode("utf-8"), digest.encode("ascii")
        )

    def remove(self) -> None:
        state_fs.sweep_staged(self._path)
        if state_fs.kind_of(self._path) not in (None, "missing"):
            state_fs.remove(self._path)


def network_section(config_path: Path) -> dict[str, Any]:
    """The ``network:`` section as ``config.yaml`` holds it now; empty when
    there is none.

    Raises:
        OSError, StateError, ValueError, yaml.YAMLError: it cannot be read.
    """
    raw = state_fs.read_bytes(config_path, "config.yaml")
    parsed = yaml.safe_load(raw.decode("utf-8")) if raw else None
    if parsed is None:
        return {}
    section = parsed.get("network") if isinstance(parsed, dict) else None
    if section is None:
        return {}
    if not isinstance(section, dict):
        raise ValueError("the network section of config.yaml is not a mapping")
    return section


__all__ = [
    "CredentialDecisionNeeded",
    "CredentialStore",
    "Move",
    "NoAddressForCredential",
    "RouteChangeRefused",
    "RouteCredentials",
    "StaleSettings",
    "address_key",
    "network_section",
    "said_both_ways",
]
