"""Credentials as the rest of the hub uses them (SPEC-705).

:class:`CredentialService` puts the store, the gateway engine, the device
registry and the backup-password check together, for the dashboard's REST
surface (:mod:`palaia_hub.credentials.api`), the devices' gateway endpoints
(:mod:`palaia_hub.credentials.http`) and the MCP tools
(:mod:`palaia_hub.credentials.tools`).

**The first credential needs a backup password.** A backup archive holds the
secret store and its key (SPEC-604), so once credentials exist every archive
is encrypted with the owner's backup password; until one is set, no
credential can be created and no value saved. The refusal carries the link to
the backup-password screen.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from pathlib import Path
from typing import Any

from .. import backup_crypto
from ..i18n import define_messages
from ..profile_generations import Generation
from ..i18n import Text
from ..startup import CREDENTIALS_PAGE, report_problem, withdraw_problem
from ..upstream.secrets import SecretStore
from .devices import DeviceDirectory, DeviceRef
from .engine import Caller, GatewayEngine, Publish, TestSeam
from .models import (
    DEFAULT_SIZE_LIMIT_MB,
    Binding,
    Credential,
    EnvVar,
    Grant,
    HeaderForm,
    QueryForm,
    Rule,
    ValueField,
)
from .presets import PRESETS, preset_binding, preset_env, single_placeholder
from .store import CredentialError, CredentialStore

logger = logging.getLogger("palaia_hub.credentials")

#: Start-up problems, put into words in the dashboard's language (issue 718).
_T = define_messages(
    "credentials.service",
    {
        "en": {
            "grants_left": (
                "Some credentials were granted to AI-app connections before palaia told "
                "connections apart, and those connections were deleted or created anew "
                "since: {grants}. They are not used until granted again. Fix: open "
                "Settings \u203a Credentials and grant them to the connections again."
            ),
        },
        "de": {
            "grants_left": (
                "Einige Zugangsdaten wurden KI-App-Verbindungen freigegeben, bevor palaia "
                "Verbindungen auseinanderhalten konnte, und diese Verbindungen wurden seitdem "
                "gelöscht oder neu angelegt: {grants}. Sie werden erst wieder genutzt, wenn du "
                "sie neu freigibst. Lösung: öffne Einstellungen \u203a Zugangsdaten und gib "
                "sie den Verbindungen wieder frei."
            ),
        },
        "es": {
            "grants_left": (
                "Algunas credenciales se concedieron a conexiones de apps de IA antes de que "
                "palaia distinguiera las conexiones, y esas conexiones se borraron o se "
                "crearon de nuevo desde entonces: {grants}. No se usan hasta que las vuelvas a "
                "conceder. Solución: abre Ajustes \u203a Credenciales y concédelas otra vez a "
                "las conexiones."
            ),
        },
        "fr": {
            "grants_left": (
                "Certains identifiants ont été accordés à des connexions d'apps d'IA avant que "
                "palaia ne distingue les connexions, et ces connexions ont depuis été "
                "supprimées ou recréées : {grants}. Ils ne servent plus tant que tu ne les "
                "accordes pas à nouveau. Solution : ouvre Réglages \u203a Identifiants et "
                "accorde-les de nouveau aux connexions."
            ),
        },
        "it": {
            "grants_left": (
                "Alcune credenziali sono state concesse a connessioni di app di AI prima che "
                "palaia distinguesse le connessioni, e da allora quelle connessioni sono state "
                "eliminate o ricreate: {grants}. Non vengono usate finché non le concedi di "
                "nuovo. Soluzione: apri Impostazioni \u203a Credenziali e concedile di nuovo "
                "alle connessioni."
            ),
        },
    },
)

#: The dashboard screen a backup password is set on (W1, SPEC-705).
BACKUP_PASSWORD_PATH = "/settings/backups"
#: The dashboard screen credentials are managed on.
CREDENTIALS_PATH = "/settings/credentials"

#: Called with the profile paths whose credential tools may have changed.
ProfilesChanged = Callable[[set[str]], Awaitable[None]]

#: Whether a profile path checks its callers' access tokens (SPEC-705
#: "Safety": the credential tools exist only where the caller is verified).
ProfileVerified = Callable[[str], bool]
ProfileGeneration = Callable[[str], str | None]


def _hub_password_is_set(home: Path) -> Callable[[], bool]:
    def check() -> bool:
        return backup_crypto.password_is_set(home)

    return check


class CredentialService:
    """Create, change, grant and use credentials."""

    def __init__(
        self,
        home: Path,
        secrets: SecretStore,
        *,
        devices: DeviceDirectory,
        publish: Publish | None = None,
        dashboard_base: str | None = None,
        password_is_set: Callable[[], bool] | None = None,
        test_seam: TestSeam | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.home = Path(home)
        self.store = CredentialStore(self.home, secrets)
        self.devices = devices
        self._base = (dashboard_base or "").rstrip("/")
        self._password_is_set = password_is_set or _hub_password_is_set(self.home)
        self.engine = GatewayEngine(
            self.store,
            publish=publish,
            dashboard_link=self.dashboard_link,
            test_seam=test_seam,
            clock=clock,
        )
        #: Set by the app once the MCP gateway exists (profile tools).
        self.on_profiles_changed: ProfilesChanged | None = None
        #: Set by the app once the MCP gateway exists: whether a profile
        #: verifies its callers. ``None`` (no gateway) checks nothing here;
        #: the tools themselves never run for an unverified caller.
        self.profile_verified: ProfileVerified | None = None
        #: Set by the app once the MCP gateway exists: the current generation
        #: of the AI-app connection at a path, ``None`` when there is none
        #: (:mod:`palaia_hub.gateway.generations`). Without a gateway there
        #: is no connection, so no profile can be granted anything.
        self.profile_generation: ProfileGeneration | None = None
        #: The start notice naming grants still to be given again (#964),
        #: and the grants it names; withdrawn once none is left (#1091).
        self._grants_left: tuple[Text, tuple[str, ...]] | None = None

    # -------------------------------------------------------------- links

    def link(self, path: str) -> str:
        return f"{self._base}{path}"

    def dashboard_link(self, name: str) -> str:
        suffix = f"?credential={name}" if name else ""
        return self.link(f"{CREDENTIALS_PATH}{suffix}")

    def backup_password_link(self) -> str:
        return self.link(BACKUP_PASSWORD_PATH)

    def backup_password_ready(self) -> bool:
        """Whether a backup password is set (no credential can be saved before)."""
        try:
            self._require_backup_password()
        except CredentialError:
            return False
        return True

    def _require_backup_password(self) -> None:
        try:
            ready = self._password_is_set()
        except Exception:  # noqa: BLE001 - an unreadable state is "not set"
            logger.warning("could not read whether a backup password is set", exc_info=True)
            ready = False
        if not ready:
            raise CredentialError(
                "backup_password_missing",
                "Set a backup password first: once credentials exist, palaia encrypts every "
                "backup with it, so a copied backup cannot give them away. Open the dashboard: "
                f"Settings › Backups ({self.backup_password_link()}).",
            )

    # -------------------------------------------------------------- shapes

    def create(
        self,
        *,
        name: str,
        preset: str,
        purpose: str = "",
        hosts: list[str] | None = None,
        path_prefixes: list[str] | None = None,
        header_name: str | None = None,
        query_param: str | None = None,
        env: list[str] | None = None,
        rules: list[Rule] | None = None,
        size_limit_mb: int | None = None,
        private_network: bool = False,
    ) -> Credential:
        """Create a credential's shape — never its value, and granted to nobody."""
        self._require_backup_password()
        chosen = PRESETS.get(preset)
        if chosen is None:
            raise CredentialError(
                "invalid", f"'preset': there is no such preset. Use one of: {', '.join(PRESETS)}."
            )
        try:
            credential = Credential(
                name=name,
                purpose=purpose,
                preset=chosen.id,
                fields=list(chosen.fields),
                binding=preset_binding(
                    chosen,
                    hosts=hosts,
                    path_prefixes=path_prefixes,
                    header_name=header_name,
                    query_param=query_param,
                    private_network=private_network,
                ),
                env=preset_env(chosen, name, env),
                rules=_numbered(rules or []),
                grants=[],
                size_limit_mb=size_limit_mb or DEFAULT_SIZE_LIMIT_MB,
            )
        except ValueError as exc:
            raise CredentialError("invalid", plain_error(exc)) from None
        return self.store.create(credential)

    def update(
        self,
        name: str,
        *,
        purpose: str | None = None,
        hosts: list[str] | None = None,
        path_prefixes: list[str] | None = None,
        header_name: str | None = None,
        query_param: str | None = None,
        env: list[str] | None = None,
        size_limit_mb: int | None = None,
        private_network: bool | None = None,
    ) -> Credential:
        current = self.store.require(name)
        data = current.model_dump()
        preset = PRESETS.get(current.preset)
        if purpose is not None:
            data["purpose"] = purpose
        if hosts is not None:
            data["binding"]["hosts"] = hosts
        if path_prefixes is not None:
            data["binding"]["path_prefixes"] = path_prefixes
        if private_network is not None:
            data["binding"]["private_network"] = private_network
        if header_name and preset is not None and preset.editable_header:
            data["binding"]["headers"][0]["name"] = header_name
        if (
            query_param
            and preset is not None
            and preset.editable_query_param
            and data["binding"]["query"] is not None
        ):
            data["binding"]["query"]["param"] = query_param
        if env is not None and (preset is None or preset.editable_env):
            # Checked with the rest below: a name that is no environment
            # variable, or one palaia needs (issue #942), is a plain refusal.
            data["env"] = [{"name": e, "placeholder": single_placeholder(name)} for e in env]
        if size_limit_mb is not None:
            data["size_limit_mb"] = size_limit_mb
        try:
            updated = Credential.model_validate(data)
        except ValueError as exc:
            raise CredentialError("invalid", plain_error(exc)) from None
        return self.store.save(updated)

    def set_values(self, name: str, values: dict[str, str]) -> Credential:
        self._require_backup_password()
        return self.store.set_values(name, values)

    async def set_grants(self, name: str, grants: Iterable[Grant]) -> Credential:
        """Replace who may use ``name``.

        A device that has since signed out may still be listed — sent back
        unchanged by a dashboard that loaded before the sign-out, which
        already took the device's grants away (:meth:`forget_device`). It is
        dropped rather than refused: refusing would block every other change
        in the same save, and a signed-out device can use nothing anyway
        (issue #953). A device id this hub never had signed in is refused. A
        profile that does not verify its callers cannot be granted anything
        (SPEC-705 "Safety").

        A profile grant is checked against the connection as it is *now*
        (SPEC-705 "Grants"): it must exist, and a grant that is not held
        already must name the generation of it the owner saw. A grant held
        for an earlier generation, or sent by a form loaded before the
        connection was deleted and created again, is refused — the new
        connection under the same path is someone else. Every stored profile
        grant carries the current generation.
        """
        current = self.store.require(name)
        unique: list[Grant] = []
        for grant in grants:
            if not any(grant.names(u) for u in unique):
                unique.append(grant)
        unique = self._current_profile_grants(current, unique)
        known = (
            {d.id for d in self.devices.list_devices()}
            if any(g.kind == "device" for g in unique)
            else set()
        )
        held = {g.id for g in current.grants if g.kind == "device"}
        gone = held | self.devices.signed_out(
            g.id for g in unique if g.kind == "device" and g.id not in known
        )
        unique = [g for g in unique if g.kind != "device" or g.id in known or g.id not in gone]
        unknown = [g.id for g in unique if g.kind == "device" and g.id not in known]
        if unknown:
            raise CredentialError(
                "invalid", "'grants': one of the devices is not signed in. Reload the page."
            )
        before = {
            g.id
            for g in current.grants
            if g.kind == "profile" and g.generation == self.profile_generation_of(g.id)
        }
        verified = self.profile_verified
        unverified = [
            g.id
            for g in unique
            if g.kind == "profile"
            and g.id not in before
            and verified is not None
            and not verified(g.id)
        ]
        if unverified:
            raise CredentialError(
                "invalid",
                "'grants': one of the AI app connections lets apps connect without an access "
                "key, so palaia cannot tell who is calling and cannot give it a credential. "
                "Fix: let it connect only with an access key or palaia sign-in.",
            )
        updated = self.store.save(current.model_copy(update={"grants": unique}))
        self._grants_changed()
        after = {g.id for g in unique if g.kind == "profile"}
        await self._profiles_changed(before ^ after)
        return updated

    def set_rules(self, name: str, rules: list[Rule]) -> Credential:
        current = self.store.require(name)
        try:
            updated = Credential.model_validate(
                {**current.model_dump(), "rules": [r.model_dump() for r in _numbered(rules)]}
            )
        except ValueError as exc:
            raise CredentialError("invalid", plain_error(exc)) from None
        return self.store.save(updated)

    def set_paused(self, name: str, paused: bool) -> Credential:
        current = self.store.require(name)
        return self.store.save(current.model_copy(update={"paused": paused}))

    async def delete(self, name: str) -> bool:
        current = self.store.get(name)
        if current is None:
            return False
        self.store.delete(name)
        self._grants_changed()
        await self._profiles_changed({g.id for g in current.grants if g.kind == "profile"})
        return True

    def adopt_legacy_grants(self, generation_of: Callable[[str], Generation | None]) -> list[str]:
        """Take over grants saved before generations (#964); run at a start.

        A grant to a profile without a generation id was saved before the
        record existed. If that profile's current generation is the legacy
        one — the connection the first start with the record adopted, so
        provably the one granted — the grant now names it and counts again.
        Any other such grant (the profile is gone, or was created anew
        since) stays without effect, and the dashboard lists it to be
        granted again. Returns those, as ``credential → connection``.
        """
        left: list[str] = []
        for credential in self.store.all():
            grants: list[Grant] = []
            changed = False
            for grant in credential.grants:
                if grant.kind == "profile" and grant.generation is None:
                    generation = generation_of(grant.id)
                    if generation is not None and generation.legacy:
                        grant = grant.model_copy(update={"generation": generation.id})
                        changed = True
                    else:
                        left.append(f"{credential.name} → {grant.id}")
                grants.append(grant)
            if changed:
                self.store.save(credential.model_copy(update={"grants": grants}))
        self._state_grants_left()
        return left

    def _legacy_grants_left(self) -> tuple[str, ...]:
        """Grants to a connection saved before generations and not adopted
        (:meth:`adopt_legacy_grants`), as ``credential → connection``."""
        return tuple(
            f"{credential.name} → {grant.id}"
            for credential in self.store.all()
            for grant in credential.grants
            if grant.kind == "profile" and grant.generation is None
        )

    def _state_grants_left(self) -> None:
        """Say which grants are still to be given again, from the grants as
        they are now: a grant given again, or taken away, leaves the notice
        at once rather than at the next start (issue #1091)."""
        left = self._legacy_grants_left()
        if self._grants_left is not None:
            if self._grants_left[1] == left:
                return
            withdraw_problem(self._grants_left[0])
            self._grants_left = None
        if left:
            notice = _T.later("grants_left", grants=", ".join(left))
            report_problem(notice, page=CREDENTIALS_PAGE)
            self._grants_left = (notice, left)

    def _grants_changed(self) -> None:
        """After any change to grants: restate the start notice, if any."""
        if self._grants_left is not None:
            self._state_grants_left()

    def profile_generation_of(self, path: str) -> str | None:
        """The current generation of the connection at ``path``, or ``None``."""
        lookup = self.profile_generation
        return lookup(path) if lookup is not None else None

    def _current_profile_grants(self, current: Credential, grants: list[Grant]) -> list[Grant]:
        """``grants`` with every profile grant stamped with, and checked
        against, the connection's current generation (see :meth:`set_grants`)."""
        held = {g.id: g.generation for g in current.grants if g.kind == "profile"}
        out: list[Grant] = []
        for grant in grants:
            if grant.kind != "profile":
                out.append(grant)
                continue
            now = self.profile_generation_of(grant.id)
            if now is None:
                raise CredentialError(
                    "invalid",
                    "'grants': one of the AI app connections does not exist any more. "
                    "Reload the page and choose again.",
                )
            seen = grant.generation if grant.generation is not None else held.get(grant.id)
            if seen != now:
                raise CredentialError(
                    "invalid",
                    "'grants': one of the AI app connections was deleted and created again "
                    "since this page was loaded; it is a new connection. Reload the page "
                    "and choose again.",
                )
            out.append(Grant(kind="profile", id=grant.id, generation=now))
        return out

    def forget_profile(self, path: str) -> list[str]:
        """Remove every grant to the AI-app connection ``path``, which was deleted.

        A connection created later under the same path is a new one and
        starts with no grant (SPEC-705 "Grants"). Returns the credentials
        changed. The deleted profile's tools are gone with it, so nothing is
        rebuilt.
        """
        return self._forget(Grant(kind="profile", id=path))

    def forget_device(self, device_id: str) -> list[str]:
        """Remove every grant to the device ``device_id``, which was signed out.

        Its key stops working at once anyway (``devices.registry``); this
        keeps the grants list to the devices the dashboard can still show.
        Returns the credentials changed.
        """
        return self._forget(Grant(kind="device", id=device_id))

    def _forget(self, grant: Grant) -> list[str]:
        changed: list[str] = []
        for credential in self.store.all():
            if any(grant.names(g) for g in credential.grants):
                kept = [g for g in credential.grants if not grant.names(g)]
                self.store.save(credential.model_copy(update={"grants": kept}))
                changed.append(credential.name)
        if changed:
            self._grants_changed()
        return changed

    async def _profiles_changed(self, paths: set[str]) -> None:
        if paths and self.on_profiles_changed is not None:
            await self.on_profiles_changed(paths)

    # -------------------------------------------------------------- reading

    def profiles_with_grants(self) -> set[str]:
        """The connections that hold a grant in their current generation."""
        return {
            g.id
            for c in self.store.all()
            for g in c.grants
            if g.kind == "profile"
            and g.generation == self.profile_generation_of(g.id)
            and g.generation is not None
        }

    def describe(self, credential: Credential) -> dict[str, Any]:
        """What a listing may show about a credential: never its value."""
        return {
            "name": credential.name,
            "purpose": credential.purpose,
            "hosts": list(credential.binding.hosts),
            "path_prefixes": list(credential.binding.path_prefixes),
            "env": [e.name for e in credential.env],
            "paused": credential.paused,
        }

    def device_config(self, device: DeviceRef) -> dict[str, Any]:
        """``GET /gateway/v1/config`` for one device (docs/credential-gateway.md)."""
        caller = Caller(kind="device", id=device.id, name=device.name, via="device")
        granted = self.engine.granted(caller)
        credentials = [
            {
                "name": c.name,
                "purpose": c.purpose,
                "hosts": list(c.binding.hosts),
                "env": {e.name: e.placeholder for e in c.env},
            }
            for c in granted
            if not c.paused
        ]
        hosts = sorted({h for c in granted if not c.paused for h in c.binding.hosts})
        version = _config_version(credentials)
        return {
            "device": {"id": device.id, "name": device.name},
            "credentials": credentials,
            "intercept_hosts": hosts,
            "version": version,
        }

    async def aclose(self) -> None:
        await self.engine.aclose()
        self.store.close()


def _numbered(rules: list[Rule]) -> list[Rule]:
    """Give every rule an id that is unique within its credential."""
    used: set[str] = set()
    out: list[Rule] = []
    counter = 1
    for rule in rules:
        rule_id = rule.id
        if rule_id in used:
            while f"r{counter}" in used:
                counter += 1
            rule_id = f"r{counter}"
        used.add(rule_id)
        out.append(rule.model_copy(update={"id": rule_id}))
    return out


def _config_version(credentials: list[dict[str, Any]]) -> str:
    digest = hashlib.sha256(json.dumps(credentials, sort_keys=True).encode()).hexdigest()
    return digest[:16]


def plain_error(exc: ValueError) -> str:
    """A validation error as plain sentences that never quote what was sent.

    Each sentence names the field by the name the credential model declares
    for it, and says what is wrong in a fixed sentence: the model's own
    validators state the rule (never the value, :mod:`.models`), and every
    other kind of mismatch gets one fixed sentence. A key the caller made up,
    or a value pasted into the wrong field, never reaches the answer — it
    would land in the browser, a proxy log or a screenshot (SPEC-705 B8).
    """
    errors = getattr(exc, "errors", None)
    if not callable(errors):
        return INVALID_DETAIL
    sentences: list[str] = []
    try:
        for error in errors():
            loc = [part for part in error.get("loc", ()) if isinstance(part, str)]
            field = next((part for part in reversed(loc) if part in _MODEL_FIELDS), None)
            if error.get("type") == "value_error":
                what = str(error.get("msg", "")).removeprefix("Value error, ").rstrip(".")
            else:
                what = "does not have the expected form"
            sentence = f"'{field}': {what}." if field else f"{what[:1].upper()}{what[1:]}."
            if sentence not in sentences:
                sentences.append(sentence)
    except Exception:  # noqa: BLE001 - never fall back to the library's text
        return INVALID_DETAIL
    return " ".join(sentences) or INVALID_DETAIL


#: Said when a request does not fit and nothing more can be said without
#: quoting it.
INVALID_DETAIL = "The request does not have the form palaia expects. Nothing was changed."

#: Every field name the credential models declare: the only names an error
#: may quote.
_MODEL_FIELDS = frozenset(
    name
    for model in (Credential, Binding, HeaderForm, QueryForm, EnvVar, Rule, ValueField, Grant)
    for name in model.model_fields
)


__all__ = [
    "BACKUP_PASSWORD_PATH",
    "CREDENTIALS_PATH",
    "CredentialService",
    "ProfileGeneration",
    "ProfileVerified",
    "ProfilesChanged",
]
