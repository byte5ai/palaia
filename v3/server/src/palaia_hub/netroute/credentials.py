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
closed. (1) and (3) are one database transaction each, and (3) runs only
once the hub's own loader reads the new address back from the file.

Nothing but the tables decides which credential an address has. The copy is
read once: at the first start on a home without them. What an earlier version
writes there later is never taken, since it does not say for which address;
where it differs, the address has no credential and the owner is asked for it
(:meth:`RouteCredentials.settle`).
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import yaml

from ..i18n import Text, define_messages
from ..state import fs as state_fs
from ..upstream.secrets import (
    RouteCredentialConflict,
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
            "needs_revision": (
                "This password or key belongs to one proxy address or exit node, so it is "
                "saved or removed only for the one you saw. Load the network route settings "
                "and send their revision along."
            ),
            "config_twice": (
                "The network section is in config.yaml more than once, so it is unclear which "
                "one counts, and nothing was saved. Open config.yaml in palaia's data folder, "
                "keep one network section, and save again."
            ),
            "config_unclear": (
                "palaia cannot safely change the network section in config.yaml the way the "
                "file is written now, so nothing was saved. Open config.yaml in palaia's data "
                "folder, correct it, and save again."
            ),
            "config_not_saved": (
                "config.yaml does not hold the new network route after saving, so palaia keeps "
                "using the previous one. Open config.yaml in palaia's data folder, check its "
                "network section, and save again."
            ),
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
            "needs_revision": (
                "Dieses Passwort oder dieser Schlüssel gehört zu genau einer Proxy-Adresse "
                "oder einem Exit-Node und wird deshalb nur für die Angabe gespeichert oder "
                "entfernt, die du gesehen hast. Lade die Einstellungen der Netzwerkroute und "
                "schick ihre Revision (revision) mit."
            ),
            "config_twice": (
                "Der Abschnitt network steht mehrfach in config.yaml. Damit ist unklar, "
                "welcher gilt, und es wurde nichts gespeichert. Öffne config.yaml im "
                "Datenordner von palaia, behalte einen Abschnitt network und speichere noch "
                "einmal."
            ),
            "config_unclear": (
                "So wie config.yaml jetzt geschrieben ist, kann palaia den Abschnitt network "
                "nicht sicher ändern; deshalb wurde nichts gespeichert. Öffne config.yaml im "
                "Datenordner von palaia, korrigiere die Datei und speichere noch einmal."
            ),
            "config_not_saved": (
                "config.yaml enthält die neue Netzwerkroute nach dem Speichern nicht; palaia "
                "verwendet deshalb weiter die bisherige. Öffne config.yaml im Datenordner von "
                "palaia, prüfe den Abschnitt network und speichere noch einmal."
            ),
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
            "needs_revision": (
                "Esta contraseña o clave pertenece a una sola dirección de proxy o a un solo "
                "nodo de salida, así que solo se guarda o se quita para los datos que has "
                "visto. Carga los ajustes de la ruta de red y envía también su revisión "
                "(revision)."
            ),
            "config_twice": (
                "La sección network aparece más de una vez en config.yaml, así que no está "
                "claro cuál cuenta y no se guardó nada. Abre config.yaml en la carpeta de "
                "datos de palaia, deja una sola sección network y guarda de nuevo."
            ),
            "config_unclear": (
                "Tal como está escrito ahora config.yaml, palaia no puede cambiar la sección "
                "network de forma segura, así que no se guardó nada. Abre config.yaml en la "
                "carpeta de datos de palaia, corrígelo y guarda de nuevo."
            ),
            "config_not_saved": (
                "config.yaml no contiene la nueva ruta de red después de guardar, así que "
                "palaia sigue usando la anterior. Abre config.yaml en la carpeta de datos de "
                "palaia, revisa la sección network y guarda de nuevo."
            ),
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
            "needs_revision": (
                "Ce mot de passe ou cette clé appartient à une seule adresse de proxy ou à un "
                "seul nœud de sortie ; il n'est donc enregistré ou supprimé que pour les "
                "données que tu as vues. Charge les réglages de la route réseau et envoie "
                "aussi leur révision (revision)."
            ),
            "config_twice": (
                "La section network figure plusieurs fois dans config.yaml ; on ne sait donc "
                "pas laquelle compte, et rien n'a été enregistré. Ouvre config.yaml dans le "
                "dossier de données de palaia, garde une seule section network et enregistre à "
                "nouveau."
            ),
            "config_unclear": (
                "Tel que config.yaml est écrit, palaia ne peut pas modifier la section network "
                "sans risque ; rien n'a donc été enregistré. Ouvre config.yaml dans le dossier "
                "de données de palaia, corrige-le et enregistre à nouveau."
            ),
            "config_not_saved": (
                "config.yaml ne contient pas la nouvelle route réseau après l'enregistrement ; "
                "palaia continue donc d'utiliser la précédente. Ouvre config.yaml dans le "
                "dossier de données de palaia, vérifie la section network et enregistre à "
                "nouveau."
            ),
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
            "needs_revision": (
                "Questa password o chiave appartiene a un solo indirizzo del proxy o a un solo "
                "nodo di uscita, quindi viene salvata o rimossa solo per i dati che hai visto. "
                "Carica le impostazioni del percorso di rete e invia anche la loro revisione "
                "(revision)."
            ),
            "config_twice": (
                "La sezione network compare più di una volta in config.yaml, quindi non è "
                "chiaro quale valga e non è stato salvato nulla. Apri config.yaml nella "
                "cartella dei dati di palaia, lascia una sola sezione network e salva di nuovo."
            ),
            "config_unclear": (
                "Per come è scritto ora config.yaml, palaia non può modificare la sezione "
                "network in modo sicuro, quindi non è stato salvato nulla. Apri config.yaml "
                "nella cartella dei dati di palaia, correggilo e salva di nuovo."
            ),
            "config_not_saved": (
                "Dopo il salvataggio config.yaml non contiene il nuovo percorso di rete, "
                "quindi palaia continua a usare quello precedente. Apri config.yaml nella "
                "cartella dei dati di palaia, controlla la sezione network e salva di nuovo."
            ),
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


class StaleSettings(RouteChangeRefused, RouteCredentialConflict):
    """The settings, or a credential of theirs, changed since the caller
    read them."""

    def __init__(self) -> None:
        super().__init__(_T.later("stale"))


class RevisionNeeded(RouteChangeRefused, RouteCredentialConflict):
    """A credential on its own, without the settings the caller saw."""

    def __init__(self) -> None:
        super().__init__(_T.later("needs_revision"))


class ConfigFileUnclear(RouteChangeRefused):
    """``config.yaml`` cannot be changed so that the new settings hold.
    ``twice``: it has the section more than once."""

    def __init__(self, *, twice: bool = False) -> None:
        super().__init__(_T.later("config_twice" if twice else "config_unclear"))


class ConfigFileNotSaved(RouteChangeRefused):
    """``config.yaml`` was written and still says something else."""

    def __init__(self) -> None:
        super().__init__(_T.later("config_not_saved"))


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


def _has_address(name: str, settings: NetworkSettings) -> bool:
    return _address(name, settings)[0] is not None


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
    #: What the old address had, and whether the owner was asked for it.
    before: str | None
    asked_before: bool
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

    def asked(self, name: str) -> bool:
        """Whether the owner has to enter the credential ``name`` again: an
        earlier version left one here that was not taken."""
        try:
            return self._store.route_credential_state(name).asked
        except Exception:  # noqa: BLE001 - only a hint
            logger.exception("cannot read the state of the route credential %s", name)
            return False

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
            if value is not None and not _has_address(name, new):
                raise NoAddressForCredential(name)
            owner = owner_only.get(name, False)
            if not given and self._store.is_held(name) and not owner:
                # Not known to be the route's (#986): not touched.
                continue
            had = stored.values.get(before)
            moves.append(Move(name, before, after, value, had, stored.asked, owner))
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
                asked=m.asked_before,
            ),
        )

    def _write(self, moves: list[Move], step: Any) -> None:
        if moves:
            self._store.write_route_credentials([step(move) for move in moves])

    # ------------------------------------------------------------ a start

    def settle(self, settings: NetworkSettings) -> bool:
        """Bring each credential in line with the address in ``config.yaml``:
        finish what a process end cut off, and leave no copy that differs
        from the address's own row. ``False`` while one cannot be decided.

        On a home without the tables this is the first start: the copy is
        what an earlier version stored for its one address, and it is taken
        over. That happens once, in the transaction that makes the tables.
        """
        states = {name: self._store.route_credential_state(name) for name in ROUTE_SECRETS}
        # Not known to be the route's (#986), or not readable now.
        undecided = {
            name
            for name, stored in states.items()
            if self._store.is_held(name) or (stored.public_stored and stored.public is None)
        }
        if not all(stored.has_tables for stored in states.values()):
            if undecided:
                return False
            writes = [self._first(name, settings, stored) for name, stored in states.items()]
        else:
            writes = [
                write
                for name, stored in states.items()
                if name not in undecided
                and (write := self._settled(name, settings, stored)) is not None
            ]
        if writes:
            self._store.write_route_credentials(writes)
        for write in writes:
            if write.asked and not states[write.name].asked:
                logger.warning(
                    "the stored %s is not known to belong to the address in config.yaml, so it "
                    "is not used; enter it again under Settings › Network route",
                    write.name,
                )
        return not undecided

    def _first(
        self, name: str, settings: NetworkSettings, stored: RouteCredentialState
    ) -> RouteCredentialWrite:
        value = stored.public
        if value is not None and self._legacy.wrote(name, self._store):
            value = None
        return RouteCredentialWrite(
            name,
            put={} if value is None else {address_key(name, settings): value},
            keep=frozenset(),
            public=value,
            change_open=False,
            asked=value != stored.public and _has_address(name, settings),
        )

    @staticmethod
    def _settled(
        name: str, settings: NetworkSettings, stored: RouteCredentialState
    ) -> RouteCredentialWrite | None:
        """What to write so that the copy is the row of ``address`` or not
        there; ``None``: nothing."""
        if stored.change_open is None and not stored.values and not stored.public_stored:
            return None
        address = address_key(name, settings)
        if address in stored.values and stored.values[address] is None:
            if stored.public_stored or stored.change_open is not True:
                return RouteCredentialWrite(name, {}, None, None, True)
            return None
        value, asked = stored.values.get(address), stored.asked
        if stored.public is not None and stored.public != value:
            # An earlier version stored it since, for an address it does not
            # name: neither this one nor the row is known to be right.
            value, asked = None, _has_address(name, settings)
        elif stored.public is None and stored.change_open is False:
            # The copy was there: an earlier version removed the credential.
            value = None
        kept = frozenset({address} if value is not None else set(stored.values) - {address})
        if (
            value == stored.public
            and stored.change_open is False
            and asked == stored.asked
            and kept == set(stored.values)
        ):
            return None
        return RouteCredentialWrite(name, {}, kept, value, False, asked=asked)

    def forget_test_build(self) -> None:
        """Remove what only the rc24 test builds read."""
        self._legacy.remove()


class _TestBuildHome:
    """The signs that a test build of rc24 ran on a home without the
    credential tables. Those builds could pair a stored credential with
    another address and record that as right, so nothing they left is taken
    over; the owner is asked instead.

    They kept ids of the credentials in ``network-credentials.json`` (at
    first in ``config.yaml``) and stored a new credential as
    ``<name>.staged`` until its address was written. A ``….staged`` secret
    may be a person's own: only its name counts, its value is never read,
    and it is never written or deleted.
    """

    FILENAME = "network-credentials.json"

    def __init__(self, home: Path) -> None:
        self._path = home / self.FILENAME
        self._config_path = home / "config.yaml"

    def wrote(self, name: str, store: CredentialStore) -> bool:
        if state_fs.kind_of(self._path) not in (None, "missing"):
            return True
        try:
            section = network_section(self._config_path)
        except Exception:  # noqa: BLE001 - unknown is not "no"
            logger.warning("config.yaml cannot be read; no route credential is taken over")
            return True
        return (
            any(field in section for field in LEGACY_ID_FIELDS)
            or store.info(f"{name}.staged") is not None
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
    "ConfigFileNotSaved",
    "ConfigFileUnclear",
    "CredentialDecisionNeeded",
    "CredentialStore",
    "Move",
    "NoAddressForCredential",
    "RevisionNeeded",
    "RouteChangeRefused",
    "RouteCredentials",
    "StaleSettings",
    "address_key",
    "network_section",
    "said_both_ways",
]
