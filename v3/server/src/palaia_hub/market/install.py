"""Install flows for marketplace entries (SPEC-304 deliverables #1/#3/#4).

Every install lands in *existing* machinery rather than reinventing it: a
successful plan is exactly one :class:`~palaia_hub.upstream.models.
UpstreamConfig`, handed to the same
:meth:`~palaia_hub.gateway.dynamic.DynamicGateway.register_upstream` /
:meth:`~palaia_hub.upstream.service.UpstreamService.register` /
``config.yaml`` write-back sequence SPEC-302's own
``POST /api/gateway/upstreams`` uses (see
:mod:`palaia_hub.gateway.settings_bridge`'s ``snapshot_gateway_settings``,
shared by both). This module's only real job is *resolving* that config
from a marketplace entry's ``kind``/``source``/``config_schema`` — plus the
consent gate deliverable #3 requires, and the small amount of bookkeeping
(:mod:`palaia_hub.market.installed_store`) the update surface needs.

**The install shapes** (deliverable #1):

- ``remote`` with ``source.type == "url"`` — a straight ``http`` upstream.
  The official MCP registry is no marketplace source (owner decision
  2026-12-12, SPEC-303), so nothing here runs a package a listing names.
- ``container`` — the add-on supervisor (ADR-008, :mod:`palaia_hub.supervisor`)
  pins the declared image to its registry digest, which the consent screen
  shows, then runs it as a long-running MCP server under its fixed rules;
  the hub connects to it as an ``http`` upstream. The hub itself never
  touches Docker (:mod:`palaia_hub.market.supervisor_client`).
- ``skill`` / ``mcpb`` / ``plugin`` — refused here, by design: "the
  marketplace lists them, it does not reinvent their delivery" (the SPEC's
  own words). The dashboard hides the install button for these kinds and
  offers the connect page instead.

**Config fields → env / mounts / secrets.** A ``config_schema`` property is
one of three things, from its own JSON Schema keywords (deliverable #2's
fixed subset): ``"type": "secret"`` writes the submitted value into the
secret store, named ``market.<entry id>.<field>``, and is never handed
back — decrypted only at connect/spawn time, exactly like every other
upstream secret (:mod:`palaia_hub.upstream.secrets`'s never-return-values
rule, unchanged, reused). A string property with ``"format": "path"`` asks
for a folder on the server, which ADR-008 rules out: a container add-on
gets only its own named volume at ``/data``, so such an entry is refused.
Everything else becomes a plain environment variable / header, named by
the field's own key, upper-cased; a container add-on also receives its
secrets as environment variables, handed to the supervisor at start. A
setting the entry does not declare is refused. Uninstall deletes the
secrets its install stored.

**Consent before any write** (rc16 review H4.1). An install first derives
what it would run — address or digest-pinned image, rights, ports, how
each setting is kept — with the function that built the consent screen,
and compares it with what the owner consented to. Only then does it store
a secret, start a container, register an upstream or write
``config.yaml``; a step that fails undoes the ones before it, and a secret
it replaced gets its old value back.

**Update and rollback** (rc16 review H4.2/H4.3). An update hands the new
image only the stored settings its version still declares, kept the same
way; one it keeps differently needs a reinstall. The install record keeps
the approved runtime (ports, path, rights) of the running version, and a
failed update starts that version again exactly as approved.

**Nothing half-done** (rc16 review, extra round). Install, update and
uninstall run one at a time per add-on. Each step that changes something
is undone in reverse if a later one fails — a full disk on any write, an
error, or a cancelled request (the undo itself runs to its end). For an
update, the install record is the commit: until it names the new version,
a failure puts the old container, upstream and record back; at startup
the upstream follows the record. An update is refused up front when the
running container is not exactly what that rollback would start. A secret
name is owned by whatever references it (an install record, a server's
auth or environment): no other install writes or deletes it, which keeps
the unhashed names an rc15 install still uses apart from new ones.

**Changing settings** (#844). An installed add-on's settings change
without a reinstall, through the fields of the form its installed version
declares (kept in the install record). A secret left empty keeps its
value; a new one is stored under a name no one uses, and the old name is
deleted once the change is committed. A container add-on is started again
with the new environment and keeps its ``/data`` volume; a remote add-on's
server gets the new headers and key. The change is crash-safe like an
update: the record names it as pending before anything changes, a failure
puts the previous settings, container and server back, and a change a
process end cut off is completed or undone at the next start.

**Network route** (SPEC-709). A container add-on with the ``network``
permission is started on its route: the route provider's environment goes
into the spec as its ``route``, which the supervisor keeps outside the
spec's fingerprint, so the approved identity of an add-on does not change
with its route. :meth:`InstallService.apply_routes` puts running add-ons on
a changed route; :meth:`InstallService.take_route_settings` and
:meth:`InstallService.drop_route_settings` move an add-on's own route
settings (the browser's, before SPEC-709) to palaia's route.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import ipaddress
import json
import logging
import secrets as secrets_module
import sqlite3
import time
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from fastapi import APIRouter, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..config import HubConfig, config_file_path
from ..events import EventBus
from ..events.schema import Envelope
from ..gateway.build import GatewayConfigError
from ..gateway.config import MODEL_SESSION_PROFILE_PATHS
from ..gateway.dynamic import DynamicGateway
from ..gateway.settings_bridge import persist_gateway_settings, snapshot_gateway_settings
from ..i18n import Text, define_messages
from ..netroute.provider import AddonRouteMode, DirectRoutes, RouteProvider
from ..startup import report_problem
from ..state import StateError
from ..supervisor.policy import AddonSpec, container_name
from ..supervisor.service import AddonStatus, ContainerIdentity, DataVolume
from ..upstream.models import (
    UpstreamAuthConfig,
    UpstreamConfig,
    UpstreamConflictError,
    UpstreamOAuthConfig,
)
from ..upstream.oauth_api import SignInStateOut, refuse_unless_owner_for_sign_in, state_out
from ..upstream.references import server_secret_users
from ..upstream.secrets import SecretStore, SecretStoreError, validate_secret_name
from ..upstream.service import UpstreamNotConfiguredError, UpstreamService
from .addon_memory import AddonMemoryOut
from .addon_route import AddonRouteOut, AddonRouteStateOut, on_network_route, parse_route
from .curated import CuratedIndexResult
from .installed_store import (
    ApprovedContainer,
    InstalledAddonRecord,
    InstalledAddonStore,
    PendingChange,
)
from .kept_data import KeptData, KeptDataStore, is_same_addon, proves_volume, was_official
from .localize import ORDERED_LIST, localized_entry, localized_schema, translation_for
from .models import ContainerRuntime, EntryKind, MarketEntry, NetworkRouteMode
from .screen import (
    CLOSE_NO_SCREEN,
    CLOSE_UNREACHABLE,
    ScreenUnavailable,
    relay_screen,
    websockify_url,
)
from .service import MarketService, unknown_entry_message
from .supervisor_client import (
    IMAGE_PULL_FAILED,
    AddonRuntime,
    SupervisorBusy,
    SupervisorClient,
    SupervisorRequestError,
    SupervisorUnavailable,
)

logger = logging.getLogger("palaia_hub.market.install")


async def _finish[T](awaitable: Awaitable[T]) -> T:
    """Run ``awaitable`` to its end even if this task is cancelled meanwhile.

    An undo that stops halfway is worse than none: a cancelled install
    once left its container running with no record of it. A cancel that
    arrives during the undo is passed on once the undo is through.
    """
    task = asyncio.ensure_future(awaitable)
    cancelled = False
    while True:
        try:
            result = await asyncio.shield(task)
        except asyncio.CancelledError:
            if task.done():
                raise
            cancelled = True
            continue
        if cancelled:
            raise asyncio.CancelledError
        return result


#: How long a consent token lives before it must be re-issued (deliverable
#: #3): long enough to fill in a config form, short enough that a leaked
#: token (e.g. in a shared screen recording) is not useful for long.
CONSENT_TTL_SECONDS = 600.0

#: How long an installed container add-on may take to become ready.
READY_TIMEOUT_SECONDS = 120.0
#: How long a change of the network route waits for add-ons that are being
#: installed, updated or started at that moment.
ROUTE_WAIT_SECONDS = 2.0
READY_POLL_SECONDS = 1.0
#: How long an update or a settings change waits for the add-on that is ready
#: to answer too; after that the health monitor connects it (#1442).
CONNECT_WAIT_SECONDS = 5.0
#: How much of an add-on's own output an error quotes when it stopped right
#: after starting (issue #1210): its last lines, so the owner reads its reason.
LAST_WORDS_LINES = 3
LAST_WORDS_CHARS = 400
#: Reconnecting container add-ons at startup while the supervisor is not up
#: yet: the first tries this far apart, then twice as far each time up to the
#: longest wait. It never gives up: a held add-on comes back as soon as the
#: supervisor answers, without another start of the hub.
RECONCILE_ATTEMPTS = 24
RECONCILE_RETRY_SECONDS = 5.0
RECONCILE_MAX_RETRY_SECONDS = 60.0
#: Starting an add-on again whose container is gone (#1293): an attempt that
#: failed is repeated after this long, then after twice as long each time up
#: to the longest wait, so a download that fails is not asked for all the time.
START_RETRY_SECONDS = 60.0
START_MAX_RETRY_SECONDS = 900.0

_KIND_LABEL_KEYS: dict[str, str] = {
    "skill": "kind_skill",
    "mcpb": "kind_mcpb",
    "plugin": "kind_plugin",
}

_T = define_messages(
    "market_install",
    {
        "en": {
            "consent_invalid": (
                "This install link is missing, already used, expired, or was "
                "issued for a different entry. Fix: open the entry again and "
                "confirm the consent screen before installing."
            ),
            "settings_invalid": "the settings are not valid",
            "config_invalid": (
                "this add-on's settings cannot be turned into a server configuration: "
                "{problems}. "
                "Fix: the entry's config_schema field names must be usable as environment "
                "variable names (letters, digits, underscores)."
            ),
            "secret_name_taken": (
                "the setting {field_name} of {entry_id!r} would be stored under a name another "
                "installed add-on already uses. Fix: uninstall that add-on first."
            ),
            "unknown_setting": (
                "{name!r} has no setting called {settings}. "
                "Fix: send only the settings its form shows."
            ),
            "empty_secret": (
                "the secret setting {key} of {name!r} is empty. "
                "Fix: enter its value, or leave it out."
            ),
            "no_port": (
                "{name!r} does not say which port its MCP server listens on, "
                "so palaia cannot connect to it."
            ),
            "host_folders": (
                "{name!r} asks for a folder on this server ({folders}). "
                "Add-ons get only their own storage; palaia does not share server folders "
                "with them."
            ),
            "no_image": "{name!r} has no image declared to install.",
            "lookup_failed": "cannot look up {image!r}: {reason}",
            "cannot_be_started": "{name!r} cannot be started: {reason}",
            "could_not_start": "{name!r} could not be started: {reason}",
            "stopped_early": "{name!r} stopped right after starting (exit code {exit_code}).",
            "stopped_early_said": (
                "{name!r} stopped right after starting (exit code {exit_code}). "
                "It said last: {output}"
            ),
            "not_ready": (
                "{name!r} did not become ready within {seconds} seconds "
                "(state: {state}, health: {health})."
            ),
            "health_none": "none",
            "keeps_differently": (
                "the new version of {name!r} keeps the setting {settings} "
                "differently. Fix: uninstall it and install it again to enter its settings."
            ),
            "remote_source": "a 'remote' entry cannot install from a {source_type!r} source.",
            "kind_skill": "a skill",
            "kind_mcpb": "a downloadable bundle",
            "kind_plugin": "a plugin",
            "not_installable_here": (
                "{name!r} is {label} — install it from the connect page instead; "
                "the marketplace only lists it here."
            ),
            "already_installed": "{name!r} is already installed. Uninstall it first, or update it.",
            "install_changed": (
                "what {name!r} would install changed since you reviewed it. "
                "Fix: open the entry again, read the consent screen, and confirm again."
            ),
            "secret_in_use": (
                "another add-on uses the stored setting {settings}. "
                "Fix: try again once its install or update is through."
            ),
            "secret_unreadable": (
                "the stored secret {name} cannot be read ({error}), so "
                "palaia could not put it back if the install failed. Nothing was changed. "
                "Fix: enter that secret again, or delete it, then install again."
            ),
            "same_name": (
                "{name!r} would run under the same name as the installed add-on "
                "{other!r}. Uninstall that one first."
            ),
            "curator_profile": (
                "the curator's tool set never mounts an external server: it "
                "runs a model over your own notes, and an outside tool in "
                "that session could exfiltrate them."
            ),
            "no_profile": "there is no tool set at path {path!r}",
            "not_installed": "no add-on installed under {key!r}",
            "unknown_option": (
                "{value!r} is not one of the choices of the setting {key!r} of {name!r} "
                "({choices})."
            ),
            "repeated_option": "{value!r} is chosen twice in the setting {key!r} of {name!r}.",
            "kept_data_of_other": (
                "{name!r} would take over data that is not its own: this server still keeps"
                " the data of the removed add-on {other!r} ({entry_id}, key {key}) in the "
                "same place. Nothing was installed. Fix: if you no longer need that data, "
                "delete it under Add-ons › Installed › Kept data, then install {name!r} "
                "again."
            ),
            "kept_data_unknown": (
                "{name!r} would take over data that may not be its own: this server keeps "
                "data under the key {key}, and palaia cannot tell which add-on it belongs "
                "to. Nothing was installed. Fix: if you no longer need that data, delete it"
                " under Add-ons › Installed › Kept data, then install {name!r} again."
            ),
            "kept_data_unchecked": (
                "palaia cannot check now whether another add-on's data is kept where "
                "{name!r} would store its own. Nothing was installed. Fix: try again in a "
                "minute; if that does not help, update palaia with its current installer."
            ),
            "update_other_source": (
                "What the marketplace lists now under the id of {name!r} is another add-on: "
                "it comes from another source or another image than the one you installed. "
                "palaia does not update to it, because it would get the data and keys of "
                "{name!r}. Fix: remove {name!r}, choosing whether to delete its data, then "
                "install the other one."
            ),
            "data_not_its_own": (
                "The data on this server under the place of {name!r} is not the data it was "
                "installed with, for example because a backup was restored. palaia neither "
                "uses nor deletes it. Nothing was changed. Fix: remove {name!r} and keep its "
                "data. The data then appears under Add-ons › Installed › Kept data, where "
                "you can delete it; then install {name!r} again."
            ),
            "data_unproven": (
                "palaia cannot check now whether the data on this server is the data of "
                "{name!r}, so it does not delete it. Nothing was removed. Fix: update palaia "
                "with its current installer, then try again."
            ),
            "no_kept_data": "palaia keeps no data of a removed add-on under {key!r}.",
            "kept_data_changed": (
                "The kept data of {name!r} is no longer the data you were shown: other data "
                "is in its place by now. Nothing was deleted. Look at the kept data again "
                "and confirm once more."
            ),
            "addon_replaced": (
                "{name!r} is no longer the installation you were shown: it was removed and "
                "installed again since. Nothing was removed. Look at the installed add-ons "
                "again and confirm once more."
            ),
            "kept_data_in_use": (
                "{name!r} is installed again and uses this data. Remove it and choose to "
                "delete its data, or keep both."
            ),
            "cannot_delete_data_now": "palaia cannot delete the data of {name!r} now: {reason}",
            "only_container": (
                "only a container add-on can be updated one-click — reconnect a "
                "remote/stdio server through its own edit form instead."
            ),
            "older_palaia": (
                "{name!r} was installed by an older palaia that ran add-ons "
                "differently. Uninstall it and install it again."
            ),
            "no_longer_listed": "the marketplace no longer lists {entry_id!r} — cannot update.",
            "update_changed": (
                "what {name!r} would update to changed since you reviewed it. "
                "Fix: review the update again and confirm again."
            ),
            "setting_gone": (
                "the stored setting {env} of {name!r} is gone; uninstall it and install it again."
            ),
            "rights_unknown": (
                "palaia cannot tell which rights the running version of {name!r} "
                "was approved with, so it could not restore it if the update failed. "
                "Fix: uninstall it and install it again."
            ),
            "outcome_restored": "palaia started the previous version again.",
            "outcome_not_restored": (
                "palaia could not start the previous version again either; see the add-on's log."
            ),
            "cannot_update_now": "cannot update {name!r} now: {reason}",
            "other_settings": (
                "{name!r} runs with other settings than palaia has on record "
                "(a setting was changed after it started), so palaia could not put it back "
                "exactly if the update failed. Nothing was changed. "
                "Fix: uninstall it and install it again."
            ),
            "cannot_remove_now": "cannot remove {name!r} now: {reason}",
            "not_saved_install": (
                "palaia could not save the install ({reason}). Fix: make room on the server's "
                "disk, then try again."
            ),
            "not_saved_update": (
                "palaia could not save the update ({reason}). Fix: make room on the server's "
                "disk, then try again."
            ),
            "not_saved_settings": (
                "palaia could not save the settings ({reason}). Fix: make room on the server's "
                "disk, then try again."
            ),
            "held_back": (
                "The add-on {name!r} runs a version or settings palaia did not approve, "
                "so palaia does not connect it. Fix: update it in Add-ons, or uninstall it and "
                "install it again."
            ),
            "starting": "Starting. It can take up to {seconds} seconds until it answers.",
            "starting_again": (
                "palaia is starting {name!r} again, because it was no longer on this server, "
                "for example after a restore. That can take a few minutes."
            ),
            "still_starting": (
                "palaia is still working on {name!r}, for example downloading it. palaia "
                "connects it by itself once that is done."
            ),
            "not_downloaded": (
                "palaia could not download {name!r}, so it is not running. palaia tries again "
                "by itself. Fix, if this stays so: check that this server reaches the internet. "
                "The reason: {reason}"
            ),
            "not_started_again": (
                "palaia could not start {name!r} again. It tries again by itself. The reason: "
                "{reason}"
            ),
            "supervisor_down": (
                "palaia's add-on supervisor does not answer on this server, so {name!r} is not "
                "connected. palaia connects it by itself once the supervisor runs. Fix, if this "
                "stays so: update palaia with its current installer, which starts the "
                "supervisor."
            ),
            "approval_unknown": (
                "{name!r} is no longer on this server, and an older palaia did not save which "
                "version and rights of it you approved, so palaia does not start it again. Fix: "
                "remove {name!r} and keep its data, then install it again."
            ),
            "start_settings_changed": (
                "{name!r} is no longer on this server, and one of its stored settings is "
                "missing or was changed since you approved it, so palaia does not start it "
                "again. Fix: remove {name!r} and keep its data, then install it again and enter "
                "its settings."
            ),
            "data_unsure": (
                "palaia cannot tell whether the data on this server is the data of {name!r}, so "
                "it does not start it again. Fix: remove {name!r} and keep its data, then "
                "install it again."
            ),
            "data_unchecked": (
                "palaia cannot check now whether the data on this server is the data of "
                "{name!r}, so it does not start it again yet. palaia tries again by itself. "
                "Fix, if this stays so: update palaia with its current installer."
            ),
            "started_empty": (
                "{name!r} runs again. If it had saved data of its own, that data is missing "
                "now: it was not on this server, and a palaia backup does not contain it. If "
                "you still have the server it ran on before, the data is there."
            ),
            "required_missing": (
                "{name!r} needs the setting {settings}, so it cannot be left without a value. "
                "Fix: enter a value for it."
            ),
            "required_first": (
                "the new version of {name!r} does not run without the setting {settings}. "
                "Fix: enter it in the add-on's settings first, then update."
            ),
            "settings_back_at_start": (
                "palaia could not put the previous settings back yet; it does so when it "
                "starts next. Fix: restart palaia."
            ),
            "settings_back_elsewhere": (
                "A settings change of {name!r} was cut off, and the server under its name "
                "now connects to another address, so palaia gave that server none of the "
                "add-on's previous settings. Fix: uninstall the add-on and install it again."
            ),
            "settings_not_back": (
                "palaia could not put the previous settings back; see the hub's log."
            ),
        },
        "de": {
            "consent_invalid": (
                "Dieser Installationslink fehlt, wurde schon benutzt, ist abgelaufen oder "
                "gehört zu einem anderen Eintrag. Öffne den Eintrag noch einmal und bestätige "
                "die Zustimmung, bevor du installierst."
            ),
            "settings_invalid": "die Einstellungen sind nicht gültig",
            "config_invalid": (
                "Die Einstellungen dieses Add-ons lassen sich nicht in eine "
                "Serverkonfiguration umsetzen: {problems}. Die Feldnamen im config_schema des "
                "Eintrags müssen als Namen von Umgebungsvariablen taugen (Buchstaben, Ziffern, "
                "Unterstriche)."
            ),
            "secret_name_taken": (
                "Die Einstellung {field_name} von {entry_id!r} würde unter einem Namen "
                "gespeichert, den schon ein anderes installiertes Add-on benutzt. Deinstalliere "
                "zuerst dieses Add-on."
            ),
            "unknown_setting": (
                "{name!r} hat keine Einstellung namens {settings}. Schick nur die "
                "Einstellungen, die sein Formular zeigt."
            ),
            "empty_secret": (
                "Die geheime Einstellung {key} von {name!r} ist leer. Gib ihren Wert ein "
                "oder lass sie weg."
            ),
            "no_port": (
                "{name!r} gibt nicht an, auf welchem Port sein MCP-Server lauscht, deshalb "
                "kann palaia sich nicht damit verbinden."
            ),
            "host_folders": (
                "{name!r} verlangt einen Ordner auf diesem Server ({folders}). Add-ons "
                "bekommen nur ihren eigenen Speicher; palaia teilt keine Server-Ordner mit ihnen."
            ),
            "no_image": "{name!r} gibt kein Image zum Installieren an.",
            "lookup_failed": "{image!r} lässt sich nicht nachschlagen: {reason}",
            "cannot_be_started": "{name!r} lässt sich nicht starten: {reason}",
            "could_not_start": "{name!r} konnte nicht gestartet werden: {reason}",
            "stopped_early": (
                "{name!r} hat direkt nach dem Start angehalten (Exit-Code {exit_code})."
            ),
            "stopped_early_said": (
                "{name!r} hat direkt nach dem Start angehalten (Exit-Code {exit_code}). "
                "Zuletzt hat es gemeldet: {output}"
            ),
            "not_ready": (
                "{name!r} ist innerhalb von {seconds} Sekunden nicht bereit geworden "
                "(Status: {state}, Health: {health})."
            ),
            "health_none": "keine",
            "keeps_differently": (
                "Die neue Version von {name!r} behandelt die Einstellung {settings} anders. "
                "Deinstalliere das Add-on und installiere es neu, um die Einstellungen "
                "einzugeben."
            ),
            "remote_source": (
                "Ein „remote“-Eintrag lässt sich nicht aus einer Quelle vom Typ "
                "{source_type!r} installieren."
            ),
            "kind_skill": "ein Skill",
            "kind_mcpb": "ein herunterladbares Paket",
            "kind_plugin": "ein Plugin",
            "not_installable_here": (
                "{name!r} ist {label} — installiere es stattdessen über die Verbindungsseite; "
                "der Marktplatz listet es hier nur auf."
            ),
            "already_installed": (
                "{name!r} ist schon installiert. Deinstalliere es zuerst oder aktualisiere es."
            ),
            "install_changed": (
                "Was {name!r} installieren würde, hat sich geändert, seit du es geprüft hast. "
                "Öffne den Eintrag noch einmal, lies die Zustimmung und bestätige erneut."
            ),
            "secret_in_use": (
                "Ein anderes Add-on benutzt die gespeicherte Einstellung {settings}. "
                "Versuch es noch einmal, wenn dessen Installation oder Update durch ist."
            ),
            "secret_unreadable": (
                "Das gespeicherte Geheimnis {name} lässt sich nicht lesen ({error}); palaia "
                "könnte es deshalb nicht zurückspielen, falls die Installation scheitert. "
                "Es wurde nichts geändert. Gib das Geheimnis noch einmal ein oder lösch es und "
                "installiere dann erneut."
            ),
            "same_name": (
                "{name!r} würde unter demselben Namen laufen wie das installierte Add-on "
                "{other!r}. Deinstalliere zuerst jenes."
            ),
            "curator_profile": (
                "Das Tool-Set des Kurators bindet nie einen externen Server ein: Es lässt ein "
                "Modell über deine eigenen Notizen laufen, und ein externes Tool in dieser Sitzung "
                "könnte sie abgreifen."
            ),
            "no_profile": "Es gibt kein Tool-Set mit dem Pfad {path!r}.",
            "not_installed": "Unter {key!r} ist kein Add-on installiert.",
            "unknown_option": (
                "{value!r} gehört nicht zu den Auswahlmöglichkeiten der Einstellung {key!r} von "
                "{name!r} ({choices})."
            ),
            "repeated_option": (
                "{value!r} ist in der Einstellung {key!r} von {name!r} zweimal gewählt."
            ),
            "kept_data_of_other": (
                "{name!r} würde fremde Daten übernehmen: Auf diesem Server liegen am selben"
                " Ort noch die Daten des entfernten Add-ons {other!r} ({entry_id}, "
                "Schlüssel {key}). Es wurde nichts installiert. Lösung: Wenn du diese Daten"
                " nicht mehr brauchst, lösche sie unter Add-ons › Installiert › Aufbewahrte"
                " Daten und installiere {name!r} dann erneut."
            ),
            "kept_data_unknown": (
                "{name!r} würde möglicherweise fremde Daten übernehmen: Auf diesem Server "
                "liegen Daten unter dem Schlüssel {key}, und palaia kann nicht feststellen,"
                " zu welchem Add-on sie gehören. Es wurde nichts installiert. Lösung: Wenn "
                "du diese Daten nicht mehr brauchst, lösche sie unter Add-ons › Installiert"
                " › Aufbewahrte Daten und installiere {name!r} dann erneut."
            ),
            "kept_data_unchecked": (
                "palaia kann gerade nicht prüfen, ob dort, wo {name!r} seine Daten ablegen "
                "würde, noch Daten eines anderen Add-ons liegen. Es wurde nichts "
                "installiert. Lösung: Versuche es in einer Minute erneut; hilft das nicht, "
                "aktualisiere palaia mit dem aktuellen Installer."
            ),
            "update_other_source": (
                "Was der Marktplatz jetzt unter der ID von {name!r} anbietet, ist ein "
                "anderes Add-on: Es kommt aus einer anderen Quelle oder von einem anderen "
                "Image als das, das du installiert hast. palaia aktualisiert nicht darauf, "
                "weil es die Daten und Schlüssel von {name!r} bekäme. Lösung: Entferne "
                "{name!r}, entscheide dabei, ob seine Daten gelöscht werden, und installiere "
                "dann das andere."
            ),
            "data_not_its_own": (
                "Die Daten, die auf diesem Server am Platz von {name!r} liegen, sind nicht "
                "die, mit denen es installiert wurde, zum Beispiel weil ein Backup "
                "zurückgespielt wurde. palaia benutzt und löscht sie nicht. Es wurde nichts "
                "geändert. Lösung: Entferne {name!r} und behalte seine Daten. Die Daten "
                "stehen dann unter Add-ons › Installiert › Aufbewahrte Daten, dort kannst du "
                "sie löschen. Installiere {name!r} danach neu."
            ),
            "data_unproven": (
                "palaia kann gerade nicht prüfen, ob die Daten auf diesem Server die von "
                "{name!r} sind, und löscht sie deshalb nicht. Es wurde nichts entfernt. "
                "Lösung: Aktualisiere palaia mit dem aktuellen Installationsprogramm und "
                "versuch es dann noch einmal."
            ),
            "no_kept_data": (
                "palaia bewahrt unter {key!r} keine Daten eines entfernten Add-ons auf."
            ),
            "kept_data_changed": (
                "Die aufbewahrten Daten von {name!r} sind nicht mehr die, die du gesehen "
                "hast: An ihrer Stelle liegen inzwischen andere. Es wurde nichts gelöscht. "
                "Sieh dir die aufbewahrten Daten noch einmal an und bestätige erneut."
            ),
            "addon_replaced": (
                "{name!r} ist nicht mehr die Installation, die du gesehen hast: Es wurde seitdem "
                "entfernt und neu installiert. Es wurde nichts entfernt. Sieh dir die "
                "installierten Add-ons noch einmal an und bestätige erneut."
            ),
            "kept_data_in_use": (
                "{name!r} ist wieder installiert und nutzt diese Daten. Entferne es und lösche "
                "dabei seine Daten, oder behalte beides."
            ),
            "cannot_delete_data_now": (
                "palaia kann die Daten von {name!r} gerade nicht löschen: {reason}"
            ),
            "only_container": (
                "Nur ein Container-Add-on lässt sich mit einem Klick aktualisieren — verbinde "
                "einen Remote-/Stdio-Server stattdessen über sein eigenes Bearbeiten-Formular "
                "neu."
            ),
            "older_palaia": (
                "{name!r} wurde von einem älteren palaia installiert, das Add-ons anders "
                "betrieben hat. Deinstalliere es und installiere es neu."
            ),
            "no_longer_listed": (
                "Der Marktplatz listet {entry_id!r} nicht mehr — Update nicht möglich."
            ),
            "update_changed": (
                "Worauf {name!r} aktualisiert würde, hat sich geändert, seit du es geprüft "
                "hast. Prüf das Update noch einmal und bestätige erneut."
            ),
            "setting_gone": (
                "Die gespeicherte Einstellung {env} von {name!r} ist weg; deinstalliere das "
                "Add-on und installiere es neu."
            ),
            "rights_unknown": (
                "palaia weiß nicht, mit welchen Rechten die laufende Version von {name!r} "
                "freigegeben wurde, und könnte sie deshalb nicht wiederherstellen, falls das "
                "Update scheitert. Deinstalliere das Add-on und installiere es neu."
            ),
            "outcome_restored": "palaia hat die vorherige Version wieder gestartet.",
            "outcome_not_restored": (
                "palaia konnte die vorherige Version auch nicht wieder starten; sieh im Log "
                "des Add-ons nach."
            ),
            "cannot_update_now": "{name!r} lässt sich gerade nicht aktualisieren: {reason}",
            "other_settings": (
                "{name!r} läuft mit anderen Einstellungen, als palaia gespeichert hat (eine "
                "Einstellung wurde nach dem Start geändert); palaia könnte es deshalb nicht "
                "genau so wiederherstellen, falls das Update scheitert. Es wurde nichts "
                "geändert. Deinstalliere das Add-on und installiere es neu."
            ),
            "cannot_remove_now": "{name!r} lässt sich gerade nicht entfernen: {reason}",
            "not_saved_install": (
                "palaia konnte die Installation nicht speichern ({reason}). Schaffe Platz auf "
                "der Festplatte des Servers und versuch es noch einmal."
            ),
            "not_saved_update": (
                "palaia konnte das Update nicht speichern ({reason}). Schaffe Platz auf der "
                "Festplatte des Servers und versuch es noch einmal."
            ),
            "not_saved_settings": (
                "palaia konnte die Einstellungen nicht speichern ({reason}). Schaffe Platz auf "
                "der Festplatte des Servers und versuch es noch einmal."
            ),
            "held_back": (
                "Das Add-on {name!r} läuft in einer Version oder mit Einstellungen, die palaia "
                "nicht freigegeben hat, deshalb verbindet palaia es nicht. Aktualisiere es "
                "unter Add-ons oder deinstalliere es und installiere es neu."
            ),
            "starting": (
                "Startet gerade. Bis es antwortet, können bis zu {seconds} Sekunden vergehen."
            ),
            "starting_again": (
                "palaia startet {name!r} gerade neu, weil es auf diesem Server nicht mehr da "
                "war, zum Beispiel nach einer Wiederherstellung. Das kann ein paar Minuten "
                "dauern."
            ),
            "still_starting": (
                "palaia ist mit {name!r} noch beschäftigt, zum Beispiel lädt es das Add-on noch "
                "herunter. palaia verbindet es danach von selbst."
            ),
            "not_downloaded": (
                "palaia konnte {name!r} nicht herunterladen, deshalb läuft es nicht. palaia "
                "versucht es von selbst noch einmal. Wenn es dabei bleibt: Prüfe, ob dieser "
                "Server das Internet erreicht. Der Grund: {reason}"
            ),
            "not_started_again": (
                "palaia konnte {name!r} nicht wieder starten. Es versucht es von selbst noch "
                "einmal. Der Grund: {reason}"
            ),
            "supervisor_down": (
                "Der Add-on-Supervisor von palaia antwortet auf diesem Server nicht, deshalb "
                "ist {name!r} nicht verbunden. palaia verbindet es von selbst, sobald der "
                "Supervisor läuft. Wenn es dabei bleibt: Aktualisiere palaia mit dem aktuellen "
                "Installationsprogramm, das startet den Supervisor."
            ),
            "approval_unknown": (
                "{name!r} ist auf diesem Server nicht mehr da, und ein älteres palaia hat nicht "
                "gespeichert, welche Version und welche Rechte du freigegeben hast. Deshalb "
                "startet palaia es nicht wieder. Lösung: Entferne {name!r}, behalte seine Daten "
                "und installiere es dann neu."
            ),
            "start_settings_changed": (
                "{name!r} ist auf diesem Server nicht mehr da, und eine seiner gespeicherten "
                "Einstellungen fehlt oder wurde seit deiner Freigabe geändert. Deshalb startet "
                "palaia es nicht wieder. Lösung: Entferne {name!r}, behalte seine Daten, "
                "installiere es dann neu und gib seine Einstellungen ein."
            ),
            "data_unsure": (
                "palaia kann nicht erkennen, ob die Daten auf diesem Server die von {name!r} "
                "sind, und startet es deshalb nicht wieder. Lösung: Entferne {name!r}, behalte "
                "seine Daten und installiere es dann neu."
            ),
            "data_unchecked": (
                "palaia kann gerade nicht prüfen, ob die Daten auf diesem Server die von "
                "{name!r} sind, und startet es deshalb noch nicht wieder. palaia versucht es "
                "von selbst noch einmal. Wenn es dabei bleibt: Aktualisiere palaia mit dem "
                "aktuellen Installationsprogramm."
            ),
            "started_empty": (
                "{name!r} läuft wieder. Falls es selbst Daten gespeichert hatte, fehlen sie "
                "jetzt: Sie waren nicht auf diesem Server, und ein Backup von palaia enthält "
                "sie nicht. Falls du den Server noch hast, auf dem es vorher lief, sind die "
                "Daten dort."
            ),
            "required_missing": (
                "{name!r} braucht die Einstellung {settings}, sie darf nicht leer bleiben. "
                "Gib einen Wert dafür ein."
            ),
            "required_first": (
                "Die neue Version von {name!r} läuft nicht ohne die Einstellung {settings}. "
                "Trag sie zuerst in den Einstellungen des Add-ons ein und aktualisiere dann."
            ),
            "settings_back_at_start": (
                "palaia konnte die vorherigen Einstellungen noch nicht zurückholen; das "
                "geschieht beim nächsten Start. Starte palaia neu."
            ),
            "settings_back_elsewhere": (
                "Eine Änderung der Einstellungen von {name!r} wurde abgebrochen, und der "
                "Server unter diesem Namen verbindet sich jetzt mit einer anderen Adresse. "
                "Deshalb hat palaia ihm keine der vorherigen Einstellungen des Add-ons "
                "gegeben. Deinstalliere das Add-on und installiere es neu."
            ),
            "settings_not_back": (
                "palaia konnte die vorherigen Einstellungen nicht zurückholen; siehe das "
                "Protokoll des Hubs."
            ),
        },
        "es": {
            "consent_invalid": (
                "Este enlace de instalación falta, ya se usó, ha caducado o se emitió para otra "
                "entrada. Abre la entrada de nuevo y confirma el consentimiento antes de "
                "instalar."
            ),
            "settings_invalid": "los ajustes no son válidos",
            "config_invalid": (
                "Los ajustes de este complemento no se pueden convertir en una configuración "
                "de servidor: {problems}. Los nombres de campo del config_schema de la entrada "
                "deben poder usarse como nombres de variables de entorno (letras, dígitos, "
                "guiones bajos)."
            ),
            "secret_name_taken": (
                "El ajuste {field_name} de {entry_id!r} se guardaría con un nombre que ya usa "
                "otro complemento instalado. Desinstala primero ese complemento."
            ),
            "unknown_setting": (
                "{name!r} no tiene ningún ajuste llamado {settings}. Envía solo los ajustes "
                "que muestra su formulario."
            ),
            "empty_secret": (
                "El ajuste secreto {key} de {name!r} está vacío. Introduce su valor o déjalo fuera."
            ),
            "no_port": (
                "{name!r} no indica en qué puerto escucha su servidor MCP, así que palaia no "
                "puede conectarse."
            ),
            "host_folders": (
                "{name!r} pide una carpeta de este servidor ({folders}). Los complementos "
                "solo reciben su propio almacenamiento; palaia no comparte carpetas del "
                "servidor con ellos."
            ),
            "no_image": "{name!r} no declara ninguna imagen para instalar.",
            "lookup_failed": "no se puede consultar {image!r}: {reason}",
            "cannot_be_started": "{name!r} no se puede iniciar: {reason}",
            "could_not_start": "{name!r} no se pudo iniciar: {reason}",
            "stopped_early": (
                "{name!r} se detuvo justo después de iniciarse (código de salida {exit_code})."
            ),
            "stopped_early_said": (
                "{name!r} se detuvo justo después de iniciarse (código de salida {exit_code}). "
                "Lo último que dijo: {output}"
            ),
            "not_ready": (
                "{name!r} no estuvo listo en {seconds} segundos (estado: {state}, salud: {health})."
            ),
            "health_none": "ninguna",
            "keeps_differently": (
                "La nueva versión de {name!r} guarda el ajuste {settings} de otra forma. "
                "Desinstálalo e instálalo de nuevo para introducir sus ajustes."
            ),
            "remote_source": (
                "Una entrada «remote» no se puede instalar desde una fuente de tipo "
                "{source_type!r}."
            ),
            "kind_skill": "una skill",
            "kind_mcpb": "un paquete descargable",
            "kind_plugin": "un plugin",
            "not_installable_here": (
                "{name!r} es {label}: instálalo desde la página de conexión; el mercado solo "
                "lo muestra aquí."
            ),
            "already_installed": (
                "{name!r} ya está instalado. Desinstálalo primero o actualízalo."
            ),
            "install_changed": (
                "Lo que instalaría {name!r} ha cambiado desde que lo revisaste. Abre la "
                "entrada de nuevo, lee el consentimiento y confirma otra vez."
            ),
            "secret_in_use": (
                "Otro complemento usa el ajuste guardado {settings}. Vuelve a intentarlo "
                "cuando termine su instalación o actualización."
            ),
            "secret_unreadable": (
                "El secreto guardado {name} no se puede leer ({error}), así que palaia no "
                "podría restaurarlo si la instalación fallara. No se cambió nada. Introduce "
                "ese secreto de nuevo o bórralo, y luego instala otra vez."
            ),
            "same_name": (
                "{name!r} se ejecutaría con el mismo nombre que el complemento instalado "
                "{other!r}. Desinstala primero ese."
            ),
            "curator_profile": (
                "El conjunto de herramientas del curador nunca monta un servidor externo: "
                "ejecuta un modelo sobre tus propias notas, y una herramienta externa en esa "
                "sesión podría exfiltrarlas."
            ),
            "no_profile": "No hay ningún conjunto de herramientas en la ruta {path!r}.",
            "not_installed": "No hay ningún complemento instalado bajo {key!r}.",
            "unknown_option": (
                "{value!r} no es una de las opciones del ajuste {key!r} de {name!r} ({choices})."
            ),
            "repeated_option": "{value!r} está elegido dos veces en el ajuste {key!r} de {name!r}.",
            "kept_data_of_other": (
                "{name!r} se quedaría con datos que no son suyos: este servidor aún guarda "
                "en el mismo lugar los datos del complemento eliminado {other!r} "
                "({entry_id}, clave {key}). No se instaló nada. Solución: si ya no "
                "necesitas esos datos, bórralos en Complementos › Instalados › Datos "
                "conservados y vuelve a instalar {name!r}."
            ),
            "kept_data_unknown": (
                "{name!r} podría quedarse con datos que no son suyos: este servidor guarda "
                "datos con la clave {key} y palaia no puede saber a qué complemento "
                "pertenecen. No se instaló nada. Solución: si ya no necesitas esos datos, "
                "bórralos en Complementos › Instalados › Datos conservados y vuelve a "
                "instalar {name!r}."
            ),
            "kept_data_unchecked": (
                "palaia no puede comprobar ahora si hay datos de otro complemento donde "
                "{name!r} guardaría los suyos. No se instaló nada. Solución: inténtalo de "
                "nuevo en un minuto; si no ayuda, actualiza palaia con su instalador "
                "actual."
            ),
            "update_other_source": (
                "Lo que el mercado ofrece ahora con el id de {name!r} es otro complemento: "
                "viene de otra fuente o de otra imagen que el que instalaste. palaia no lo "
                "actualiza, porque el otro recibiría los datos y las claves de {name!r}. "
                "Solución: elimina {name!r}, decide si se borran sus datos y luego instala "
                "el otro."
            ),
            "data_not_its_own": (
                "Los datos que hay en este servidor en el lugar de {name!r} no son los datos "
                "con los que se instaló, por ejemplo porque se restauró una copia de "
                "seguridad. palaia no los usa ni los borra. No se ha cambiado nada. "
                "Solución: elimina {name!r} y conserva sus datos. Los datos aparecen "
                "entonces en Complementos › Instalados › Datos conservados, donde puedes "
                "borrarlos; después instala {name!r} de nuevo."
            ),
            "data_unproven": (
                "palaia no puede comprobar ahora si los datos de este servidor son los de "
                "{name!r}, así que no los borra. No se ha eliminado nada. Solución: "
                "actualiza palaia con su instalador actual y vuelve a intentarlo."
            ),
            "no_kept_data": ("palaia no guarda datos de un complemento eliminado bajo {key!r}."),
            "kept_data_changed": (
                "Los datos conservados de {name!r} ya no son los que viste: ahora hay otros "
                "en su lugar. No se ha borrado nada. Mira de nuevo los datos conservados y "
                "confirma otra vez."
            ),
            "addon_replaced": (
                "{name!r} ya no es la instalación que viste: desde entonces se eliminó y se "
                "instaló de nuevo. No se ha eliminado nada. Mira de nuevo los complementos "
                "instalados y confirma otra vez."
            ),
            "kept_data_in_use": (
                "{name!r} vuelve a estar instalado y usa estos datos. Elimínalo y elige borrar "
                "sus datos, o conserva ambos."
            ),
            "cannot_delete_data_now": (
                "palaia no puede borrar ahora los datos de {name!r}: {reason}"
            ),
            "only_container": (
                "Solo un complemento de contenedor se puede actualizar con un clic: vuelve a "
                "conectar un servidor remote/stdio desde su propio formulario de edición."
            ),
            "older_palaia": (
                "{name!r} lo instaló un palaia anterior que ejecutaba los complementos de otra "
                "forma. Desinstálalo e instálalo de nuevo."
            ),
            "no_longer_listed": "El mercado ya no lista {entry_id!r}: no se puede actualizar.",
            "update_changed": (
                "La versión a la que se actualizaría {name!r} ha cambiado desde que la "
                "revisaste. Revisa la actualización de nuevo y confirma otra vez."
            ),
            "setting_gone": (
                "El ajuste guardado {env} de {name!r} ya no está; desinstálalo e instálalo "
                "de nuevo."
            ),
            "rights_unknown": (
                "palaia no sabe con qué permisos se aprobó la versión en ejecución de "
                "{name!r}, así que no podría restaurarla si la actualización fallara. "
                "Desinstálalo e instálalo de nuevo."
            ),
            "outcome_restored": "palaia volvió a iniciar la versión anterior.",
            "outcome_not_restored": (
                "palaia tampoco pudo volver a iniciar la versión anterior; mira el registro "
                "del complemento."
            ),
            "cannot_update_now": "{name!r} no se puede actualizar ahora: {reason}",
            "other_settings": (
                "{name!r} se ejecuta con otros ajustes que los que palaia tiene registrados "
                "(un ajuste cambió después del inicio), así que palaia no podría restaurarlo "
                "exactamente si la actualización fallara. No se cambió nada. Desinstálalo e "
                "instálalo de nuevo."
            ),
            "cannot_remove_now": "{name!r} no se puede quitar ahora: {reason}",
            "not_saved_install": (
                "palaia no pudo guardar la instalación ({reason}). Libera espacio en el disco "
                "del servidor y vuelve a intentarlo."
            ),
            "not_saved_update": (
                "palaia no pudo guardar la actualización ({reason}). Libera espacio en el "
                "disco del servidor y vuelve a intentarlo."
            ),
            "not_saved_settings": (
                "palaia no pudo guardar los ajustes ({reason}). Libera espacio en el "
                "disco del servidor y vuelve a intentarlo."
            ),
            "held_back": (
                "El complemento {name!r} ejecuta una versión o unos ajustes que palaia no "
                "aprobó, así que palaia no lo conecta. Actualízalo en Complementos o "
                "desinstálalo e instálalo de nuevo."
            ),
            "starting": "Se está iniciando. Puede tardar hasta {seconds} segundos en responder.",
            "starting_again": (
                "palaia está iniciando {name!r} de nuevo porque ya no estaba en este servidor, "
                "por ejemplo tras una restauración. Puede tardar unos minutos."
            ),
            "still_starting": (
                "palaia todavía está trabajando con {name!r}, por ejemplo descargándolo. palaia "
                "lo conecta por sí solo cuando termine."
            ),
            "not_downloaded": (
                "palaia no pudo descargar {name!r}, así que no está en marcha. palaia lo vuelve "
                "a intentar por sí solo. Solución, si sigue así: comprueba que este servidor "
                "llega a internet. El motivo: {reason}"
            ),
            "not_started_again": (
                "palaia no pudo iniciar {name!r} de nuevo. Lo vuelve a intentar por sí solo. El "
                "motivo: {reason}"
            ),
            "supervisor_down": (
                "El supervisor de complementos de palaia no responde en este servidor, así que "
                "{name!r} no está conectado. palaia lo conecta por sí solo en cuanto el "
                "supervisor esté en marcha. Solución, si sigue así: actualiza palaia con su "
                "instalador actual, que inicia el supervisor."
            ),
            "approval_unknown": (
                "{name!r} ya no está en este servidor, y una versión anterior de palaia no "
                "guardó qué versión y qué permisos aprobaste, así que palaia no lo inicia de "
                "nuevo. Solución: elimina {name!r}, conserva sus datos e instálalo otra vez."
            ),
            "start_settings_changed": (
                "{name!r} ya no está en este servidor, y uno de sus ajustes guardados falta o "
                "ha cambiado desde que lo aprobaste, así que palaia no lo inicia de nuevo. "
                "Solución: elimina {name!r}, conserva sus datos, instálalo otra vez e introduce "
                "sus ajustes."
            ),
            "data_unsure": (
                "palaia no puede saber si los datos de este servidor son los de {name!r}, así "
                "que no lo inicia de nuevo. Solución: elimina {name!r}, conserva sus datos e "
                "instálalo otra vez."
            ),
            "data_unchecked": (
                "palaia no puede comprobar ahora si los datos de este servidor son los de "
                "{name!r}, así que todavía no lo inicia de nuevo. palaia lo vuelve a intentar "
                "por sí solo. Solución, si sigue así: actualiza palaia con su instalador "
                "actual."
            ),
            "started_empty": (
                "{name!r} está en marcha de nuevo. Si había guardado datos propios, ahora "
                "faltan: no estaban en este servidor, y una copia de seguridad de palaia no los "
                "contiene. Si todavía tienes el servidor en el que estaba antes, los datos "
                "siguen allí."
            ),
            "required_missing": (
                "{name!r} necesita el ajuste {settings}; no puede quedarse sin valor. "
                "Introduce un valor."
            ),
            "required_first": (
                "La nueva versión de {name!r} no funciona sin el ajuste {settings}. "
                "Introdúcelo primero en los ajustes del complemento y actualiza después."
            ),
            "settings_back_at_start": (
                "palaia aún no pudo restaurar los ajustes anteriores; lo hará en su próximo "
                "inicio. Reinicia palaia."
            ),
            "settings_back_elsewhere": (
                "Un cambio de ajustes de {name!r} se interrumpió, y el servidor con ese "
                "nombre ahora se conecta a otra dirección, así que palaia no le dio ninguno "
                "de los ajustes anteriores del complemento. Desinstala el complemento e "
                "instálalo de nuevo."
            ),
            "settings_not_back": (
                "palaia no pudo restaurar los ajustes anteriores; consulta el registro del hub."
            ),
        },
        "fr": {
            "consent_invalid": (
                "Ce lien d'installation est absent, déjà utilisé, expiré ou émis pour une autre "
                "entrée. Rouvre l'entrée et confirme le consentement avant d'installer."
            ),
            "settings_invalid": "les réglages ne sont pas valides",
            "config_invalid": (
                "Les réglages de ce module ne peuvent pas être convertis en configuration de "
                "serveur : {problems}. Les noms de champs du config_schema de l'entrée doivent "
                "pouvoir servir de noms de variables d'environnement (lettres, chiffres, "
                "tirets bas)."
            ),
            "secret_name_taken": (
                "Le réglage {field_name} de {entry_id!r} serait stocké sous un nom qu'un autre "
                "module installé utilise déjà. Désinstalle d'abord ce module."
            ),
            "unknown_setting": (
                "{name!r} n'a aucun réglage nommé {settings}. N'envoie que les réglages que "
                "son formulaire affiche."
            ),
            "empty_secret": (
                "Le réglage secret {key} de {name!r} est vide. Saisis sa valeur ou laisse-le "
                "de côté."
            ),
            "no_port": (
                "{name!r} n'indique pas sur quel port son serveur MCP écoute, donc palaia ne "
                "peut pas s'y connecter."
            ),
            "host_folders": (
                "{name!r} demande un dossier sur ce serveur ({folders}). Les modules n'ont que "
                "leur propre stockage ; palaia ne partage aucun dossier du serveur avec eux."
            ),
            "no_image": "{name!r} ne déclare aucune image à installer.",
            "lookup_failed": "impossible de consulter {image!r} : {reason}",
            "cannot_be_started": "{name!r} ne peut pas être démarré : {reason}",
            "could_not_start": "{name!r} n'a pas pu être démarré : {reason}",
            "stopped_early": (
                "{name!r} s'est arrêté juste après son démarrage (code de sortie {exit_code})."
            ),
            "stopped_early_said": (
                "{name!r} s'est arrêté juste après son démarrage (code de sortie {exit_code}). "
                "Son dernier message : {output}"
            ),
            "not_ready": (
                "{name!r} n'est pas devenu prêt en {seconds} secondes "
                "(état : {state}, santé : {health})."
            ),
            "health_none": "aucune",
            "keeps_differently": (
                "La nouvelle version de {name!r} conserve le réglage {settings} autrement. "
                "Désinstalle-le et réinstalle-le pour saisir ses réglages."
            ),
            "remote_source": (
                "Une entrée « remote » ne peut pas s'installer depuis une source de type "
                "{source_type!r}."
            ),
            "kind_skill": "une skill",
            "kind_mcpb": "un paquet téléchargeable",
            "kind_plugin": "un plugin",
            "not_installable_here": (
                "{name!r} est {label} : installe-le plutôt depuis la page de connexion ; la "
                "place de marché ne fait que le lister ici."
            ),
            "already_installed": (
                "{name!r} est déjà installé. Désinstalle-le d'abord ou mets-le à jour."
            ),
            "install_changed": (
                "Ce que {name!r} installerait a changé depuis ta vérification. Rouvre l'entrée, "
                "lis le consentement et confirme de nouveau."
            ),
            "secret_in_use": (
                "Un autre module utilise le réglage enregistré {settings}. Réessaie quand son "
                "installation ou sa mise à jour sera terminée."
            ),
            "secret_unreadable": (
                "Le secret enregistré {name} est illisible ({error}), donc palaia ne pourrait "
                "pas le remettre si l'installation échouait. Rien n'a été modifié. Saisis de "
                "nouveau ce secret ou supprime-le, puis réinstalle."
            ),
            "same_name": (
                "{name!r} s'exécuterait sous le même nom que le module installé {other!r}. "
                "Désinstalle d'abord celui-ci."
            ),
            "curator_profile": (
                "Le jeu d'outils du curateur ne monte jamais de serveur externe : il fait "
                "tourner un modèle sur tes propres notes, et un outil externe dans cette "
                "session pourrait les exfiltrer."
            ),
            "no_profile": "Aucun jeu d'outils au chemin {path!r}.",
            "not_installed": "Aucun module n'est installé sous {key!r}.",
            "unknown_option": (
                "{value!r} ne fait pas partie des choix du réglage {key!r} de {name!r} ({choices})."
            ),
            "repeated_option": (
                "{value!r} est choisi deux fois dans le réglage {key!r} de {name!r}."
            ),
            "kept_data_of_other": (
                "{name!r} reprendrait des données qui ne sont pas les siennes : ce serveur "
                "conserve encore au même endroit les données du module retiré {other!r} "
                "({entry_id}, clé {key}). Rien n'a été installé. Solution : si tu n'as plus"
                " besoin de ces données, supprime-les dans Modules › Installés › Données "
                "conservées, puis réinstalle {name!r}."
            ),
            "kept_data_unknown": (
                "{name!r} pourrait reprendre des données qui ne sont pas les siennes : ce "
                "serveur conserve des données sous la clé {key} et palaia ne peut pas "
                "savoir à quel module elles appartiennent. Rien n'a été installé. Solution "
                ": si tu n'as plus besoin de ces données, supprime-les dans Modules › "
                "Installés › Données conservées, puis réinstalle {name!r}."
            ),
            "kept_data_unchecked": (
                "palaia ne peut pas vérifier pour le moment si les données d'un autre "
                "module se trouvent là où {name!r} placerait les siennes. Rien n'a été "
                "installé. Solution : réessaie dans une minute ; si cela ne suffit pas, "
                "mets palaia à jour avec son installateur actuel."
            ),
            "update_other_source": (
                "Ce que la place de marché propose maintenant sous l'identifiant de {name!r} "
                "est un autre module : il vient d'une autre source ou d'une autre image que "
                "celui que tu as installé. palaia ne fait pas cette mise à jour, car l'autre "
                "recevrait les données et les clés de {name!r}. Solution : retire {name!r} "
                "en choisissant si ses données sont supprimées, puis installe l'autre."
            ),
            "data_not_its_own": (
                "Les données qui occupent sur ce serveur l'emplacement de {name!r} ne sont "
                "pas celles avec lesquelles il a été installé, par exemple parce qu'une "
                "sauvegarde a été restaurée. palaia ne les utilise pas et ne les supprime "
                "pas. Rien n'a été modifié. Solution : retire {name!r} en conservant ses "
                "données. Elles apparaissent alors sous Modules › Installés › Données "
                "conservées, où tu peux les supprimer ; réinstalle ensuite {name!r}."
            ),
            "data_unproven": (
                "palaia ne peut pas vérifier maintenant si les données de ce serveur sont "
                "celles de {name!r}, donc il ne les supprime pas. Rien n'a été retiré. "
                "Solution : mets palaia à jour avec son programme d'installation actuel, "
                "puis réessaie."
            ),
            "no_kept_data": ("palaia ne conserve aucune donnée d'un module retiré sous {key!r}."),
            "kept_data_changed": (
                "Les données conservées de {name!r} ne sont plus celles que tu as vues : "
                "d'autres ont pris leur place. Rien n'a été supprimé. Regarde de nouveau les "
                "données conservées et confirme encore une fois."
            ),
            "addon_replaced": (
                "{name!r} n'est plus l'installation que tu as vue : le module a été retiré puis "
                "réinstallé depuis. Rien n'a été retiré. Regarde de nouveau les modules "
                "installés et confirme encore une fois."
            ),
            "kept_data_in_use": (
                "{name!r} est de nouveau installé et utilise ces données. Retire-le en choisissant "
                "de supprimer ses données, ou garde les deux."
            ),
            "cannot_delete_data_now": (
                "palaia ne peut pas supprimer les données de {name!r} pour le moment : {reason}"
            ),
            "only_container": (
                "Seul un module en conteneur peut être mis à jour en un clic : reconnecte un "
                "serveur remote/stdio via son propre formulaire de modification."
            ),
            "older_palaia": (
                "{name!r} a été installé par un palaia plus ancien qui exécutait les modules "
                "autrement. Désinstalle-le et réinstalle-le."
            ),
            "no_longer_listed": (
                "La place de marché ne liste plus {entry_id!r} : mise à jour impossible."
            ),
            "update_changed": (
                "La version vers laquelle {name!r} serait mis à jour a changé depuis ta "
                "vérification. Vérifie de nouveau la mise à jour et confirme."
            ),
            "setting_gone": (
                "Le réglage enregistré {env} de {name!r} a disparu ; désinstalle le module et "
                "réinstalle-le."
            ),
            "rights_unknown": (
                "palaia ne sait pas avec quels droits la version en cours de {name!r} a été "
                "approuvée, donc il ne pourrait pas la restaurer si la mise à jour échouait. "
                "Désinstalle-le et réinstalle-le."
            ),
            "outcome_restored": "palaia a redémarré la version précédente.",
            "outcome_not_restored": (
                "palaia n'a pas pu non plus redémarrer la version précédente ; consulte le "
                "journal du module."
            ),
            "cannot_update_now": "{name!r} ne peut pas être mis à jour maintenant : {reason}",
            "other_settings": (
                "{name!r} tourne avec d'autres réglages que ceux enregistrés par palaia (un "
                "réglage a changé après le démarrage), donc palaia ne pourrait pas le "
                "restaurer exactement si la mise à jour échouait. Rien n'a été modifié. "
                "Désinstalle-le et réinstalle-le."
            ),
            "cannot_remove_now": "{name!r} ne peut pas être retiré maintenant : {reason}",
            "not_saved_install": (
                "palaia n'a pas pu enregistrer l'installation ({reason}). Libère de la place "
                "sur le disque du serveur, puis réessaie."
            ),
            "not_saved_update": (
                "palaia n'a pas pu enregistrer la mise à jour ({reason}). Libère de la place "
                "sur le disque du serveur, puis réessaie."
            ),
            "not_saved_settings": (
                "palaia n'a pas pu enregistrer les réglages ({reason}). Libère de la place "
                "sur le disque du serveur, puis réessaie."
            ),
            "held_back": (
                "Le module {name!r} tourne avec une version ou des réglages que palaia n'a pas "
                "approuvés, donc palaia ne le connecte pas. Mets-le à jour dans Modules ou "
                "désinstalle-le et réinstalle-le."
            ),
            "starting": (
                "En cours de démarrage. Il peut mettre jusqu'à {seconds} secondes à répondre."
            ),
            "starting_again": (
                "palaia redémarre {name!r}, car il n'était plus sur ce serveur, par exemple "
                "après une restauration. Cela peut prendre quelques minutes."
            ),
            "still_starting": (
                "palaia travaille encore sur {name!r}, par exemple il le télécharge. palaia le "
                "connecte de lui-même une fois que c'est terminé."
            ),
            "not_downloaded": (
                "palaia n'a pas pu télécharger {name!r}, donc il ne tourne pas. palaia réessaie "
                "de lui-même. Solution, si cela persiste : vérifie que ce serveur a accès à "
                "internet. La raison : {reason}"
            ),
            "not_started_again": (
                "palaia n'a pas pu redémarrer {name!r}. Il réessaie de lui-même. La raison : "
                "{reason}"
            ),
            "supervisor_down": (
                "Le superviseur des modules de palaia ne répond pas sur ce serveur, donc "
                "{name!r} n'est pas connecté. palaia le connecte de lui-même dès que le "
                "superviseur tourne. Solution, si cela persiste : mets palaia à jour avec son "
                "programme d'installation actuel, qui démarre le superviseur."
            ),
            "approval_unknown": (
                "{name!r} n'est plus sur ce serveur, et une ancienne version de palaia n'a pas "
                "enregistré la version et les droits que tu as approuvés, donc palaia ne le "
                "redémarre pas. Solution : retire {name!r} en conservant ses données, puis "
                "réinstalle-le."
            ),
            "start_settings_changed": (
                "{name!r} n'est plus sur ce serveur, et l'un de ses réglages enregistrés manque "
                "ou a changé depuis ton approbation, donc palaia ne le redémarre pas. Solution "
                ": retire {name!r} en conservant ses données, puis réinstalle-le et saisis ses "
                "réglages."
            ),
            "data_unsure": (
                "palaia ne peut pas savoir si les données de ce serveur sont celles de "
                "{name!r}, donc il ne le redémarre pas. Solution : retire {name!r} en "
                "conservant ses données, puis réinstalle-le."
            ),
            "data_unchecked": (
                "palaia ne peut pas vérifier maintenant si les données de ce serveur sont "
                "celles de {name!r}, donc il ne le redémarre pas encore. palaia réessaie de "
                "lui-même. Solution, si cela persiste : mets palaia à jour avec son programme "
                "d'installation actuel."
            ),
            "started_empty": (
                "{name!r} tourne de nouveau. S'il avait enregistré ses propres données, elles "
                "manquent maintenant : elles n'étaient pas sur ce serveur, et une sauvegarde de "
                "palaia ne les contient pas. Si tu as encore le serveur où il tournait avant, "
                "les données y sont toujours."
            ),
            "required_missing": (
                "{name!r} a besoin du réglage {settings}, il ne peut pas rester vide. "
                "Saisis une valeur."
            ),
            "required_first": (
                "La nouvelle version de {name!r} ne fonctionne pas sans le réglage {settings}. "
                "Saisis-le d'abord dans les réglages du module, puis mets-le à jour."
            ),
            "settings_back_at_start": (
                "palaia n'a pas encore pu remettre les réglages précédents ; il le fera à "
                "son prochain démarrage. Redémarre palaia."
            ),
            "settings_back_elsewhere": (
                "Un changement de réglages de {name!r} a été interrompu, et le serveur à ce "
                "nom se connecte maintenant à une autre adresse : palaia ne lui a donc donné "
                "aucun des réglages précédents du module. Désinstalle le module et "
                "réinstalle-le."
            ),
            "settings_not_back": (
                "palaia n'a pas pu remettre les réglages précédents ; consulte le journal du hub."
            ),
        },
        "it": {
            "consent_invalid": (
                "Questo link di installazione manca, è già stato usato, è scaduto o è stato "
                "emesso per un'altra voce. Riapri la voce e conferma il consenso prima di "
                "installare."
            ),
            "settings_invalid": "le impostazioni non sono valide",
            "config_invalid": (
                "Le impostazioni di questo componente aggiuntivo non possono diventare una "
                "configurazione del server: {problems}. I nomi dei campi del config_schema "
                "della voce devono poter essere usati come nomi di variabili d'ambiente "
                "(lettere, cifre, trattini bassi)."
            ),
            "secret_name_taken": (
                "L'impostazione {field_name} di {entry_id!r} verrebbe salvata con un nome che "
                "un altro componente aggiuntivo installato usa già. Disinstalla prima quel "
                "componente."
            ),
            "unknown_setting": (
                "{name!r} non ha nessuna impostazione chiamata {settings}. Invia solo le "
                "impostazioni che il suo modulo mostra."
            ),
            "empty_secret": (
                "L'impostazione segreta {key} di {name!r} è vuota. Inserisci il suo valore "
                "oppure lasciala fuori."
            ),
            "no_port": (
                "{name!r} non indica su quale porta ascolta il suo server MCP, quindi palaia "
                "non può collegarsi."
            ),
            "host_folders": (
                "{name!r} chiede una cartella su questo server ({folders}). I componenti "
                "aggiuntivi ricevono solo il proprio spazio; palaia non condivide cartelle del "
                "server con loro."
            ),
            "no_image": "{name!r} non dichiara nessuna immagine da installare.",
            "lookup_failed": "impossibile consultare {image!r}: {reason}",
            "cannot_be_started": "{name!r} non può essere avviato: {reason}",
            "could_not_start": "{name!r} non è stato possibile avviarlo: {reason}",
            "stopped_early": (
                "{name!r} si è fermato subito dopo l'avvio (codice di uscita {exit_code})."
            ),
            "stopped_early_said": (
                "{name!r} si è fermato subito dopo l'avvio (codice di uscita {exit_code}). "
                "Il suo ultimo messaggio: {output}"
            ),
            "not_ready": (
                "{name!r} non è diventato pronto entro {seconds} secondi "
                "(stato: {state}, salute: {health})."
            ),
            "health_none": "nessuna",
            "keeps_differently": (
                "La nuova versione di {name!r} conserva l'impostazione {settings} in modo "
                "diverso. Disinstallalo e installalo di nuovo per inserire le sue impostazioni."
            ),
            "remote_source": (
                "Una voce «remote» non può essere installata da una fonte di tipo {source_type!r}."
            ),
            "kind_skill": "una skill",
            "kind_mcpb": "un pacchetto scaricabile",
            "kind_plugin": "un plugin",
            "not_installable_here": (
                "{name!r} è {label}: installalo invece dalla pagina di collegamento; il "
                "marketplace lo elenca solo qui."
            ),
            "already_installed": (
                "{name!r} è già installato. Disinstallalo prima oppure aggiornalo."
            ),
            "install_changed": (
                "Ciò che {name!r} installerebbe è cambiato da quando l'hai controllato. Riapri "
                "la voce, leggi il consenso e conferma di nuovo."
            ),
            "secret_in_use": (
                "Un altro componente aggiuntivo usa l'impostazione salvata {settings}. Riprova "
                "quando la sua installazione o il suo aggiornamento sarà finito."
            ),
            "secret_unreadable": (
                "Il segreto salvato {name} non può essere letto ({error}), quindi palaia non "
                "potrebbe ripristinarlo se l'installazione fallisse. Non è stato cambiato "
                "nulla. Inserisci di nuovo quel segreto oppure eliminalo, poi installa di "
                "nuovo."
            ),
            "same_name": (
                "{name!r} verrebbe eseguito con lo stesso nome del componente installato "
                "{other!r}. Disinstalla prima quello."
            ),
            "curator_profile": (
                "Il set di strumenti del curatore non monta mai un server esterno: esegue un "
                "modello sulle tue note, e uno strumento esterno in quella sessione potrebbe "
                "esfiltrarle."
            ),
            "no_profile": "Nessun set di strumenti al percorso {path!r}.",
            "not_installed": "Nessun componente aggiuntivo installato con {key!r}.",
            "unknown_option": (
                "{value!r} non è tra le scelte dell'impostazione {key!r} di {name!r} ({choices})."
            ),
            "repeated_option": (
                "{value!r} è scelto due volte nell'impostazione {key!r} di {name!r}."
            ),
            "kept_data_of_other": (
                "{name!r} prenderebbe dati non suoi: questo server conserva ancora nello "
                "stesso posto i dati del componente rimosso {other!r} ({entry_id}, chiave "
                "{key}). Non è stato installato nulla. Soluzione: se quei dati non ti "
                "servono più, eliminali in Componenti aggiuntivi › Installati › Dati "
                "conservati, poi installa di nuovo {name!r}."
            ),
            "kept_data_unknown": (
                "{name!r} potrebbe prendere dati non suoi: questo server conserva dati con "
                "la chiave {key} e palaia non può sapere a quale componente appartengono. "
                "Non è stato installato nulla. Soluzione: se quei dati non ti servono più, "
                "eliminali in Componenti aggiuntivi › Installati › Dati conservati, poi "
                "installa di nuovo {name!r}."
            ),
            "kept_data_unchecked": (
                "palaia non può controllare ora se dove {name!r} salverebbe i suoi dati ci "
                "sono quelli di un altro componente. Non è stato installato nulla. "
                "Soluzione: riprova tra un minuto; se non basta, aggiorna palaia con il suo"
                " programma di installazione attuale."
            ),
            "update_other_source": (
                "Quello che il marketplace offre ora con l'id di {name!r} è un altro "
                "componente: viene da un'altra fonte o da un'altra immagine rispetto a "
                "quello che hai installato. palaia non lo aggiorna, perché l'altro "
                "riceverebbe i dati e le chiavi di {name!r}. Soluzione: rimuovi {name!r}, "
                "scegliendo se eliminare i suoi dati, poi installa l'altro."
            ),
            "data_not_its_own": (
                "I dati che su questo server occupano lo spazio di {name!r} non sono quelli "
                "con cui è stato installato, per esempio perché è stato ripristinato un "
                "backup. palaia non li usa e non li elimina. Non è stato cambiato nulla. "
                "Soluzione: rimuovi {name!r} e conserva i suoi dati. I dati compaiono poi in "
                "Componenti aggiuntivi › Installati › Dati conservati, dove puoi eliminarli; "
                "poi installa di nuovo {name!r}."
            ),
            "data_unproven": (
                "palaia non può verificare ora se i dati su questo server sono quelli di "
                "{name!r}, quindi non li elimina. Non è stato rimosso nulla. Soluzione: "
                "aggiorna palaia con il suo programma di installazione attuale, poi riprova."
            ),
            "no_kept_data": ("palaia non conserva dati di un componente rimosso con {key!r}."),
            "kept_data_changed": (
                "I dati conservati di {name!r} non sono più quelli che hai visto: al loro "
                "posto ora ce ne sono altri. Non è stato eliminato nulla. Guarda di nuovo i "
                "dati conservati e conferma ancora una volta."
            ),
            "addon_replaced": (
                "{name!r} non è più l'installazione che hai visto: da allora è stato rimosso e "
                "installato di nuovo. Non è stato rimosso nulla. Guarda di nuovo i componenti "
                "installati e conferma ancora una volta."
            ),
            "kept_data_in_use": (
                "{name!r} è di nuovo installato e usa questi dati. Rimuovilo scegliendo di "
                "eliminare i suoi dati, oppure tieni entrambi."
            ),
            "cannot_delete_data_now": ("palaia non può eliminare ora i dati di {name!r}: {reason}"),
            "only_container": (
                "Solo un componente aggiuntivo in container si aggiorna con un clic: ricollega "
                "un server remote/stdio dal suo modulo di modifica."
            ),
            "older_palaia": (
                "{name!r} è stato installato da un palaia più vecchio che eseguiva i "
                "componenti aggiuntivi in modo diverso. Disinstallalo e installalo di nuovo."
            ),
            "no_longer_listed": (
                "Il marketplace non elenca più {entry_id!r}: impossibile aggiornare."
            ),
            "update_changed": (
                "La versione a cui si aggiornerebbe {name!r} è cambiata da quando l'hai "
                "controllata. Controlla di nuovo l'aggiornamento e conferma."
            ),
            "setting_gone": (
                "L'impostazione salvata {env} di {name!r} non c'è più; disinstallalo e "
                "installalo di nuovo."
            ),
            "rights_unknown": (
                "palaia non sa con quali permessi sia stata approvata la versione in "
                "esecuzione di {name!r}, quindi non potrebbe ripristinarla se "
                "l'aggiornamento fallisse. Disinstallalo e installalo di nuovo."
            ),
            "outcome_restored": "palaia ha riavviato la versione precedente.",
            "outcome_not_restored": (
                "palaia non è riuscito nemmeno a riavviare la versione precedente; guarda il "
                "log del componente."
            ),
            "cannot_update_now": "{name!r} non può essere aggiornato ora: {reason}",
            "other_settings": (
                "{name!r} è in esecuzione con impostazioni diverse da quelle registrate da "
                "palaia (un'impostazione è cambiata dopo l'avvio), quindi palaia non potrebbe "
                "ripristinarlo esattamente se l'aggiornamento fallisse. Non è stato cambiato "
                "nulla. Disinstallalo e installalo di nuovo."
            ),
            "cannot_remove_now": "{name!r} non può essere rimosso ora: {reason}",
            "not_saved_install": (
                "palaia non è riuscito a salvare l'installazione ({reason}). Libera spazio sul "
                "disco del server, poi riprova."
            ),
            "not_saved_update": (
                "palaia non è riuscito a salvare l'aggiornamento ({reason}). Libera spazio sul "
                "disco del server, poi riprova."
            ),
            "not_saved_settings": (
                "palaia non è riuscito a salvare le impostazioni ({reason}). Libera spazio sul "
                "disco del server, poi riprova."
            ),
            "held_back": (
                "Il componente aggiuntivo {name!r} esegue una versione o impostazioni che "
                "palaia non ha approvato, quindi palaia non lo collega. Aggiornalo in "
                "Componenti aggiuntivi oppure disinstallalo e installalo di nuovo."
            ),
            "starting": "Si sta avviando. Può metterci fino a {seconds} secondi a rispondere.",
            "starting_again": (
                "palaia sta riavviando {name!r}, perché non era più su questo server, per "
                "esempio dopo un ripristino. Può richiedere qualche minuto."
            ),
            "still_starting": (
                "palaia sta ancora lavorando su {name!r}, per esempio lo sta scaricando. palaia "
                "lo collega da solo appena ha finito."
            ),
            "not_downloaded": (
                "palaia non è riuscito a scaricare {name!r}, quindi non è in esecuzione. palaia "
                "riprova da solo. Soluzione, se resta così: controlla che questo server "
                "raggiunga internet. Il motivo: {reason}"
            ),
            "not_started_again": (
                "palaia non è riuscito a riavviare {name!r}. Riprova da solo. Il motivo: {reason}"
            ),
            "supervisor_down": (
                "Il supervisore dei componenti aggiuntivi di palaia non risponde su questo "
                "server, quindi {name!r} non è collegato. palaia lo collega da solo appena il "
                "supervisore è in esecuzione. Soluzione, se resta così: aggiorna palaia con il "
                "suo programma di installazione attuale, che avvia il supervisore."
            ),
            "approval_unknown": (
                "{name!r} non è più su questo server, e una versione precedente di palaia non "
                "ha salvato quale versione e quali permessi hai approvato, quindi palaia non lo "
                "riavvia. Soluzione: rimuovi {name!r}, conserva i suoi dati e installalo di "
                "nuovo."
            ),
            "start_settings_changed": (
                "{name!r} non è più su questo server, e una delle sue impostazioni salvate "
                "manca o è cambiata da quando l'hai approvato, quindi palaia non lo riavvia. "
                "Soluzione: rimuovi {name!r}, conserva i suoi dati, installalo di nuovo e "
                "inserisci le sue impostazioni."
            ),
            "data_unsure": (
                "palaia non può sapere se i dati su questo server sono quelli di {name!r}, "
                "quindi non lo riavvia. Soluzione: rimuovi {name!r}, conserva i suoi dati e "
                "installalo di nuovo."
            ),
            "data_unchecked": (
                "palaia non può verificare ora se i dati su questo server sono quelli di "
                "{name!r}, quindi non lo riavvia ancora. palaia riprova da solo. Soluzione, se "
                "resta così: aggiorna palaia con il suo programma di installazione attuale."
            ),
            "started_empty": (
                "{name!r} è di nuovo in esecuzione. Se aveva salvato dati propri, ora mancano: "
                "non erano su questo server, e un backup di palaia non li contiene. Se hai "
                "ancora il server su cui era prima, i dati sono lì."
            ),
            "required_missing": (
                "{name!r} ha bisogno dell'impostazione {settings}, non può restare senza "
                "valore. Inserisci un valore."
            ),
            "required_first": (
                "La nuova versione di {name!r} non funziona senza l'impostazione {settings}. "
                "Inseriscila prima nelle impostazioni del componente aggiuntivo, poi aggiorna."
            ),
            "settings_back_at_start": (
                "palaia non è ancora riuscito a ripristinare le impostazioni precedenti; lo "
                "farà al prossimo avvio. Riavvia palaia."
            ),
            "settings_back_elsewhere": (
                "Una modifica delle impostazioni di {name!r} è stata interrotta, e il server "
                "con quel nome ora si collega a un altro indirizzo, quindi palaia non gli ha "
                "dato nessuna delle impostazioni precedenti del componente aggiuntivo. "
                "Disinstalla il componente aggiuntivo e installalo di nuovo."
            ),
            "settings_not_back": (
                "palaia non è riuscito a ripristinare le impostazioni precedenti; consulta il "
                "log dell'hub."
            ),
        },
    },
)


class _ReconcileIncomplete(RuntimeError):
    """Add-ons the start could not settle yet; the others were checked.

    ``failed``: the check failed for a reason other than the supervisor
    being down. ``waiting``: the container does not run, so where it will
    listen is not known yet (#1172). Both stay held and are tried again.
    """

    def __init__(self, failed: set[str], waiting: set[str] | None = None) -> None:
        waiting = waiting or set()
        parts = []
        if failed:
            parts.append(f"could not check {', '.join(sorted(failed))}")
        if waiting:
            parts.append(f"not running yet: {', '.join(sorted(waiting))}")
        super().__init__("; ".join(parts))
        self.keys = failed | waiting


class _NotRunning(RuntimeError):
    """The container does not run, so it has no address to connect to (#1172)."""


class _NotStarted(RuntimeError):
    """There is no container, or one that was created and never started: not
    one the owner stopped, so palaia starts the approved version (#1293)."""


#: The catalog entry whose add-on had route settings of its own before
#: SPEC-709 (palaia-browser 0.2).
ROUTE_SETTINGS_ENTRY = "palaia.browser"
#: Those settings, by field name (``ROUTE`` … as environment variables).
ROUTE_FIELDS: tuple[str, ...] = (
    "route",
    "proxy_url",
    "proxy_username",
    "proxy_password",
    "tailscale_auth_key",
    "tailscale_exit_node",
)
_ROUTE_ENVS = frozenset(name.upper() for name in ROUTE_FIELDS)
_ROUTE_MODES: frozenset[str] = frozenset({"env", "settings", "ignored"})


@dataclass(frozen=True, slots=True)
class AddonRouteInfo:
    """An installed container add-on, as the network route lists it (SPEC-709)."""

    #: The supervisor's key; the route's component is ``addon:<addon_key>``.
    addon_key: str
    upstream_key: str
    #: The name the owner knows it by.
    name: str
    #: How it takes the route (its listing's ``network_route``).
    mode: AddonRouteMode


@dataclass(frozen=True, slots=True)
class MigratedRoute:
    """An add-on's own route settings, found for palaia's route to adopt
    (SPEC-709 "Migration"). Secrets by their names in the secret store,
    never by value."""

    addon_key: str
    upstream_key: str
    #: ``direct`` only for one that still has a credential stored: it is
    #: adopted without an override, so the credential is not lost.
    route: Literal["direct", "proxy", "tailscale"]
    proxy_url: str | None
    proxy_username: str | None
    tailscale_exit_node: str | None
    #: Where its proxy password is stored, if it has one.
    proxy_password_secret: str | None
    #: Where its Tailscale auth key is stored, if it has one.
    tailscale_auth_key_secret: str | None


def _has_route_fields(record: InstalledAddonRecord) -> bool:
    return any(env in _ROUTE_ENVS for env in [*record.plain_env, *record.secret_env])


def _schema_without_route_fields(schema: dict[str, Any] | None) -> dict[str, Any] | None:
    """A settings form without the route fields (they are palaia's now)."""
    if schema is None:
        return None
    result = dict(schema)
    properties = schema.get("properties")
    if isinstance(properties, dict):
        result["properties"] = {k: v for k, v in properties.items() if k not in ROUTE_FIELDS}
    required = schema.get("required")
    if isinstance(required, list):
        result["required"] = [k for k in required if k not in ROUTE_FIELDS]
    return result


class MarketInstallError(RuntimeError):
    """An install/update/consent request cannot be honored.

    The message is plain language, safe to return to the dashboard
    verbatim — it never interpolates a secret value (every place a secret
    could appear instead names the secret by field/name only, the same
    rule :mod:`palaia_hub.upstream.secrets` already holds to).

    ``text`` is the same message to keep for later, in the language it is
    asked for then.
    """

    def __init__(self, message: str | Text) -> None:
        super().__init__(str(message))
        self.text = message


class _NotStartedAsApproved(MarketInstallError):
    """An add-on whose container is gone cannot be started again as the owner
    approved it, or its data cannot be told (#1293); ``text`` says what to do."""


# --------------------------------------------------------------- consent


@dataclass
class _ConsentEntry:
    entry_id: str
    expires_at: float
    #: Issue #349: the hash of what the owner was shown — command, address
    #: or image. The install re-derives it and refuses a mismatch.
    plan_hash: str = ""
    used: bool = False


def _problems(exc: Exception) -> str:
    """An error's text for the owner, without the values that were checked.

    Pydantic's own text repeats the input, and an add-on's input carries
    its secret settings (#807). Each problem keeps where it is and what is
    wrong; the validators name fields, never their values.
    """
    if not isinstance(exc, ValidationError):
        return str(exc)
    parts = []
    for error in exc.errors(include_url=False, include_input=False, include_context=False):
        where = ".".join(str(part) for part in error["loc"])
        parts.append(f"{where}: {error['msg']}" if where else error["msg"])
    return "; ".join(parts) or _T("settings_invalid")


def _upstream_config(**fields: Any) -> UpstreamConfig:
    """Build the upstream config, turning a schema refusal into the install
    error the caller already maps to a 400 (issue #397): a config field
    named `api-key` becomes an env var `API-KEY`, which the upstream
    schema rejects — that used to surface as a 500 after the secret was
    already stored."""
    try:
        return UpstreamConfig(**fields)
    except ValidationError as exc:
        raise MarketInstallError(_T("config_invalid", problems=_problems(exc))) from exc


def _reads_the_internet(entry: MarketEntry) -> bool:
    """An add-on with the ``network`` permission hands the AI what it read
    on the internet, so palaia marks its tool results as untrusted content
    (:mod:`palaia_hub.upstream.untrusted`, #493)."""
    return "network" in entry.permissions


class ConsentStore:
    """Short-lived, single-use consent tokens (deliverable #3).

    The dashboard's consent screen itself is just ``GET
    /api/market/entry/{id}`` (already carries kind/source/verified/
    permissions) rendered with a confirm button; this store is what makes
    skipping that screen structurally impossible rather than a UI
    convention — ``install`` refuses without a token this store issued
    for the *same* entry, unused, unexpired.
    """

    def __init__(self, *, ttl_seconds: float = CONSENT_TTL_SECONDS) -> None:
        self._ttl = ttl_seconds
        self._tokens: dict[str, _ConsentEntry] = {}

    def issue(self, entry_id: str, *, plan_hash: str = "") -> tuple[str, float]:
        self._prune()
        token = secrets_module.token_urlsafe(24)
        expires_at = time.time() + self._ttl
        self._tokens[token] = _ConsentEntry(
            entry_id=entry_id, expires_at=expires_at, plan_hash=plan_hash
        )
        return token, expires_at

    def _prune(self) -> None:
        """Drop expired and used tokens (issue #397: nothing pruned them, so
        every consent screen ever opened stayed in memory)."""
        now = time.time()
        for key in [k for k, entry in self._tokens.items() if entry.used or entry.expires_at < now]:
            del self._tokens[key]

    def consume(self, token: str, entry_id: str) -> str:
        """Raise :class:`MarketInstallError` unless ``token`` was issued for
        ``entry_id``, is unused and unexpired — then mark it used and return
        the plan hash it was bound to (issue #349)."""
        entry = self._tokens.pop(token, None)
        if (
            entry is None
            or entry.used
            or entry.expires_at < time.time()
            or entry.entry_id != entry_id
        ):
            raise MarketInstallError(_T("consent_invalid"))
        return entry.plan_hash


# ----------------------------------------------------------- config split


def _secret_name(entry_id: str, field_name: str) -> str:
    """Where a secret setting of ``entry_id`` is stored.

    Distinct entries get distinct names: ``acme.keyed`` and ``acme_keyed``
    once both wrote to ``market.acme_keyed.<field>``, so installing one
    replaced the other's key (rc16 review H4.1). Whenever cleaning changed
    the id, a short hash of the original keeps the names apart, as
    :func:`_addon_key` does for container names.
    """
    slug = entry_id.replace(".", "_").replace("/", "_")
    if slug != entry_id:
        slug = f"{slug}-{hashlib.sha256(entry_id.encode('utf-8')).hexdigest()[:8]}"
    return f"market.{slug}.{field_name}"


def _distinct_secret_name(entry_id: str, field_name: str) -> str:
    """A second name for a secret setting of ``entry_id``, always hashed.

    Used when :func:`_secret_name` is already referenced by another
    install: an add-on installed by rc15 kept ``market.<slug>.<field>``
    without a hash, which is exactly the name a later entry whose id needs
    no cleaning gets (``acme.keyed`` then, ``acme_keyed`` now).
    """
    slug = entry_id.replace(".", "_").replace("/", "_")
    digest = hashlib.sha256(entry_id.encode("utf-8")).hexdigest()[:16]
    return f"market.{slug}-{digest}.{field_name}"


def _free_secret_name(entry_id: str, field_name: str, taken: frozenset[str]) -> str:
    """Where to store a secret setting: a name no other install references."""
    for name in (_secret_name(entry_id, field_name), _distinct_secret_name(entry_id, field_name)):
        if name not in taken:
            return name
    raise MarketInstallError(_T("secret_name_taken", field_name=field_name, entry_id=entry_id))


FieldClass = Literal["secret", "path", "plain"]


def _field_class(prop: Any) -> FieldClass:
    """How a submitted value for this ``config_schema`` property is kept."""
    if isinstance(prop, dict) and prop.get("type") == "secret":
        return "secret"
    if isinstance(prop, dict) and prop.get("format") == "path":
        return "path"
    return "plain"


def _field_classes(config_schema: dict[str, Any] | None) -> dict[str, FieldClass]:
    """``{field name: how its value is kept}`` for every declared field."""
    properties = (config_schema or {}).get("properties", {})
    if not isinstance(properties, dict):
        return {}
    return {str(name): _field_class(prop) for name, prop in properties.items()}


def _ordered_list(name: str, key: str, prop: Any, raw: str) -> str:
    """A value of an ``ordered-list`` setting (SPEC-304, owner decision
    2026-12-23): the chosen option values in their order, one
    comma-separated string, as the add-on reads it. Only declared options,
    each once; spaces around the commas do not count. Any other setting's
    value is returned unchanged."""
    if not isinstance(prop, dict) or prop.get("format") != ORDERED_LIST:
        return raw
    options = prop.get("options")
    allowed = [
        str(option["value"])
        for option in (options if isinstance(options, list) else [])
        if isinstance(option, dict) and "value" in option
    ]
    chosen: list[str] = []
    for part in raw.split(","):
        value = part.strip()
        if not value:
            continue
        if value not in allowed:
            raise MarketInstallError(
                _T("unknown_option", value=value, key=key, name=name, choices=", ".join(allowed))
            )
        if value in chosen:
            raise MarketInstallError(_T("repeated_option", value=value, key=key, name=name))
        chosen.append(value)
    return ", ".join(chosen)


def _properties(config_schema: dict[str, Any] | None) -> dict[str, Any]:
    properties = (config_schema or {}).get("properties", {})
    return properties if isinstance(properties, dict) else {}


def _split_config(
    entry: MarketEntry, config: dict[str, Any]
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Split submitted ``config`` values into ``(plain, secret, mounts)`` —
    each ``{field name: string value}`` — per the module docstring's
    "config fields → env / mounts / secrets" rule.

    Only fields the entry declares are accepted: the consent screen shows
    the declared settings, so an undeclared one would reach the add-on as
    an environment variable or header the owner never saw. A secret must
    not be empty; it is checked here, before anything is stored.
    """
    classes = _field_classes(entry.config_schema)
    undeclared = sorted(key for key in config if key not in classes)
    if undeclared:
        raise MarketInstallError(
            _T("unknown_setting", name=entry.name, settings=", ".join(undeclared))
        )
    plain: dict[str, str] = {}
    secret: dict[str, str] = {}
    mounts: dict[str, str] = {}
    for key, value in config.items():
        raw = "" if value is None else str(value)
        kept_as = classes[key]
        if kept_as == "secret":
            if not raw:
                raise MarketInstallError(_T("empty_secret", key=key, name=entry.name))
            secret[key] = raw
        elif kept_as == "path":
            mounts[key] = raw
        else:
            plain[key] = _ordered_list(
                entry.name, key, _properties(entry.config_schema).get(key), raw
            )
    return plain, secret, mounts


# -------------------------------------------------------------- planning


@dataclass(frozen=True, slots=True)
class InstallPlan:
    """Everything an install will do, worked out and validated before any
    of it is done (rc16 review H4.1).

    Building a plan writes nothing: no secret, no container, no upstream,
    no config. The install checks it against the owner's consent first and
    only then carries it out, undoing what it did if a later step fails.
    """

    #: The secret values to store, by secret name.
    secrets: dict[str, str]
    #: ``{ENV NAME: secret name}`` — what the record keeps for update and uninstall.
    secret_env: dict[str, str]
    #: For ``http``: the upstream to connect. ``None`` for a container,
    #: whose address is known only once it runs.
    upstream: UpstreamConfig | None = None
    #: For a container: what the supervisor starts, its key and the
    #: runtime the owner approved.
    spec: AddonSpec | None = None
    addon_key: str | None = None
    approved: ApprovedContainer | None = None
    plain_env: dict[str, str] = field(default_factory=dict)

    @property
    def image(self) -> str | None:
        return None if self.spec is None else self.spec.image


def _plan_http(
    entry: MarketEntry,
    config: dict[str, Any],
    *,
    key: str,
    display_name: str,
    url: str,
    taken: frozenset[str] = frozenset(),
    sign_in: bool = False,
) -> InstallPlan:
    plain, secret_values, _mounts = _split_config(entry, config)
    headers = {k.upper(): v for k, v in plain.items()}
    names = {field: _free_secret_name(entry.id, field, taken) for field in secret_values}
    secrets = {names[field]: value for field, value in secret_values.items()}
    auth: UpstreamAuthConfig | None = None
    if secret_values:
        # The first declared secret field is the bearer/API-key token — the
        # overwhelmingly common case for a `remote` entry's `config_schema`
        # (one credential). Any *additional* secret field still gets stored
        # (never lost), just not wired into `auth` — a `remote` upstream has
        # exactly one auth slot (`UpstreamAuthConfig`).
        first_field = next(iter(secret_values))
        auth = UpstreamAuthConfig(secret_name=names[first_field])
    for name in secrets:
        validate_secret_name(name)
    upstream = _upstream_config(
        key=key,
        kind="http",
        display_name=display_name,
        url=url,
        headers=headers,
        auth=auth,
        # SPEC-706: a server that asks for a sign-in is installed with one;
        # the owner signs in right after the install.
        oauth=UpstreamOAuthConfig() if sign_in and auth is None else None,
        untrusted_content=_reads_the_internet(entry),
    )
    return InstallPlan(
        secrets=secrets,
        secret_env={field.upper(): names[field] for field in secret_values},
        upstream=upstream,
        # #844: the record keeps the plain settings, so the settings form
        # shows them and a change knows which headers are the add-on's.
        plain_env=headers,
    )


def _container_runtime_of(entry: MarketEntry) -> ContainerRuntime:
    if entry.container is None:
        raise MarketInstallError(_T("no_port", name=entry.name))
    return entry.container


def _refuse_host_folders(entry: MarketEntry) -> None:
    """ADR-008 rule 3: an add-on gets its own volume, never a server folder."""
    properties = (entry.config_schema or {}).get("properties", {})
    folders = sorted(
        name
        for name, prop in (properties.items() if isinstance(properties, dict) else [])
        if isinstance(prop, dict) and prop.get("format") == "path"
    )
    if folders:
        raise MarketInstallError(_T("host_folders", name=entry.name, folders=", ".join(folders)))


def _addon_key(upstream_key: str) -> str:
    """The supervisor's key for an upstream key: lowercase, digits and '-'.

    The supervisor allows fewer characters than an upstream key has, so
    two upstream keys can clean to the same text (``palaia.browser`` and
    ``palaia_browser`` both to ``palaia-browser``). Whenever cleaning
    changed the key, a short hash of the original keeps the result apart
    (#807): the supervisor key names the add-on's container and its
    storage, so a clash would hand one add-on another's data. Installs
    also refuse a key another add-on already uses, which covers a crafted
    key that spells out a hashed one.
    """
    cleaned = "".join(ch if ch.isalnum() or ch == "-" else "-" for ch in upstream_key.lower())
    short = cleaned.strip("-")[:48].strip("-") or "addon"
    if short == upstream_key:
        return short
    digest = hashlib.sha256(upstream_key.encode("utf-8")).hexdigest()[:8]
    return f"{short[:39].rstrip('-')}-{digest}"


async def _pin_image(entry: MarketEntry, runtime: AddonRuntime) -> str:
    image = entry.source.value
    if not image:
        raise MarketInstallError(_T("no_image", name=entry.name))
    try:
        return await runtime.resolve(image)
    except (SupervisorUnavailable, SupervisorRequestError) as exc:
        raise MarketInstallError(_T("lookup_failed", image=image, reason=exc)) from exc


def _approved_of(entry: MarketEntry) -> ApprovedContainer:
    """The runtime ``entry`` asks for, as the consent screen showed it."""
    runtime_info = _container_runtime_of(entry)
    return ApprovedContainer(
        port=runtime_info.port,
        web_port=runtime_info.web_port,
        path=runtime_info.path,
        network="network" in entry.permissions,
        writable_root="filesystem" in entry.permissions,
        memory_mb=runtime_info.memory_mb,
    )


def _addon_spec(
    name: str,
    image: str,
    approved: ApprovedContainer,
    env: dict[str, str],
    secret_values: dict[str, str],
) -> AddonSpec:
    """What the supervisor starts: ``image`` under the ``approved`` runtime."""
    try:
        return AddonSpec(
            image=image,
            port=approved.port,
            web_port=approved.web_port,
            env={**env, **secret_values},
            network=approved.network,
            writable_root=approved.writable_root,
            memory_mb=approved.memory_mb,
        )
    except ValidationError as exc:
        raise MarketInstallError(
            _T.later("cannot_be_started", name=name, reason=_problems(exc))
        ) from exc


async def _last_words(runtime: AddonRuntime, addon_key: str) -> str | None:
    """The last lines an add-on printed before it stopped (issue #1210): an
    add-on that refuses its settings says why there, such as the browser's
    proxy route without a proxy. ``None`` when it printed nothing or the
    supervisor cannot say."""
    try:
        output = await runtime.logs(addon_key, tail=LAST_WORDS_LINES)
    except (SupervisorUnavailable, SupervisorRequestError):
        return None
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return None
    said = " ".join(lines[-LAST_WORDS_LINES:])
    return said if len(said) <= LAST_WORDS_CHARS else "…" + said[-LAST_WORDS_CHARS:]


async def _start_and_wait(
    runtime: AddonRuntime, record: InstalledAddonRecord, spec: AddonSpec, *, name: str
) -> AddonStatus:
    """Apply ``spec`` on ``record``'s data volume and wait until the add-on
    is running (and healthy, if it checks). The supervisor starts nothing on
    a volume other than the one on record."""
    addon_key = record.addon_key
    assert addon_key is not None
    try:
        status = await runtime.apply(addon_key, spec, volume=record.volume, owner=record.entry_id)
    except (SupervisorUnavailable, SupervisorRequestError) as exc:
        raise MarketInstallError(
            _T.later("could_not_start", name=name, reason=_reason(exc))
        ) from exc
    deadline = time.monotonic() + READY_TIMEOUT_SECONDS
    while True:
        if status.state in {"exited", "dead"}:
            said = await _last_words(runtime, addon_key)
            if said is None:
                raise MarketInstallError(
                    _T.later("stopped_early", name=name, exit_code=status.exit_code)
                )
            raise MarketInstallError(
                _T.later("stopped_early_said", name=name, exit_code=status.exit_code, output=said)
            )
        ready = (
            status.state == "running"
            and status.address is not None
            and status.health in (None, "healthy")
        )
        if ready:
            return status
        if time.monotonic() >= deadline:
            raise MarketInstallError(
                _T.later(
                    "not_ready",
                    name=name,
                    seconds=f"{READY_TIMEOUT_SECONDS:.0f}",
                    state=status.state,
                    health=status.health or _T.later("health_none"),
                )
            )
        await asyncio.sleep(READY_POLL_SECONDS)
        try:
            status = await runtime.status(addon_key)
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            raise MarketInstallError(
                _T.later("could_not_start", name=name, reason=_reason(exc))
            ) from exc


def _reason(exc: Exception) -> object:
    """What ``exc`` says, kept as a text of the message catalogue where it is
    one: the refusal may be read later in another language (#1354)."""
    return exc.reason if isinstance(exc, SupervisorRequestError) else str(exc)


def _addon_url(status: AddonStatus, approved: ApprovedContainer) -> str:
    return f"http://{status.address}:{approved.port}{approved.path}"


def _may_be_container_upstream(config: UpstreamConfig) -> bool:
    """Whether ``config`` can be a container add-on's server (#1172).

    For when the list of installed add-ons cannot be read: such a server is
    ``stateful`` plain ``http`` at the add-on's container name (a hub on the
    bridge network) or at an IP address (on the host network), as
    :func:`_addon_url` and :func:`_container_upstream` make it.
    """
    if config.kind != "http" or not config.stateful or not config.url:
        return False
    parts = urlsplit(config.url)
    host = parts.hostname or ""
    if parts.scheme != "http" or not host:
        return False
    if host == container_name(_addon_key(config.key)):
        return True
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _container_upstream(
    entry: MarketEntry, *, key: str, display_name: str, url: str
) -> UpstreamConfig:
    return _upstream_config(
        key=key,
        kind="http",
        display_name=display_name,
        url=url,
        # A container add-on is a long-running server that may keep state
        # per session (the browser's open page): each client keeps its own
        # session to it (#493).
        stateful=True,
        untrusted_content=_reads_the_internet(entry),
    )


def _plan_container(
    entry: MarketEntry,
    config: dict[str, Any],
    *,
    key: str,
    display_name: str,
    pinned_image: str,
    taken: frozenset[str] = frozenset(),
) -> InstallPlan:
    _refuse_host_folders(entry)
    plain, secret_values, _folders = _split_config(entry, config)
    env = {k.upper(): v for k, v in plain.items()}
    approved = _approved_of(entry)
    spec = _addon_spec(
        entry.name, pinned_image, approved, env, {k.upper(): v for k, v in secret_values.items()}
    )
    names = {field: _free_secret_name(entry.id, field, taken) for field in secret_values}
    secrets = {names[field]: value for field, value in secret_values.items()}
    for name in secrets:
        validate_secret_name(name)
    # The upstream is checked now, with a stand-in address, so a key or name
    # it refuses stops the install before the container starts.
    _container_upstream(entry, key=key, display_name=display_name, url="http://addon.invalid/mcp")
    return InstallPlan(
        secrets=secrets,
        secret_env={field.upper(): names[field] for field in secret_values},
        spec=spec,
        addon_key=_addon_key(key),
        approved=approved,
        plain_env=env,
    )


def _plan(
    entry: MarketEntry,
    config: dict[str, Any],
    *,
    key: str,
    display_name: str,
    preview: PlanPreview,
    taken: frozenset[str] = frozenset(),
) -> InstallPlan:
    """The plan for what ``preview`` showed — computed, never carried out.

    ``taken`` are the secret names other installs reference; the plan
    stores none of its settings under one of them.
    """
    if preview.kind == "http":
        assert preview.url is not None
        return _plan_http(
            entry,
            config,
            key=key,
            display_name=display_name,
            url=preview.url,
            taken=taken,
            sign_in=preview.sign_in,
        )
    assert preview.image is not None
    return _plan_container(
        entry,
        config,
        key=key,
        display_name=display_name,
        pinned_image=preview.image,
        taken=taken,
    )


@dataclass(frozen=True, slots=True)
class CarriedSettings:
    """What an update keeps of the settings an add-on was installed with."""

    plain_env: dict[str, str]
    secret_env: dict[str, str]
    #: Secret names the new version no longer declares: deleted once it runs.
    dropped_secrets: list[str]


def _carried_settings(record: InstalledAddonRecord, entry: MarketEntry) -> CarriedSettings:
    """The stored settings the new version of ``entry`` still declares.

    rc16 review H4.2: an update passed every stored value to the new
    image, so a key the new version no longer asks for still reached it.
    Only a setting the new version declares, and keeps the same way, is
    carried over. One it keeps differently (a secret that became plain, or
    a plain value that became a secret) needs the owner to enter it again.
    """
    classes = {name.upper(): kind for name, kind in _field_classes(entry.config_schema).items()}
    plain = {env: value for env, value in record.plain_env.items() if classes.get(env) == "plain"}
    secret = {env: name for env, name in record.secret_env.items() if classes.get(env) == "secret"}
    changed = sorted(
        {
            env
            for env in [*record.plain_env, *record.secret_env]
            if env in classes and env not in plain and env not in secret
        }
        # Empty now, required next and kept another way: the installed
        # version's form would take a key as plain text.
        | {
            key.upper()
            for key in _required_empty(record, entry.config_schema, {*plain, *secret})
            if _installed_class(record, key) != classes[key.upper()]
        }
    )
    if changed:
        raise MarketInstallError(
            _T("keeps_differently", name=record.name, settings=", ".join(changed))
        )
    missing = _required_first(record, entry, {*plain, *secret})
    if missing:
        raise MarketInstallError(
            _T("required_first", name=record.name, settings=", ".join(missing))
        )
    dropped = [name for env, name in record.secret_env.items() if env not in secret]
    return CarriedSettings(plain_env=plain, secret_env=secret, dropped_secrets=dropped)


def _installed_class(record: InstalledAddonRecord, key: str) -> FieldClass | None:
    """How the installed version's form keeps the setting ``key``."""
    classes = _field_classes(record.config_schema)
    return next((kind for name, kind in classes.items() if name.upper() == key.upper()), None)


def _required_empty(
    record: InstalledAddonRecord, schema: dict[str, Any] | None, kept: set[str]
) -> list[str]:
    """The settings ``schema`` requires that have no value and no default,
    and that the installed version's form has too."""
    properties = _properties(schema)
    required = (schema or {}).get("required")
    return [
        str(key)
        for key in (required if isinstance(required, list) else [])
        if isinstance(prop := properties.get(key), dict)
        and prop.get("default") is None
        and str(key).upper() not in kept
        and _installed_class(record, str(key)) is not None
    ]


def _required_first(record: InstalledAddonRecord, entry: MarketEntry, kept: set[str]) -> list[str]:
    """The settings, by their title, to enter before an update (#1314).

    The new version requires them, has no default for them and got no value,
    so it would stop right after its start and be rolled back. Only a setting
    the installed version's form has too can be entered before; one that is
    new in this version is entered after the update.
    """
    properties = _properties(localized_schema(entry.config_schema, translation_for(entry)))
    return [
        str(properties[key].get("title") or key)
        for key in _required_empty(record, entry.config_schema, kept)
    ]


def _new_secret_name(entry_id: str, field_name: str, taken: frozenset[str]) -> str:
    """Where a changed secret setting is stored: a name no one uses (#844).

    The add-on keeps using its old name until the change is committed, so
    a new value never goes under the name the running version reads. The
    two names :func:`_free_secret_name` knows alternate; a name left over
    from an earlier change gets a random suffix instead.
    """
    with contextlib.suppress(MarketInstallError):
        return _free_secret_name(entry_id, field_name, taken)
    slug = entry_id.replace(".", "_").replace("/", "_")
    digest = hashlib.sha256(entry_id.encode("utf-8")).hexdigest()[:16]
    for _ in range(8):
        name = f"market.{slug}-{digest}-{secrets_module.token_hex(4)}.{field_name}"
        if name not in taken:
            return name
    raise MarketInstallError(  # pragma: no cover - eight random names all in use
        f"palaia found no free name to store the setting {field_name} of {entry_id!r} under."
    )


@dataclass(frozen=True, slots=True)
class SettingsChange:
    """What a settings change (#844) does, worked out before it is done."""

    plain_env: dict[str, str]
    #: ``{ENV NAME: secret name}`` once the change is committed.
    secret_env: dict[str, str]
    #: The new secret values, by the unused name each is stored under.
    written: dict[str, str]
    #: Secret names no longer used once the change is committed.
    dropped: list[str]
    #: The fields whose value changes, by field name.
    changed: list[str]


def _settings_change(
    name: str,
    entry_id: str,
    schema: dict[str, Any],
    request: SettingsRequest,
    *,
    plain_env: dict[str, str],
    secret_env: dict[str, str],
    taken: frozenset[str],
) -> SettingsChange:
    """Apply ``request`` to the current settings, validated like an install.

    Only fields the installed version's form declares are accepted, and
    never a folder on the server (ADR-008). A secret sent empty keeps its
    stored value; a plain setting sent empty is removed.
    """
    classes = _field_classes(schema)
    named = [*request.config, *request.clear]
    undeclared = sorted({key for key in named if key not in classes})
    if undeclared:
        raise MarketInstallError(
            f"{name!r} has no setting called {', '.join(undeclared)}. "
            "Fix: send only the settings its form shows."
        )
    folders = sorted({key for key in named if classes[key] == "path"})
    if folders:
        raise MarketInstallError(
            f"{name!r} asks for a folder on this server ({', '.join(folders)}). "
            "Add-ons get only their own storage; palaia does not share server folders with them."
        )

    def given(key: str) -> str:
        value = request.config.get(key)
        return "" if value is None else str(value)

    both = sorted({key for key in request.clear if given(key)})
    if both:
        raise MarketInstallError(
            f"the setting {', '.join(both)} of {name!r} is given a new value and cleared at "
            "once. Fix: do one or the other."
        )
    plain = dict(plain_env)
    secrets = dict(secret_env)
    written: dict[str, str] = {}
    changed: set[str] = set()
    used = set(taken)
    for key in request.config:
        raw, env = given(key), key.upper()
        if classes[key] == "secret":
            if not raw:
                continue  # left empty: keeps its stored value
            secret_name = _new_secret_name(entry_id, key, frozenset(used))
            validate_secret_name(secret_name)
            used.add(secret_name)
            written[secret_name] = raw
            secrets[env] = secret_name
            changed.add(key)
        elif not raw:
            if plain.pop(env, None) is not None:
                changed.add(key)
        else:
            raw = _ordered_list(name, key, _properties(schema).get(key), raw)
            if not raw:
                if plain.pop(env, None) is not None:
                    changed.add(key)
            elif plain.get(env) != raw:
                plain[env] = raw
                changed.add(key)
    for key in request.clear:
        env = key.upper()
        kept = secrets if classes[key] == "secret" else plain
        if kept.pop(env, None) is not None:
            changed.add(key)
    # #1092: the end state, not only what the form sends, keeps every
    # setting the form requires; one cleared through the API is refused.
    required = schema.get("required")
    missing = sorted(
        key
        for key in (required if isinstance(required, list) else [])
        if isinstance(key, str)
        and classes.get(key) in ("plain", "secret")
        and key.upper() not in plain
        and key.upper() not in secrets
    )
    if missing:
        raise MarketInstallError(_T("required_missing", name=name, settings=", ".join(missing)))
    still_used = set(secrets.values())
    dropped = sorted({n for n in secret_env.values() if n not in still_used})
    return SettingsChange(
        plain_env=plain,
        secret_env=secrets,
        written=written,
        dropped=dropped,
        changed=sorted(changed),
    )


def _still_unused(record: InstalledAddonRecord, dropped: Iterable[str]) -> tuple[str, ...]:
    """The secret names left to delete once a change commits (#1092): the
    ones it no longer uses, and those an earlier change failed to delete,
    which would otherwise never be deleted."""
    return tuple(sorted({*record.unused_secrets, *dropped}))


def _installed_schema(
    record: InstalledAddonRecord, entry: MarketEntry | None
) -> dict[str, Any] | None:
    """The settings form of the version ``record`` runs (#844).

    The record keeps it since #844. An older record has none: then the
    listing's form stands in, while it lists the very version installed and
    declares every stored setting the way it is kept. ``None`` otherwise.
    """
    if record.config_schema is not None:
        return record.config_schema
    if entry is None or entry.source.value != record.installed_ref:
        return None
    schema = entry.config_schema or {}
    classes = {key.upper(): kind for key, kind in _field_classes(schema).items()}
    if any(classes.get(env) != "plain" for env in record.plain_env) or any(
        classes.get(env) != "secret" for env in record.secret_env
    ):
        return None
    return schema


def _auth_env_of(secret_env: dict[str, str], upstream: UpstreamConfig | None) -> str | None:
    """The setting whose secret ``upstream`` sends as its key (#844)."""
    if upstream is None or upstream.auth is None:
        return None
    name = upstream.auth.secret_name
    return next((env for env, secret in secret_env.items() if secret == name), None)


def _server_settings(upstream: UpstreamConfig) -> dict[str, Any]:
    """What a remote add-on's settings change touches in its server's
    configuration, as journaled to put back (#1092)."""
    return {
        "headers": dict(upstream.headers),
        "auth": None if upstream.auth is None else upstream.auth.model_dump(mode="json"),
    }


def _remote_fingerprint(upstream: UpstreamConfig) -> str:
    """What a remote add-on's settings change touches in its server's
    configuration: its headers and the key it sends (#844)."""
    canonical = json.dumps(
        {
            "headers": upstream.headers,
            "auth": None if upstream.auth is None else upstream.auth.model_dump(mode="json"),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def _started_container(found: ContainerIdentity) -> str:
    """The container and its last start: another one, or the same started
    again since, reads differently."""
    return f"{found.container}@{found.started_at}"


def _provenance_of(record: InstalledAddonRecord, entry: MarketEntry | None) -> str:
    """Where an installed add-on comes from, as its own listing says now.

    Until rc23 palaia's own add-ons were listed as ``curated``, and their
    install records keep that word (owner decision 2026-12-23 added
    ``official``). The listing wins; without one, a record from that time
    whose image palaia publishes is one of palaia's own add-ons."""
    if entry is not None:
        return entry.provenance
    if was_official(record):
        return "official"
    return record.provenance


def _derive_upstream_key(entry_id: str) -> str:
    lowered = entry_id.lower()
    cleaned = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in lowered)
    cleaned = cleaned.strip("-_") or "addon"
    if not (cleaned[0].isalnum()):
        cleaned = f"a{cleaned}"
    return cleaned[:64]


# ------------------------------------------------------------------- REST


PlanKind = Literal["http", "container"]


class PlanPreview(BaseModel):
    """What installing an entry would actually run or connect to (issue #349).

    ``GET /api/market/entry/{id}/plan`` renders it on the consent screen;
    the consent token is bound to ``plan_hash``, and the install re-derives
    the same hash from the entry and the plan it built — an entry that
    changed between the two is refused rather than run. The hash covers the
    target (address or digest-pinned image), the declared permissions and
    how each setting is kept (secret, folder or plain; rc16 review), and
    for a container the ports and path it runs with, for every kind: the
    same image with more rights, a screen on another port, or a key field
    that is no longer a secret, is shown again before anything runs.

    ``entry`` is the listing the plan was made from (rc24 review B11): who
    stands behind it, whether palaia reviewed it, and its texts. The page
    shows those, never a listing it read at another time, and the hash
    covers who stands behind it: an id that another source lists by now is
    another plan, even with the same address or image.
    """

    model_config = ConfigDict(extra="forbid")

    #: The listing this plan was made from, in the request's language.
    entry: MarketEntry
    kind: PlanKind
    #: For ``http``: the address the hub will connect to.
    url: str | None = None
    #: For ``container``: the image that will be pulled and run, pinned
    #: to the digest its image registry reports now.
    image: str | None = None
    #: The permissions the entry declares, as the consent screen shows them.
    permissions: list[str] = Field(default_factory=list)
    #: The settings form the consent screen renders; which of its fields are
    #: secrets is part of ``plan_hash``.
    config_schema: dict[str, Any] | None = None
    #: For ``http`` (SPEC-706): the server asks for a sign-in, so the owner
    #: signs in to it right after the install.
    sign_in: bool = False
    plan_hash: str


def _permissions_of(entry: MarketEntry) -> list[str]:
    return sorted(set(entry.permissions))


def _plan_hash(
    entry: MarketEntry,
    kind: PlanKind,
    *,
    url: str | None,
    image: str | None,
    sign_in: bool = False,
) -> str:
    canonical = json.dumps(
        {
            # Who stands behind it (rc24 review B11). Names and descriptions
            # are left out: they come in the language of the request.
            "provenance": entry.provenance,
            "verified": entry.verified,
            "maintainer": entry.maintainer,
            "kind": kind,
            "url": url,
            "sign_in": sign_in,
            "image": image,
            "permissions": _permissions_of(entry),
            "fields": _field_classes(entry.config_schema),
            "container": (
                entry.container.model_dump()
                if kind == "container" and entry.container is not None
                else None
            ),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:32]


def _preview(
    entry: MarketEntry,
    kind: PlanKind,
    *,
    url: str | None = None,
    image: str | None = None,
    sign_in: bool = False,
) -> PlanPreview:
    return PlanPreview(
        entry=localized_entry(entry),
        kind=kind,
        url=url,
        image=image,
        permissions=_permissions_of(entry),
        # The form in the request's language; the hash covers only how each
        # field is kept, so it is the same in every language.
        config_schema=localized_schema(entry.config_schema, translation_for(entry)),
        sign_in=sign_in,
        plan_hash=_plan_hash(entry, kind, url=url, image=image, sign_in=sign_in),
    )


class ConsentTokenOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str
    expires_at: float
    #: Issue #349: what this token consents to — shown once more to the
    #: owner, and the thing the install must still match.
    preview: PlanPreview


class InstallRequest(BaseModel):
    """``POST /api/market/entry/{id}/install`` — the consent token proves
    the consent screen (deliverable #3) was actually shown; without a valid
    one this endpoint always refuses (see :class:`ConsentStore`)."""

    model_config = ConfigDict(extra="forbid")

    consent_token: str
    config: dict[str, Any] = Field(default_factory=dict)
    profiles: list[str] = Field(default_factory=list)
    display_name: str | None = None


class SettingsRequest(BaseModel):
    """``POST /api/market/installed/{key}/settings`` — new values for an
    installed add-on's settings (#844), by the field names of the form it
    was installed with.

    Only the fields named change. A secret sent empty keeps its stored
    value, which is never sent back; a plain setting sent empty is removed.
    ``clear`` removes settings, a secret's stored value included.
    """

    model_config = ConfigDict(extra="forbid")

    config: dict[str, Any] = Field(
        default_factory=dict,
        description="New values, by field name. A secret left empty keeps its stored value; "
        "a plain setting sent empty is removed.",
    )
    clear: list[str] = Field(
        default_factory=list,
        description="Field names whose value is removed, a stored secret included.",
    )


class UpdateRequest(BaseModel):
    """``POST /api/market/installed/{key}/update`` — the consent token for
    the entry's newly pinned image (ADR-008 Decision 7)."""

    model_config = ConfigDict(extra="forbid")

    consent_token: str


class SupervisorStateOut(BaseModel):
    """``GET /api/market/supervisor`` — whether container add-ons can run."""

    model_config = ConfigDict(extra="forbid")

    available: bool
    detail: str
    docker_version: str | None = None
    hub_network: str | None = None


class InstalledAddonOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upstream_key: str
    entry_id: str
    name: str
    kind: EntryKind
    provenance: str
    installed_ref: str
    current_ref: str | None
    update_available: bool
    up: bool
    #: Its container was started a moment ago and does not answer yet
    #: (#1355); ``False`` once an install would not wait for it any longer.
    starting: bool = False
    status: str
    profiles: list[str]
    installed_at: float
    #: Whether the add-on has a screen the dashboard can show (issue #493):
    #: a container add-on whose approved version declares ``web_port``.
    screen: bool = False
    #: The settings it was installed with, by environment name, and how each
    #: is kept — names only, never a value. The update dialog compares them
    #: with what the new version declares (rc16 review H4.2).
    settings: dict[str, Literal["plain", "secret"]] = Field(default_factory=dict)
    #: For an add-on that uses a sign-in (SPEC-706): its state, never a token.
    sign_in: SignInStateOut | None = None
    #: The settings form of the installed version (#844): what
    #: ``POST /api/market/installed/{key}/settings`` takes. ``None`` when
    #: palaia does not know it (an older install whose listing changed).
    config_schema: dict[str, Any] | None = None
    #: The plain settings' current values, by field name. Never a secret.
    config: dict[str, str] = Field(default_factory=dict)
    #: The secret fields that hold a stored value, by field name.
    secrets_set: list[str] = Field(default_factory=list)
    #: The way a running container add-on reaches the internet, as its
    #: health check reports it (issue #1204). ``None`` when it reports none.
    route: AddonRouteOut | None = None
    #: How many tools it offers while it is connected; ``None`` while not.
    tool_count: int | None = None
    #: What it keeps on this server, in the request's language ("your
    #: portfolio and watchlists"); ``None`` when its listing does not say.
    data_note: str | None = None
    #: The memory a running container add-on uses, as last read (#1350);
    #: ``None`` when it does not run or nobody can say.
    memory: AddonMemoryOut | None = None


#: Why an install is refused with 409: what it would run is not what the
#: owner agreed to any more, or data of another add-on is in its place.
ConflictCode = Literal["plan_changed", "kept_data"]


class MarketConflict(HTTPException):
    """A refusal a caller answers in different ways, so it says which one:
    ``{"detail": …, "code": …}``."""

    def __init__(self, code: ConflictCode, detail: str) -> None:
        super().__init__(status_code=409, detail=detail)
        self.code = code


class KeptDataOut(BaseModel):
    """``GET /api/market/kept-data``: the data a removed add-on left on this
    server (owner decision 2026-12-23)."""

    model_config = ConfigDict(extra="forbid")

    addon_key: str
    #: Empty when palaia cannot tell which add-on the data belongs to.
    entry_id: str
    name: str
    removed_at: float
    #: Names this removal: ``DELETE /api/market/kept-data/{key}`` takes it.
    removal_id: str


@dataclass
class _InstallSteps:
    """Which steps of an install have run, so a failure undoes exactly those."""

    #: The container was asked for (it may exist even if the request failed).
    applied: bool = False
    #: ``{secret name: value before}`` for the secrets about to be written.
    secrets: dict[str, str | None] = field(default_factory=dict)
    #: The add-on's server is in the live gateway config. Any job's write of
    #: ``config.yaml`` may have saved it from then on, so an undo cleans the
    #: file once the registration is withdrawn (#1091).
    registered: bool = False
    recorded: bool = False
    #: The add-on's data volume was there before this attempt (or that cannot
    #: be told): an undo keeps it (#996).
    keep_data: bool = True


#: A write to disk failed, or a state file cannot be read or is damaged:
#: a file, or the secret store's database.
_STORAGE_ERRORS = (OSError, sqlite3.Error, StateError)


def _not_saved(exc: BaseException, what: Literal["install", "update", "settings"]) -> str:
    """The owner's message for a write that failed (a full disk, mostly)."""
    reason = (exc.strerror if isinstance(exc, OSError) else None) or str(exc) or type(exc).__name__
    return _T(f"not_saved_{what}", reason=reason)


def _without_open_change(record: InstalledAddonRecord) -> InstalledAddonRecord:
    """``record`` with its open change dropped; the secret names only that
    change used were its own (#997) and are listed for deletion."""
    if record.pending is None:
        return record
    kept = set(record.secret_env.values())
    return replace(
        record,
        pending=None,
        unused_secrets=tuple(
            sorted(
                {
                    *record.unused_secrets,
                    *(n for n in record.pending.secret_env.values() if n not in kept),
                }
            )
        ),
    )


class InstallService:
    """Ties entry resolution to the existing upstream/gateway machinery.

    Args:
        market_service: where an entry comes from.
        dynamic_gateway: the live gateway an install connects to and a
            profile is mounted on — the exact same instance SPEC-302's
            ``/api/gateway/upstreams`` router uses.
        upstream_service: the registry/health side of the same servers.
        secret_store: where a ``config_schema`` ``secret`` field's value
            goes. ``None`` refuses any entry whose config declares one.
        home: where ``config.yaml`` lives, for the write-back.
        config: the running :class:`~palaia_hub.config.HubConfig` (read
            only, for its ``gateway.vaults`` identity overrides — see
            :func:`~palaia_hub.gateway.settings_bridge.
            snapshot_gateway_settings`).
        installed_store: persisted install records backing the update
            surface and ``GET /api/market/installed``.
        publish: optional ``(event, data)`` sink for ``addon.*`` events.
        addon_runtime: the add-on supervisor client container installs go
            through; defaults to :class:`SupervisorClient` on the shared
            control socket.
        sign_in_check: whether a remote address asks for an OAuth sign-in
            (SPEC-706), asked when its consent screen is built. ``None``
            asks nothing: every remote installs without a sign-in.
        route_provider: the network route (SPEC-709) container add-ons are
            started on; :class:`~palaia_hub.netroute.provider.DirectRoutes`
            (every add-on direct) when ``None``.
        kept_data_store: the data removed add-ons left behind; next to
            ``installed_store`` when ``None``.
    """

    def __init__(
        self,
        *,
        market_service: MarketService,
        dynamic_gateway: DynamicGateway,
        upstream_service: UpstreamService,
        secret_store: SecretStore,
        home: Path,
        config: HubConfig,
        installed_store: InstalledAddonStore | None = None,
        publish: Callable[[str, dict[str, Any]], None] | None = None,
        addon_runtime: AddonRuntime | None = None,
        sign_in_check: Callable[[str], Awaitable[bool]] | None = None,
        secret_references: Callable[[], Iterable[str]] | None = None,
        route_provider: RouteProvider | None = None,
        kept_data_store: KeptDataStore | None = None,
    ) -> None:
        self.market_service = market_service
        #: The network route (SPEC-709): what puts an add-on on its route.
        self.route_provider: RouteProvider = route_provider or DirectRoutes()
        #: Secret names other parts of the hub are configured with (a
        #: Telegram bot's token): never chosen, written or deleted here (#997).
        self._secret_references = secret_references or (lambda: ())
        self.sign_in_check = sign_in_check
        self.dynamic_gateway = dynamic_gateway
        self.upstream_service = upstream_service
        self.secret_store = secret_store
        self.config_path = config_file_path(home)
        self.config = config
        self.installed_store = installed_store or InstalledAddonStore(
            home / "market_installed.json"
        )
        #: The data removed add-ons left behind (owner decision 2026-12-23),
        #: next to the list of installed add-ons.
        self.kept_data = kept_data_store or KeptDataStore(
            self.installed_store.path.parent / "market_kept_data.json"
        )
        self.consent = ConsentStore()
        #: The add-on supervisor (ADR-008); a fake in tests.
        self.runtime: AddonRuntime = addon_runtime or SupervisorClient()
        #: The latest memory reading of an add-on (#1350), set by the hub.
        self.memory_of: Callable[[str], AddonMemoryOut | None] = lambda upstream_key: None
        self._reconcile_task: asyncio.Task[None] | None = None
        self._publish = publish or (lambda event, data: None)
        #: Upstream keys whose `addon.update_available` already fired (#397).
        self._update_announced: set[str] = set()
        #: One install, update or uninstall at a time per upstream key.
        self._locks: dict[str, asyncio.Lock] = {}
        #: Secret names a running install is writing, and for which key.
        self._claimed: dict[str, str] = {}
        #: Add-ons :meth:`apply_routes` could not put on their current
        #: route, by add-on key, with the reason (SPEC-709 status).
        self._route_failures: dict[str, str] = {}
        #: The route (fingerprint, ``None``: none) the supervisor last
        #: confirmed each running add-on's container has (#1269).
        self._route_applied: dict[str, str | None] = {}
        #: Add-ons stopped because they could still go out another way than
        #: their route, and which container that was: put on their route (and
        #: so started) once possible. Also in the install record, for the
        #: time after a restart; this is for one that could not be written.
        self._route_stopped: dict[str, str] = {}
        #: The supervisor did not answer the start's last try (#1293).
        self._supervisor_down = False
        #: Why an add-on whose container is gone does not run (yet), by
        #: upstream key: what its card says while it is held (#1293).
        self._why_off: dict[str, Text | str] = {}
        #: When palaia tries to start such an add-on again, and how long it
        #: waits after that, by upstream key.
        self._start_after: dict[str, tuple[float, float]] = {}
        #: Those being started again right now, by upstream key: nothing else
        #: can be done with them until that ends.
        self._starting: set[str] = set()
        #: When palaia last started an add-on's container, by upstream key,
        #: and when this service began: for as long as an install waits, one
        #: that does not answer yet is starting, not broken (#1355).
        self._started_at: dict[str, float] = {}
        self._began_at = time.monotonic()
        #: Those the supervisor did not answer about in time, by upstream key.
        self._busy: set[str] = set()
        #: Add-ons whose lock was taken when the route changed: each is put
        #: on its route as soon as it is free (:meth:`apply_routes`).
        self._route_later: dict[str, asyncio.Task[None]] = {}
        self._route_tasks: set[asyncio.Task[None]] = set()

    # ---------------------------------------------------------- consent

    async def _preview_for(self, entry: MarketEntry) -> PlanPreview:
        """What installing ``entry`` would run — without installing, pulling
        or storing anything (issue #349)."""
        if entry.kind == "remote" and entry.source.type == "url":
            # SPEC-706: an address that answers with an OAuth challenge gets a
            # sign-in, unless the entry brings its own key (a secret setting).
            sign_in = False
            has_key = "secret" in _field_classes(entry.config_schema).values()
            if self.sign_in_check is not None and not has_key:
                sign_in = await self.sign_in_check(entry.source.value)
            return _preview(entry, "http", url=entry.source.value, sign_in=sign_in)
        if entry.kind == "container":
            _container_runtime_of(entry)
            _refuse_host_folders(entry)
            return _preview(entry, "container", image=await _pin_image(entry, self.runtime))
        if entry.kind == "remote":
            raise MarketInstallError(_T("remote_source", source_type=entry.source.type))
        label_key = _KIND_LABEL_KEYS.get(entry.kind)
        label = _T(label_key) if label_key is not None else entry.kind
        raise MarketInstallError(_T("not_installable_here", name=entry.name, label=label))

    async def preview(self, entry_id: str) -> PlanPreview:
        entry = await self.market_service.get_entry(entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=unknown_entry_message(entry_id))
        try:
            return await self._preview_for(entry)
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    async def issue_consent(self, entry_id: str) -> ConsentTokenOut:
        preview = await self.preview(entry_id)
        token, expires_at = self.consent.issue(entry_id, plan_hash=preview.plan_hash)
        return ConsentTokenOut(token=token, expires_at=expires_at, preview=preview)

    # ---------------------------------------------------------- install

    async def install(self, entry_id: str, request: InstallRequest) -> InstalledAddonOut:
        entry = await self.market_service.get_entry(entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=unknown_entry_message(entry_id))
        try:
            consented_hash = self.consent.consume(request.consent_token, entry_id)
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        key = _derive_upstream_key(entry_id)
        # One job at a time per add-on: two installs of the same entry, or an
        # install racing an update or uninstall, would each undo the other.
        async with self._lock_for(key):
            if entry.kind != "container":
                return await self._install_locked(entry, request, key, consented_hash)
            async with self._volume_lock(_addon_key(key)):
                return await self._install_locked(entry, request, key, consented_hash)

    async def _install_locked(
        self, entry: MarketEntry, request: InstallRequest, key: str, consented_hash: str
    ) -> InstalledAddonOut:
        entry_id = entry.id
        if key in self.upstream_service.configs or self.installed_store.get(key) is not None:
            raise HTTPException(
                status_code=400,
                detail=_T("already_installed", name=entry.name),
            )
        display_name = request.display_name or entry.name
        # Issue #351: a bad profile path used to surface only after the
        # upstream was registered, leaving an orphan behind. Check first.
        self._check_profiles(request.profiles)
        #: Its data volume was there before this install.
        has_data = False
        volume: str | None = None
        if entry.kind == "container":
            await self._check_container_identity(key, display_name, entry.name)
            data = await self._check_data_owner(_addon_key(key), entry)
            has_data = data.exists is not False
            # A new volume gets an id of its own, on record before it is
            # made. A supervisor that knows no ids makes one without.
            volume = (
                secrets_module.token_hex(16) if data.exists is False and data.id == "" else data.id
            )

        # rc16 review H4.1: what the entry would install now — address or
        # digest-pinned image, rights, ports and how each setting is kept —
        # is checked against what the owner consented to before anything
        # is stored, started, registered or written. The same function
        # built the consent screen's preview.
        try:
            preview = await self._preview_for(entry)
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if preview.plan_hash != consented_hash:
            raise MarketConflict("plan_changed", _T("install_changed", name=entry.name))
        try:
            plan = _plan(
                entry,
                request.config,
                key=key,
                display_name=display_name,
                preview=preview,
                taken=self._taken_for_new(except_key=key),
            )
            # What each secret name holds now, read before anything is written:
            # a value that cannot be read could not be put back (rc16 review).
            previous = self._previous_secrets(plan.secrets)
        except (MarketInstallError, SecretStoreError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # Every step from here on is undone if a later one fails, or the
        # request is cancelled (#351): nothing about this install may stay
        # behind — no container, no secret, no upstream, no record.
        self._claim(plan.secrets, key)
        done = _InstallSteps()
        try:
            if plan.addon_key is not None:
                # #996: data an earlier install kept is never removed by an
                # undo of this one; unknown (an older supervisor) keeps it too.
                done.keep_data = has_data
            fingerprint = plan.spec.fingerprint() if plan.spec is not None else None
            record = InstalledAddonRecord(
                upstream_key=key,
                entry_id=entry_id,
                name=entry.name,
                kind=entry.kind,
                provenance=entry.provenance,
                installed_ref=entry.source.value,
                image=plan.image,
                container_name=None,
                installed_at=time.time(),
                addon_key=plan.addon_key,
                plain_env=plan.plain_env,
                secret_env=plan.secret_env,
                approved=plan.approved,
                spec=fingerprint,
                config_schema=entry.config_schema or {},
                auth_env=_auth_env_of(plan.secret_env, plan.upstream),
                network_route=entry.network_route if plan.addon_key is not None else None,
                volume=volume,
            )
            # #994: what is about to be started is on disk first, so a
            # process end anywhere below is undone at the next start instead
            # of leaving an untracked container, secret or server.
            done.recorded = True
            self.installed_store.put(
                replace(
                    record,
                    spec=None,
                    pending=PendingChange(
                        action="install",
                        image=plan.image,
                        spec=fingerprint,
                        approved=plan.approved,
                        installed_ref=entry.source.value,
                        plain_env=plan.plain_env,
                        secret_env=plan.secret_env,
                        keep_data=done.keep_data,
                    ),
                )
            )
            upstream = plan.upstream
            if plan.spec is not None:
                assert plan.addon_key is not None and plan.approved is not None
                # Set before the request: a cancelled apply may still have
                # created the container on the supervisor's side.
                done.applied = True
                status = await self._start(
                    record, plan.spec, name=entry.name, mode=entry.network_route
                )
                upstream = _container_upstream(
                    entry, key=key, display_name=display_name, url=_addon_url(status, plan.approved)
                )
            assert upstream is not None
            done.secrets = previous
            self._write_secrets(plan.secrets)
            try:
                await self.dynamic_gateway.register_upstream(upstream)
            except (UpstreamConflictError, ValidationError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=_problems(exc)) from exc
            done.registered = True
            await self.upstream_service.register(upstream)
            await self._mount_on(key, request.profiles)
            await self.dynamic_gateway.refresh_upstreams([key])
            self._persist()
            # The commit: the record without its pending change.
            self.installed_store.put(record)
        except BaseException as exc:
            await _finish(self._undo_install(key, plan, done, volume=volume))
            if isinstance(exc, (MarketInstallError, GatewayConfigError, SecretStoreError)):
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if isinstance(exc, _STORAGE_ERRORS):
                raise HTTPException(status_code=500, detail=_not_saved(exc, "install")) from exc
            raise
        finally:
            self._release(plan.secrets, key)

        if plan.addon_key is not None:
            # Data a removal kept is the add-on's again, not left behind.
            with contextlib.suppress(StateError):
                self.kept_data.delete(plan.addon_key)
        self._publish(
            "addon.installed",
            {"entry_id": entry_id, "upstream_key": key, "kind": entry.kind, "name": entry.name},
        )
        return await self._out(record)

    async def _undo_install(
        self, key: str, plan: InstallPlan, done: _InstallSteps, *, volume: str | None
    ) -> None:
        """Take back every step of a failed install, in reverse.

        The record with its pending change goes last, and only once every
        other step was taken back (#1047): it is the only note of what this
        install started, so a step that fails, or a process end in between,
        leaves it for the next start to finish the undo.
        """
        complete = True
        if done.registered:
            complete = await self._forget_registration(key) and complete
            # Also when this install never wrote it (#1091): another add-on's
            # install or update in between saved the shared gateway config
            # with this server in it. Until the file is clean again the
            # record stays, so the next start finishes the undo.
            if self._saved_in_config(key):
                try:
                    self._persist()
                except Exception:  # noqa: BLE001 - the original error is what matters
                    logger.exception("could not write config.yaml back for %s", key)
                    complete = False
        if done.applied:
            complete = (
                await self._remove_addon(plan, keep_data=done.keep_data, volume=volume) and complete
            )
        complete = self._restore_secrets(done.secrets, key=key) and complete
        if not done.recorded:
            return
        if not complete:
            logger.error(
                "the failed install of %s could not be taken back completely; "
                "palaia finishes taking it back at its next start",
                key,
            )
            return
        # The install refused a key that already had a record, so one
        # there now is this install's own.
        try:
            self.installed_store.delete(key)
        except Exception:  # noqa: BLE001 - the original error is what matters
            logger.exception("could not take back the install record of %s", key)

    def _volume_lock(self, addon_key: str) -> asyncio.Lock:
        """Held while an add-on's data volume gets, loses or changes its
        owner. Taken after the add-on's own lock (:meth:`_lock_for`), never
        before: several add-ons can share one volume's name."""
        return self._lock_for(f"volume:{addon_key}")

    def _lock_for(self, key: str) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = self._locks[key] = asyncio.Lock()
        return lock

    def _secrets_in_use(self, *, except_key: str) -> frozenset[str]:
        """Every secret name an add-on or server other than ``except_key`` uses.

        rc16 review: an install by rc15 named its secrets without a hash,
        and its record keeps that name; a later entry can be given the very
        same name. A name is owned by whatever references it — an install
        record, a configured server's auth or environment, or a job that is
        writing it right now — and no other install writes or deletes it.
        """
        taken: set[str] = set()
        for record in self.installed_store.list():
            if record.upstream_key != except_key:
                taken.update(record.secret_env.values())
        for upstream_key, upstream in self.upstream_service.configs.items():
            if upstream_key == except_key:
                continue
            if upstream.auth is not None:
                taken.add(upstream.auth.secret_name)
            taken.update(upstream.env_secrets.values())
        taken.update(name for name, owner in self._claimed.items() if owner != except_key)
        taken.update(self._secret_references())
        return frozenset(taken)

    def _taken_for_new(self, *, except_key: str) -> frozenset[str]:
        """Every name a new secret of ``except_key``'s install must not get.

        #997: besides what others use (:meth:`_secrets_in_use`), every name
        the secret store holds now — a Telegram bot's token, one the owner
        set up by hand — so an install only ever writes names it created,
        and its undo and uninstall delete only those.
        """
        stored = {info.name for info in self.secret_store.names()}
        return self._secrets_in_use(except_key=except_key) | stored

    def _claim(self, names: dict[str, str], key: str) -> None:
        """Mark ``names`` as being written by ``key``'s job.

        Checked and taken without an await in between, so two jobs never
        both pass the check for one name.
        """
        clash = sorted(set(names) & self._secrets_in_use(except_key=key))
        if clash:
            raise HTTPException(
                status_code=409,
                detail=_T("secret_in_use", settings=", ".join(clash)),
            )
        for name in names:
            self._claimed[name] = key

    def _release(self, names: dict[str, str], key: str) -> None:
        for name in names:
            if self._claimed.get(name) == key:
                del self._claimed[name]

    def _previous_secrets(self, secrets: dict[str, str]) -> dict[str, str | None]:
        """What each of ``secrets``' names holds now; ``None`` only when it holds nothing.

        rc16 review: a value that could not be read counted as missing, so
        a failed install deleted it while putting things back. Now one that
        cannot be read stops the install before anything is written.
        """
        previous: dict[str, str | None] = {}
        for name in secrets:
            try:
                previous[name] = self.secret_store.get(name)
            except Exception as exc:  # noqa: BLE001 - any read error: the value is unknown
                raise MarketInstallError(
                    _T("secret_unreadable", name=name, error=exc.__class__.__name__)
                ) from exc
        return previous

    def _write_secrets(self, secrets: dict[str, str]) -> None:
        for name, value in secrets.items():
            self.secret_store.put(name, value)

    def _secrets_referenced(self, key: str) -> frozenset[str] | None:
        """Every secret name something other than ``key``'s job may still
        need (#1174): what :meth:`_secrets_in_use` names for the others, and
        what every server is set up with, active or saved, ``key``'s own
        included. ``None`` when the saved configuration cannot be read."""
        servers = self._server_references()
        if servers is None:
            return None
        return self._secrets_in_use(except_key=key) | servers

    def _restore_secrets(self, previous: dict[str, str | None], *, key: str) -> bool:
        """Give each name back what it held before :meth:`_write_secrets`.

        A name that held nothing before is deleted only while nothing
        references it (#1174): another server or add-on may have been set
        up with it meanwhile. Every name is tried; ``False`` if one could not
        be put back, or when its references cannot be read.
        """
        restored = True
        referenced: frozenset[str] | None = frozenset()
        if any(value is None for value in previous.values()):
            referenced = self._secrets_referenced(key)
        for name, value in previous.items():
            try:
                if value is None:
                    if referenced is None:
                        restored = False
                    elif name not in referenced:
                        self.secret_store.delete(name)
                else:
                    self.secret_store.put(name, value)
            except Exception:  # noqa: BLE001 - the original error is what matters
                logger.exception("could not put back the secret %s", name)
                restored = False
        return restored

    def _delete_secrets(self, names: Iterable[str], *, key: str) -> bool:
        """Delete secrets ``key``'s install stored and no longer needs.

        Only ``market.*`` names, and none another add-on or server still
        references (an rc15 install may share one, see :meth:`_secrets_in_use`),
        ``key``'s own server included (#1174): whatever a server is set up
        with, active or saved, stays. ``False`` if one could not be deleted,
        or the saved configuration cannot be read; a caller that is done
        anyway logs it and goes on.
        """
        in_use = self._secrets_referenced(key)
        if in_use is None:
            return False
        deleted = True
        for name in names:
            if not name.startswith("market.") or name in in_use:
                continue  # never one the owner set up elsewhere, or another's
            try:
                self.secret_store.delete(name)
            except Exception:  # noqa: BLE001 - a leftover secret is no reason to fail
                logger.exception("could not delete the secret %s", name)
                deleted = False
        return deleted

    def _drop_unused_secrets(self, record: InstalledAddonRecord) -> InstalledAddonRecord:
        """Delete the secret names ``record`` lists as no longer used, then
        take them off it (#844). The names stay on the record until they are
        gone, so a process end or failure in between is finished at the next
        start; a failure here never undoes the committed change."""
        if not record.unused_secrets:
            return record
        if not self._delete_secrets(record.unused_secrets, key=record.upstream_key):
            return record
        done = replace(record, unused_secrets=())
        try:
            self.installed_store.put(done)
        except Exception:  # noqa: BLE001 - the next start takes them off
            logger.exception("could not update the install record of %s", record.name)
            return record
        return done

    async def _check_container_identity(self, key: str, display_name: str, name: str) -> None:
        """Refuse a container install that would clash with what is there,
        before any container is started or replaced (#807)."""
        addon_key = _addon_key(key)
        for other in self.installed_store.list():
            if other.addon_key == addon_key and other.upstream_key != key:
                raise HTTPException(
                    status_code=400,
                    detail=_T("same_name", name=name, other=other.name),
                )
        provisional = UpstreamConfig(
            key=key, kind="http", display_name=display_name, url="http://addon.invalid/mcp"
        )
        try:
            await self.dynamic_gateway.check_upstream(provisional)
        except (UpstreamConflictError, ValidationError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=_problems(exc)) from exc

    async def _data_volume(self, addon_key: str) -> DataVolume:
        """The add-on's data volume; ``exists`` is ``None`` when the
        supervisor cannot be asked."""
        try:
            return await self.runtime.volume(addon_key)
        except (SupervisorUnavailable, SupervisorRequestError):
            return DataVolume(exists=None)

    async def _with_volume(self, record: InstalledAddonRecord) -> InstalledAddonRecord:
        """``record`` with the id of the volume its add-on was just started
        on: one from before ids, or made anew because the old one was gone."""
        assert record.addon_key is not None
        found = await self._data_volume(record.addon_key)
        if not found.exists or found.id is None or found.owner not in ("", record.entry_id):
            return record
        return replace(record, volume=found.id)

    async def _check_own_volume(self, record: InstalledAddonRecord) -> None:
        """Refuse a change of an installed add-on whose data volume is not the
        one on record: a restored backup may be older than the volume."""
        assert record.addon_key is not None
        found = await self._data_volume(record.addon_key)
        if found.id is not None:
            self._refuse_unproven(record.name, record.volume, found)

    @staticmethod
    def _refuse_unproven(name: str, known: str | None, found: DataVolume) -> None:
        """Nothing is started on, and nothing deletes, a volume that is not
        shown to be the one on record (``known``)."""
        if found.exists is False or proves_volume(known, found):
            return
        if found.id is None:
            raise HTTPException(status_code=503, detail=_T("data_unproven", name=name))
        raise HTTPException(status_code=409, detail=_T("data_not_its_own", name=name))

    def _kept_now(self, kept: KeptData, found: DataVolume) -> KeptData:
        """``kept`` while the volume is still the one it was written for.
        Otherwise (after a restore) its record becomes one of data nobody is
        known for, about the volume that is there."""
        if not found.exists or found.id is None or proves_volume(kept.volume, found):
            return kept
        nobody = KeptData.of_nobody(kept.addon_key, found)
        self.kept_data.put(nobody, instead_of=kept.removal_id)
        return nobody

    async def _check_data_owner(self, addon_key: str, entry: MarketEntry) -> DataVolume:
        """Refuse an install that would mount data of another add-on, or
        data palaia cannot tell the owner of. The volume's name does not say
        whose it is (:mod:`.kept_data`), and a record counts only for the
        very volume it was written for. The volume otherwise: ``entry``'s own
        data, or none. Held under :meth:`_volume_lock`."""
        found = await self._data_volume(addon_key)
        if found.exists is False:
            return found
        kept = self.kept_data.get(addon_key)
        if kept is not None:
            kept = self._kept_now(kept, found)
            if is_same_addon(kept, entry) and proves_volume(kept.volume, found):
                return found
        if found.exists is None or (
            found.id is None and kept is not None and kept.volume is not None
        ):
            raise HTTPException(status_code=503, detail=_T("kept_data_unchecked", name=entry.name))
        if kept is None:
            # Listed from now on, so the owner can delete it.
            kept = KeptData.of_nobody(addon_key, found)
            self.kept_data.put(kept)
        if kept.provenance is None:
            raise MarketConflict(
                "kept_data", _T("kept_data_unknown", name=entry.name, key=addon_key)
            )
        raise MarketConflict(
            "kept_data",
            _T(
                "kept_data_of_other",
                name=entry.name,
                other=kept.name,
                entry_id=kept.entry_id,
                key=addon_key,
            ),
        )

    def _check_profiles(self, profile_paths: list[str]) -> None:
        """Refuse a profile list :meth:`_mount_on` would refuse — before
        anything has been registered (issue #351)."""
        for path in profile_paths:
            if path in MODEL_SESSION_PROFILE_PATHS:
                raise HTTPException(
                    status_code=400,
                    detail=_T("curator_profile"),
                )
            if not any(p.path == path for p in self.dynamic_gateway.config.profiles):
                raise HTTPException(status_code=404, detail=_T("no_profile", path=path))

    async def _remove_addon(
        self, plan: InstallPlan, *, keep_data: bool, volume: str | None
    ) -> bool:
        """Remove a container add-on whose install did not complete, and its
        data only if this install created it (#996). ``False`` if it failed."""
        if plan.addon_key is None:
            return True
        try:
            await self.runtime.remove(plan.addon_key, keep_data=keep_data, volume=volume)
        except Exception:  # noqa: BLE001 - the original error is what matters
            logger.exception("could not remove the add-on container %s", plan.addon_key)
            return False
        return True

    async def _forget_registration(self, key: str) -> bool:
        """Undo an in-memory registration whose install did not complete.

        Both halves are tried; ``False`` if one failed.
        """
        forgotten = True
        try:
            await self.dynamic_gateway.remove_upstream(key)
        except KeyError:
            pass
        except Exception:  # noqa: BLE001 - the original error is what matters
            logger.exception("could not roll back the gateway registration of %s", key)
            forgotten = False
        try:
            await self.upstream_service.unregister(key)
        except Exception:  # noqa: BLE001 - the original error is what matters
            logger.exception("could not roll back the upstream registration of %s", key)
            forgotten = False
        return forgotten

    async def _mount_on(self, key: str, profile_paths: list[str]) -> None:
        self._check_profiles(profile_paths)
        for path in profile_paths:
            current = next(
                (p for p in self.dynamic_gateway.config.profiles if p.path == path), None
            )
            if current is None:  # pragma: no cover - _check_profiles ran first
                raise HTTPException(status_code=404, detail=_T("no_profile", path=path))
            if key in current.upstreams:
                continue
            # Issue #324: only the upstream list changes; every other profile
            # field (hidden_tools, messenger, semantic_routing, ...) is kept.
            await self.dynamic_gateway.set_profile_upstreams(path, [*current.upstreams, key])

    def _saved_in_config(self, key: str) -> bool:
        """Whether ``config.yaml`` names the server ``key``; ``True`` when
        the file cannot be read, so a caller writes it rather than guess."""
        try:
            raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return False
        except Exception:  # noqa: BLE001 - unreadable: assume it does
            logger.exception("could not read %s", self.config_path)
            return True
        gateway = raw.get("gateway") if isinstance(raw, dict) else None
        upstreams = gateway.get("upstreams") if isinstance(gateway, dict) else None
        if not isinstance(upstreams, list):
            return False
        return any(isinstance(u, dict) and u.get("key") == key for u in upstreams)

    def _persist(self) -> None:
        persist_gateway_settings(
            self.config_path, snapshot_gateway_settings(self.dynamic_gateway, self.config)
        )

    # -------------------------------------------------------- installed

    async def _out(
        self, record: InstalledAddonRecord, *, curated: CuratedIndexResult | None = None
    ) -> InstalledAddonOut:
        """One record's REST shape. ``curated`` is the index fetched once
        for a whole listing (see :meth:`list_installed`); left ``None`` for
        a single-record answer such as an install's own response."""
        sign_in: SignInStateOut | None = None
        plain = record.plain_env
        tool_count: int | None = None
        starting = False
        try:
            status = self.upstream_service.status(record.upstream_key)
            up, detail = status.up, status.localized_detail
            starting = not up and self._is_starting(record)
            if record.addon_key is not None and self.upstream_service.is_held(record.upstream_key):
                detail = self._held_because(record) or detail
            elif starting:
                detail = _T("starting", seconds=f"{READY_TIMEOUT_SECONDS:.0f}")
            tool_count = status.tool_count if status.up else None
            oauth = self.upstream_service.oauth
            upstream = self.upstream_service.config(record.upstream_key)
            if upstream.oauth is not None and oauth:
                sign_in = state_out(record.upstream_key, oauth.state(record.upstream_key))
            if record.addon_key is None:
                # A remote add-on's plain settings are its server's headers.
                plain = upstream.headers
        except UpstreamNotConfiguredError:
            # The generic `/api/gateway/upstreams` surface can disconnect a
            # server this store still remembers installing (it is a
            # separate write path — see the module docstring). Reported
            # honestly rather than a 500: this entry needs reinstalling or
            # removing from the list, not a crash.
            up, detail = False, "No longer connected — reinstall it, or remove it below."
        current_ref: str | None = None
        entry = await self.market_service.get_entry(record.entry_id, curated=curated)
        if entry is not None:
            current_ref = entry.source.value
        schema = _installed_schema(record, entry)
        classes = _field_classes(schema)
        # Another add-on under the same id says nothing about this one, and is
        # no newer version of it.
        own = entry if entry is not None and is_same_addon(record, entry) else None
        translation = translation_for(own) if own is not None else None
        data_note = None
        if own is not None:
            data_note = (translation.data_note if translation else None) or own.data_note
        if record.addon_key is None:
            screen = False
        elif record.approved is not None:
            # The screen the approved version has, not today's listing's.
            screen = record.approved.web_port is not None
        else:
            # An rc15 record keeps no approved version (issue #966): the
            # running container says whether it has a screen — the port the
            # supervisor labelled it with, which is also the one
            # :meth:`screen_url` opens. Today's listing may have changed.
            screen = await self._running_screen(record.addon_key)
        profiles = sorted(
            p.path
            for p in self.dynamic_gateway.config.profiles
            if record.upstream_key in p.upstreams
        )
        return InstalledAddonOut(
            upstream_key=record.upstream_key,
            entry_id=record.entry_id,
            name=record.name,
            kind=record.kind,  # type: ignore[arg-type]
            provenance=_provenance_of(record, own),
            installed_ref=record.installed_ref,
            current_ref=current_ref,
            update_available=(
                current_ref is not None
                and current_ref != record.installed_ref
                and record.kind == "container"
                and own is not None
            ),
            up=up,
            starting=starting,
            status=detail,
            profiles=profiles,
            installed_at=record.installed_at,
            screen=screen,
            settings={
                **{env: "plain" for env in record.plain_env},
                **{env: "secret" for env in record.secret_env},
            },
            sign_in=sign_in,
            config_schema=localized_schema(schema, translation),
            config={
                key: plain[key.upper()]
                for key, kind in classes.items()
                if kind == "plain" and key.upper() in plain
            },
            secrets_set=sorted(
                key
                for key, kind in classes.items()
                if kind == "secret" and key.upper() in record.secret_env
            ),
            route=await self._route(record.addon_key) if record.addon_key else None,
            tool_count=tool_count,
            data_note=data_note,
            memory=self.memory_of(record.upstream_key),
        )

    def _is_starting(self, record: InstalledAddonRecord) -> bool:
        """Whether an add-on that does not answer is only still starting."""
        key = record.upstream_key
        if record.addon_key is None:
            return False
        if key in self._starting:
            return True
        since = self._started_at.get(key)
        if since is None and self.upstream_service.is_held(key):
            # Palaia itself has just started, and checks it.
            if self._supervisor_down or key in self._why_off:
                return False
            since = self._began_at
        return since is not None and time.monotonic() - since < READY_TIMEOUT_SECONDS

    async def _start_and_note(
        self, record: InstalledAddonRecord, spec: AddonSpec, *, name: str
    ) -> AddonStatus:
        """:func:`_start_and_wait`, and since when the add-on starts."""
        key = record.upstream_key
        self._started_at[key] = time.monotonic()
        try:
            status = await _start_and_wait(self.runtime, record, spec, name=name)
        except BaseException:
            self._started_at.pop(key, None)
            raise
        # Without a health check it counts as ready before it answers.
        self._started_at[key] = time.monotonic()
        return status

    def _held_because(self, record: InstalledAddonRecord) -> str | None:
        """Why the start has not connected ``record``'s add-on yet, in the
        request's language; ``None``: nothing more than that it checks it."""
        if self._supervisor_down:
            return _T("supervisor_down", name=record.name)
        if record.upstream_key in self._busy:
            return _T("still_starting", name=record.name)
        why = self._why_off.get(record.upstream_key)
        return None if why is None else str(why)

    async def _route(self, addon_key: str) -> AddonRouteOut | None:
        """The add-on's route per its health check (issue #1204); ``None``
        when it names none or the supervisor cannot say."""
        try:
            output = await self.runtime.health_output(addon_key)
        except (SupervisorUnavailable, SupervisorRequestError):
            return None
        reported = parse_route(output)
        # SPEC-709: on palaia's network route, the route it is on.
        component = f"addon:{addon_key}"
        kind = self.route_provider.kind_for(component)
        describe = getattr(self.route_provider, "route_target", None)
        target = describe(kind) if callable(describe) and kind != "direct" else None
        return on_network_route(reported, kind, target)

    async def route_state(self, upstream_key: str) -> AddonRouteStateOut:
        """``GET /api/market/installed/{key}/route``: the route alone, for the
        dashboard to follow while it changes (issue #1204)."""
        record = self.installed_store.get(upstream_key)
        if record is None:
            raise HTTPException(status_code=404, detail=_T("not_installed", key=upstream_key))
        if record.addon_key is None:
            return AddonRouteStateOut()
        return AddonRouteStateOut(route=await self._route(record.addon_key))

    async def _running_screen(self, addon_key: str) -> bool:
        """Whether the add-on's container has a screen, per the supervisor;
        ``False`` when the supervisor cannot say."""
        try:
            status = await self.runtime.status(addon_key)
        except (SupervisorUnavailable, SupervisorRequestError):
            return False
        return status.web_port is not None

    async def _outs(self) -> list[InstalledAddonOut]:
        """Every installed record's REST shape, resolving all of them
        against **one** curated-index fetch rather than one per record
        (issue #321: ``GET /api/market/installed`` used to pay a full
        index round-trip — up to its 8 s timeout — per installed add-on)."""
        records = self.installed_store.list()
        if not records:
            return []
        curated = await self.market_service.curated_client.fetch()
        return [await self._out(record, curated=curated) for record in records]

    async def list_installed(self) -> list[InstalledAddonOut]:
        return await self._outs()

    async def update(self, upstream_key: str, request: UpdateRequest) -> InstalledAddonOut:
        """Start the image the marketplace lists now, with the settings it still declares.

        ADR-008 Decision 7: the new digest runs only after the owner
        consented to it — the dashboard opens the entry's consent screen
        (``POST /api/market/entry/{id}/consent``), which shows the newly
        pinned image, its rights and settings, and passes that token here.
        """
        self._refuse_while_starting(upstream_key)
        async with self._lock_for(upstream_key):
            return await self._update_locked(upstream_key, request)

    async def _update_locked(self, upstream_key: str, request: UpdateRequest) -> InstalledAddonOut:
        record = self.installed_store.get(upstream_key)
        if record is None:
            raise HTTPException(status_code=404, detail=_T("not_installed", key=upstream_key))
        if record.kind != "container":
            raise HTTPException(
                status_code=400,
                detail=_T("only_container"),
            )
        if record.addon_key is None or record.image is None:
            raise HTTPException(
                status_code=400,
                detail=_T("older_palaia", name=record.name),
            )
        entry = await self.market_service.get_entry(record.entry_id)
        if entry is None:
            raise HTTPException(
                status_code=404,
                detail=_T("no_longer_listed", entry_id=record.entry_id),
            )
        if not is_same_addon(record, entry):
            # Something else under the same id would get this one's data and keys.
            raise HTTPException(status_code=409, detail=_T("update_other_source", name=record.name))
        await self._check_own_volume(record)
        try:
            consented_hash = self.consent.consume(request.consent_token, record.entry_id)
            preview = await self._preview_for(entry)
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if preview.kind != "container" or preview.plan_hash != consented_hash:
            raise HTTPException(
                status_code=409,
                detail=_T("update_changed", name=entry.name),
            )
        assert preview.image is not None
        try:
            current = self.upstream_service.config(upstream_key)
        except UpstreamNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        try:
            old_secrets: dict[str, str] = {}
            for env_name, secret_name in record.secret_env.items():
                value = self.secret_store.get(secret_name)
                if value is None:
                    raise MarketInstallError(_T("setting_gone", env=env_name, name=record.name))
                old_secrets[env_name] = value
        except (MarketInstallError, SecretStoreError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # rc16 review H4.3: what the running version was approved with is
        # fixed before anything changes, so a failed update can restore it.
        old_approved = record.approved or await self._running_rights(record, old_secrets, current)
        if old_approved is None:
            raise HTTPException(
                status_code=409,
                detail=_T("rights_unknown", name=record.name),
            )
        try:
            carried = _carried_settings(record, entry)
        except MarketInstallError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        new_approved = _approved_of(entry)
        try:
            spec = _addon_spec(
                entry.name,
                preview.image,
                new_approved,
                carried.plain_env,
                {env: old_secrets[env] for env in carried.secret_env},
            )
            previous_spec = _addon_spec(
                record.name, record.image, old_approved, record.plain_env, old_secrets
            )
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # rc16 review: the rollback builds the previous version from the record
        # and today's stored settings. A setting changed since that version
        # started (a rotated key) would bring back something else than what ran,
        # so the running container must be exactly what the rollback would start.
        await self._check_restorable(record, previous_spec)

        # #1047: what runs now, with the rights and fingerprint the rollback
        # starts it with, so a restart can bring exactly it back too, also
        # for a record written before rc16 that kept neither.
        # #1091: a change an earlier start could not settle is replaced by
        # this update. The check above found nothing of it running, so it
        # is dropped here with the secret names only it used.
        base = replace(
            _without_open_change(record),
            approved=old_approved,
            spec=previous_spec.fingerprint(),
        )
        new_record = replace(
            base,
            # The listing the owner agreed to (rc24 review B11): the same
            # add-on's, though it may be listed elsewhere by now.
            provenance=entry.provenance,
            installed_ref=entry.source.value,
            image=preview.image,
            plain_env=carried.plain_env,
            secret_env=carried.secret_env,
            approved=new_approved,
            config_schema=entry.config_schema or {},
            network_route=entry.network_route,
            # #1092: names an earlier change could not delete stay listed;
            # #1091: so do those of a change this update replaces.
            unused_secrets=_still_unused(base, carried.dropped_secrets),
        )
        new_record = replace(new_record, spec=spec.fingerprint())
        try:
            # #994: the version about to start is on disk first; the next
            # start completes the update only if exactly it runs.
            self.installed_store.put(
                replace(
                    base,
                    pending=PendingChange(
                        action="update",
                        image=preview.image,
                        spec=spec.fingerprint(),
                        approved=new_approved,
                        installed_ref=entry.source.value,
                        plain_env=carried.plain_env,
                        secret_env=carried.secret_env,
                        config_schema=entry.config_schema or {},
                        network_route=entry.network_route,
                    ),
                )
            )
            # The old container is replaced by the first request (#807).
            status = await self._start(base, spec, name=entry.name, mode=entry.network_route)
            # The new version's rights decide how its results are marked: one
            # that now reads the internet hands back untrusted content (#493).
            await self._point_upstream_at(
                current,
                _addon_url(status, new_approved),
                untrusted_content=_reads_the_internet(entry),
            )
            new_record = await self._with_volume(new_record)
            # The record is the commit: once it names the new version, the
            # update has happened. Until then every failure goes back.
            self.installed_store.put(new_record)
        except BaseException as exc:
            restored = await _finish(self._undo_update(base, previous_spec, old_approved, current))
            if isinstance(exc, asyncio.CancelledError) or not isinstance(exc, Exception):
                raise
            outcome = _T("outcome_restored" if restored else "outcome_not_restored")
            if isinstance(exc, MarketInstallError):
                raise HTTPException(status_code=400, detail=f"{exc} {outcome}") from exc
            reason = (
                _not_saved(exc, "update") if isinstance(exc, _STORAGE_ERRORS) else _problems(exc)
            )
            raise HTTPException(status_code=500, detail=f"{reason} {outcome}") from exc

        new_record = self._drop_unused_secrets(new_record)
        try:
            await self.runtime.remove_old_images(record.addon_key, previous=record.image)
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            # The update worked; the next one deletes what stays now.
            logger.warning("could not delete old images of %s: %s", record.name, exc)
        self._publish(
            "addon.updated",
            {
                "entry_id": record.entry_id,
                "upstream_key": upstream_key,
                "installed_ref": entry.source.value,
            },
        )
        await self._connect_now(upstream_key)
        return await self._out(new_record)

    async def _check_restorable(self, record: InstalledAddonRecord, previous: AddonSpec) -> None:
        """Refuse an update the rollback could not undo exactly.

        The supervisor labels every container with the fingerprint of the
        spec it was started from. If one runs, it must be the spec the
        rollback would start; otherwise a failed update would bring back the
        old image with other settings than before.
        """
        assert record.addon_key is not None
        try:
            status = await self.runtime.status(record.addon_key)
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            raise HTTPException(
                status_code=503, detail=_T("cannot_update_now", name=record.name, reason=exc)
            ) from exc
        if status.state == "missing":
            return  # nothing runs: the rollback starts the recorded version
        if status.image != record.image or status.spec != previous.fingerprint():
            raise HTTPException(
                status_code=409,
                detail=_T("other_settings", name=record.name),
            )

    async def _undo_update(
        self,
        record: InstalledAddonRecord,
        previous: AddonSpec,
        approved: ApprovedContainer,
        current: UpstreamConfig,
    ) -> bool:
        """Put back container, upstream and record as they were; True if it runs again.

        The record last (#1091): until the previous version runs and its
        upstream is back, the record keeps the change open, so a process end
        or a failed start in between leaves the add-on disconnected and the
        next start settles the change (it starts the recorded version
        again). Closing it earlier let that start skip the rollback.
        """
        assert record.addon_key is not None
        key = record.upstream_key
        url = current.url
        restored = False
        try:
            status = await self._start(
                record, previous, name=record.name, mode=self._mode_of(record)
            )
            url = _addon_url(status, approved)
            restored = True
        except Exception:  # noqa: BLE001 - the failed update is what the owner is told
            logger.exception("could not start the previous version of %s again", record.name)
        back = False
        try:
            await self._put_upstream_back(current, url, checked=restored)
            back = True
        except Exception:  # noqa: BLE001 - the failed update is what the owner is told
            logger.exception("could not put back the upstream of %s", record.name)
        if not (restored and back):
            # Off until the next start settles the change still on record.
            self._why_off.pop(key, None)
            self.upstream_service.hold(key)
            try:
                await self.dynamic_gateway.refresh_upstreams([key])
            except Exception:  # noqa: BLE001 - the failed update is what the owner is told
                logger.exception("could not disconnect %s", record.name)
            return restored
        try:
            if self.installed_store.get(key) != record:
                self.installed_store.put(record)
        except Exception:  # noqa: BLE001 - the original error is what matters
            logger.exception("could not put back the install record of %s", record.name)
        await self._connect_now(key)
        return restored

    async def _put_upstream_back(
        self, current: UpstreamConfig, url: str | None, *, checked: bool = False
    ) -> None:
        """Make the upstream ``current`` again (at ``url``), in memory and in ``config.yaml``.

        ``checked``: the approved version was just started at ``url``, so a
        hold on the add-on ends (#1091).
        """
        restored = current
        if url is not None and url != current.url:
            restored = UpstreamConfig.model_validate(
                current.model_copy(update={"url": url}).model_dump()
            )
        # The gateway and the upstream registry each get it back, whichever
        # of them the failed step had reached (#1092): the gateway's view is
        # what config.yaml is written from, the registry's what is connected.
        in_gateway = next(
            (u for u in self.dynamic_gateway.config.upstreams if u.key == current.key), None
        )
        if in_gateway != restored:
            await self.dynamic_gateway.register_upstream(restored)
        try:
            live = self.upstream_service.config(current.key)
        except UpstreamNotConfiguredError:
            live = None
        if live != restored:
            await self.upstream_service.register(restored)
        # Written either way: the failed step may have been this very write,
        # after the new address had reached the file.
        self._persist()
        if checked:
            await self._release_checked(current.key)
        await self.dynamic_gateway.refresh_upstreams([current.key])

    async def _running_rights(
        self,
        record: InstalledAddonRecord,
        secret_values: dict[str, str],
        current: UpstreamConfig,
    ) -> ApprovedContainer | None:
        """The approved runtime of an add-on installed before rc16.

        Such a record names the image and settings but not the rights. The
        running container carries the fingerprint of the exact spec it was
        started with; the one combination of rights that reproduces it is
        what was approved. ``None`` when that cannot be told.
        """
        assert record.addon_key is not None and record.image is not None
        try:
            status = await self.runtime.status(record.addon_key)
        except (SupervisorUnavailable, SupervisorRequestError):
            return None
        if status.spec is None or status.port is None or status.image != record.image:
            return None
        path = urlsplit(current.url or "").path or "/mcp"
        for network in (False, True):
            for writable_root in (False, True):
                candidate = ApprovedContainer(
                    port=status.port,
                    web_port=status.web_port,
                    path=path,
                    network=network,
                    writable_root=writable_root,
                )
                try:
                    spec = _addon_spec(
                        record.name, record.image, candidate, record.plain_env, secret_values
                    )
                except MarketInstallError:
                    return None
                if spec.fingerprint() == status.spec:
                    return candidate
        return None

    async def _point_upstream_at(
        self, current: UpstreamConfig, url: str, *, untrusted_content: bool | None = None
    ) -> None:
        """Reconnect an upstream at ``url`` (a container add-on's address changed),
        and with ``untrusted_content`` set to how the add-on now runs."""
        changes: dict[str, Any] = {}
        if current.url != url:
            changes["url"] = url
        if untrusted_content is not None and current.untrusted_content != untrusted_content:
            changes["untrusted_content"] = untrusted_content
        if changes:
            # `model_copy` skips validators (same caveat SPEC-302's own
            # `PATCH /api/gateway/upstreams/{key}` documents) — re-construct.
            updated = UpstreamConfig.model_validate(current.model_copy(update=changes).model_dump())
            await self.dynamic_gateway.register_upstream(updated)
            await self.upstream_service.register(updated)
            self._persist()
        # Every caller has just checked that the approved version runs at
        # `url`: a hold on the add-on ends (#1091).
        await self._release_checked(current.key)
        await self.dynamic_gateway.refresh_upstreams([current.key])

    async def _release_checked(self, key: str) -> None:
        """End the hold on an add-on whose container palaia has just checked
        (#1091): the approved version runs. It is probed at once, not at the
        monitor's next pass."""
        if not self.upstream_service.is_held(key):
            return
        self.upstream_service.release(key)
        if key in self.upstream_service.configs:
            await self.upstream_service.probe(key)

    async def _connect_now(self, key: str) -> None:
        """Connect an add-on that was just started again (#1442), not only at
        the health monitor's next pass: one that ran while its container was
        replaced found it down. Never raises, the change itself is done."""
        service = self.upstream_service
        deadline = time.monotonic() + CONNECT_WAIT_SECONDS
        try:
            was_up = service.is_up(key)
            while service.config(key).enabled and not service.is_held(key):
                if (await service.probe(key)).up or time.monotonic() >= deadline:
                    break
                await asyncio.sleep(READY_POLL_SECONDS)
            if service.is_up(key) != was_up:
                await self.dynamic_gateway.refresh_upstreams([key])
        except Exception:  # noqa: BLE001 - see above
            logger.exception("could not connect %s after its change", key)

    # --------------------------------------------------------- settings

    async def change_settings(
        self, upstream_key: str, request: SettingsRequest
    ) -> InstalledAddonOut:
        """Change an installed add-on's settings without a reinstall (#844).

        A container add-on starts again with the new environment and keeps
        its data; a remote add-on's server gets the new headers and key. A
        failure puts the previous settings back.
        """
        self._refuse_while_starting(upstream_key)
        async with self._lock_for(upstream_key):
            return await self._change_settings_locked(upstream_key, request)

    async def _change_settings_locked(
        self, upstream_key: str, request: SettingsRequest
    ) -> InstalledAddonOut:
        record = self.installed_store.get(upstream_key)
        if record is None:
            raise HTTPException(
                status_code=404, detail=f"no add-on installed under {upstream_key!r}"
            )
        if record.pending is not None:
            raise HTTPException(
                status_code=409,
                detail=f"a change of {record.name!r} was cut off and is not settled yet. "
                "Fix: restart palaia, then try again.",
            )
        try:
            current = self.upstream_service.config(upstream_key)
        except UpstreamNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        schema = _installed_schema(record, await self.market_service.get_entry(record.entry_id))
        if schema is None:
            raise HTTPException(
                status_code=409,
                detail=f"palaia does not know the settings form of the version of {record.name!r} "
                "that is installed. Fix: update it, or uninstall it and install it again.",
            )
        if record.kind == "container":
            return await self._change_container_settings(record, current, schema, request)
        if record.kind == "remote" and record.addon_key is None:
            return await self._change_remote_settings(record, current, schema, request)
        raise HTTPException(
            status_code=400, detail=f"{record.name!r} has no settings palaia can change."
        )

    def _settings_change_of(
        self,
        record: InstalledAddonRecord,
        schema: dict[str, Any],
        request: SettingsRequest,
        plain_env: dict[str, str],
    ) -> SettingsChange:
        try:
            return _settings_change(
                record.name,
                record.entry_id,
                schema,
                request,
                plain_env=plain_env,
                secret_env=record.secret_env,
                taken=self._taken_for_new(except_key=record.upstream_key),
            )
        except (MarketInstallError, SecretStoreError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    async def _change_container_settings(
        self,
        record: InstalledAddonRecord,
        current: UpstreamConfig,
        schema: dict[str, Any],
        request: SettingsRequest,
    ) -> InstalledAddonOut:
        key = record.upstream_key
        if record.addon_key is None or record.image is None:
            raise HTTPException(
                status_code=400,
                detail=f"{record.name!r} was installed by an older palaia that ran add-ons "
                "differently. Uninstall it and install it again.",
            )
        change = self._settings_change_of(record, schema, request, record.plain_env)
        if not change.changed:
            return await self._out(record)
        try:
            old_secrets: dict[str, str] = {}
            for env_name, secret_name in record.secret_env.items():
                value = self.secret_store.get(secret_name)
                if value is None:
                    raise MarketInstallError(
                        f"the stored setting {env_name} of {record.name!r} is gone, so palaia "
                        "could not start it again as it runs now if the change failed. "
                        "Fix: uninstall it and install it again."
                    )
                old_secrets[env_name] = value
        except (MarketInstallError, SecretStoreError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # The running version's approved runtime stays: only its settings change.
        approved = record.approved or await self._running_rights(record, old_secrets, current)
        if approved is None:
            raise HTTPException(
                status_code=409,
                detail=f"palaia cannot tell which rights {record.name!r} was approved with, so "
                "it could not start it again if the change failed. "
                "Fix: uninstall it and install it again.",
            )
        new_values = {
            env: change.written[name] if name in change.written else old_secrets[env]
            for env, name in change.secret_env.items()
        }
        try:
            spec = _addon_spec(record.name, record.image, approved, change.plain_env, new_values)
            previous_spec = _addon_spec(
                record.name, record.image, approved, record.plain_env, old_secrets
            )
            previous = self._previous_secrets(change.written)
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        await self._check_own_volume(record)
        # As for an update: a failure starts exactly what runs now again.
        await self._check_restorable(record, previous_spec)
        # #1092: as for an update, the rights and fingerprint of what runs now
        # go into the record with the open change, so a record from before
        # rc16 that kept neither can be brought back after a process end too.
        base = replace(record, approved=approved, spec=previous_spec.fingerprint())
        new_record = replace(
            base,
            plain_env=change.plain_env,
            secret_env=change.secret_env,
            approved=approved,
            spec=spec.fingerprint(),
            config_schema=schema,
            unused_secrets=_still_unused(record, change.dropped),
        )
        self._claim(change.written, key)
        written: dict[str, str | None] = {}
        try:
            # #994: the settings about to start are on disk first.
            self.installed_store.put(
                replace(
                    base,
                    pending=PendingChange(
                        action="settings",
                        image=record.image,
                        spec=spec.fingerprint(),
                        approved=approved,
                        installed_ref=record.installed_ref,
                        plain_env=change.plain_env,
                        secret_env=change.secret_env,
                        config_schema=schema,
                    ),
                )
            )
            written = previous
            self._write_secrets(change.written)
            # The container is replaced; its volume, and so its /data, stays.
            status = await self._start(record, spec, name=record.name, mode=self._mode_of(record))
            await self._point_upstream_at(current, _addon_url(status, approved))
            new_record = await self._with_volume(new_record)
            # The commit: the record names the new settings.
            self.installed_store.put(new_record)
        except BaseException as exc:
            restored = await _finish(
                self._undo_settings(base, previous_spec, approved, current, written)
            )
            if isinstance(exc, asyncio.CancelledError) or not isinstance(exc, Exception):
                raise
            outcome = (
                "palaia started it again with its previous settings."
                if restored
                else "palaia could not start it again with its previous settings either; "
                "see the add-on's log."
            )
            if isinstance(exc, MarketInstallError):
                raise HTTPException(status_code=400, detail=f"{exc} {outcome}") from exc
            reason = (
                _not_saved(exc, "settings") if isinstance(exc, _STORAGE_ERRORS) else _problems(exc)
            )
            raise HTTPException(status_code=500, detail=f"{reason} {outcome}") from exc
        finally:
            self._release(change.written, key)
        return await self._settings_changed(new_record, change)

    async def _change_remote_settings(
        self,
        record: InstalledAddonRecord,
        current: UpstreamConfig,
        schema: dict[str, Any],
        request: SettingsRequest,
    ) -> InstalledAddonOut:
        """A remote add-on's plain settings are its server's headers; its
        first secret is the key it sends (see :func:`_plan_http`)."""
        key = record.upstream_key
        if current.url != record.installed_ref:
            # Its keys go only to the server approved at install: a server
            # set up under this name since, or pointed elsewhere, gets none.
            raise HTTPException(
                status_code=409,
                detail=f"{record.name!r} no longer connects to the address it was installed "
                "with, so palaia does not send it the add-on's settings. Fix: uninstall it "
                "and install it again.",
            )
        was_up = self.upstream_service.is_up(key)
        declared = _field_classes(schema)
        plain_envs = {name.upper() for name, kind in declared.items() if kind == "plain"}
        secret_envs = [name.upper() for name, kind in declared.items() if kind == "secret"]
        plain_now = {env: value for env, value in current.headers.items() if env in plain_envs}
        change = self._settings_change_of(record, schema, request, plain_now)
        if not change.changed:
            return await self._out(record)
        headers = {
            **{env: value for env, value in current.headers.items() if env not in plain_envs},
            **change.plain_env,
        }
        auth = current.auth
        ours = {name: env for env, name in record.secret_env.items()}
        # The setting it sends as its key: the one recorded at install; for
        # a record from before, the one it sends now, or, if it sends none
        # and signs in with none, the form's only secret (as an install
        # makes it). Never one picked by its place in the form (#1092): with
        # several secrets and none recorded, none is sent. Only that setting
        # is ever sent: cleared, the server gets no key, never another secret
        # of the add-on.
        auth_env = record.auth_env
        if auth_env is None and auth is not None:
            auth_env = ours.get(auth.secret_name)
        if auth_env is None and auth is None and current.oauth is None and len(secret_envs) == 1:
            auth_env = secret_envs[0]
        if auth is None or auth.secret_name in ours:
            # A key the owner set up on the server themselves stays.
            if auth_env is None or auth_env not in change.secret_env:
                auth = None
            elif auth is None:
                auth = UpstreamAuthConfig(secret_name=change.secret_env[auth_env])
            else:
                auth = auth.model_copy(update={"secret_name": change.secret_env[auth_env]})
        try:
            updated = UpstreamConfig.model_validate(
                current.model_copy(update={"headers": headers, "auth": auth}).model_dump()
            )
            previous = self._previous_secrets(change.written)
        except ValidationError as exc:
            raise HTTPException(
                status_code=400,
                detail="these settings cannot be turned into a server configuration: "
                f"{_problems(exc)}.",
            ) from exc
        except MarketInstallError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        new_record = replace(
            record,
            plain_env=change.plain_env,
            secret_env=change.secret_env,
            config_schema=schema,
            unused_secrets=_still_unused(record, change.dropped),
            auth_env=auth_env,
        )
        pending = PendingChange(
            action="settings",
            image=None,
            spec=_remote_fingerprint(updated),
            approved=None,
            installed_ref=record.installed_ref,
            plain_env=change.plain_env,
            secret_env=change.secret_env,
            config_schema=schema,
            # #1092: the role of each secret and the server as it was are
            # journaled, so the next start completes or undoes exactly this;
            # #1173: with the address they were for.
            auth_env=auth_env,
            previous={**_server_settings(current), "url": current.url},
        )
        self._claim(change.written, key)
        written: dict[str, str | None] = {}
        opened: PendingChange | None = None
        try:
            self.installed_store.put(replace(record, pending=pending))
            opened = pending
            written = previous
            self._write_secrets(change.written)
            try:
                await self.dynamic_gateway.register_upstream(updated)
            except (UpstreamConflictError, ValidationError, ValueError) as exc:
                raise MarketInstallError(_problems(exc)) from exc
            status = await self.upstream_service.register(updated)
            if not status.up and (was_up or status.sign_in_refused):
                # A mistyped key: the server that answered before does not
                # now, so the settings that worked stay (#844). A server that
                # refuses the new key is never given it, also when it was
                # thought down before (#1092: a status from a passing outage,
                # or none yet right after the start).
                raise MarketInstallError(
                    f"{record.name!r} does not answer with the new settings: {status.detail}"
                )
            self._persist()
            await self.dynamic_gateway.refresh_upstreams([key])
            self.installed_store.put(new_record)
        except BaseException as exc:
            back = await _finish(self._undo_remote_settings(record, opened, current, written))
            if isinstance(exc, asyncio.CancelledError) or not isinstance(exc, Exception):
                raise
            outcome = {
                "back": "The previous settings stay.",
                "at_start": str(_T("settings_back_at_start")),
                "not_back": str(_T("settings_not_back")),
            }[back]
            if isinstance(exc, (MarketInstallError, GatewayConfigError, SecretStoreError)):
                raise HTTPException(status_code=400, detail=f"{exc} {outcome}") from exc
            reason = (
                _not_saved(exc, "settings") if isinstance(exc, _STORAGE_ERRORS) else _problems(exc)
            )
            raise HTTPException(status_code=500, detail=f"{reason} {outcome}") from exc
        finally:
            self._release(change.written, key)
        return await self._settings_changed(new_record, change)

    async def _undo_settings(
        self,
        record: InstalledAddonRecord,
        previous: AddonSpec,
        approved: ApprovedContainer,
        current: UpstreamConfig,
        written: dict[str, str | None],
    ) -> bool:
        """Put back a container add-on's record, container, server and the
        secrets the change wrote; True if it runs again."""
        restored = await self._undo_update(record, previous, approved, current)
        self._restore_secrets(written, key=record.upstream_key)
        return restored

    async def _undo_remote_settings(
        self,
        record: InstalledAddonRecord,
        pending: PendingChange | None,
        current: UpstreamConfig,
        written: dict[str, str | None],
    ) -> Literal["back", "at_start", "not_back"]:
        """Put back the server, the secrets the change wrote and the record of
        a remote add-on (best effort).

        ``pending`` is the open change on record, ``None`` if it never got
        there (then nothing else was changed either). The decision to undo
        it is journaled first (#1092), so a next start that finds the change
        still open puts the previous settings back, as this answer says,
        instead of completing it. Then the server: until it is back, the
        record keeps the change open, and the secrets the new settings use
        stay with them. A secret is deleted only once no saved server
        configuration names it any more.

        ``back`` once all of it is back, ``at_start`` if the next start
        finishes the undo, ``not_back`` if not even that could be recorded.
        """
        if pending is None:
            return "back"
        open_left: Literal["at_start", "not_back"] = "not_back"
        try:
            self.installed_store.put(replace(record, pending=replace(pending, undo=True)))
            open_left = "at_start"
        except Exception:  # noqa: BLE001 - the original error is what matters
            logger.exception("could not record the undo of the settings change of %s", record.name)
        try:
            await self._put_upstream_back(current, None)
        except Exception:  # noqa: BLE001 - the original error is what matters
            logger.exception("could not put back the server of %s", record.name)
            return open_left
        dropped = [name for name, value in written.items() if value is None]
        named = self._named_by_server(record.upstream_key, dropped)
        if named:
            logger.error(
                "the server of %s still names %s; the settings change stays open",
                record.name,
                ", ".join(named),
            )
            return open_left
        if not self._restore_secrets(written, key=record.upstream_key):
            return open_left
        try:
            if self.installed_store.get(record.upstream_key) != record:
                self.installed_store.put(record)
        except Exception:  # noqa: BLE001 - the original error is what matters
            logger.exception("could not put back the install record of %s", record.name)
            return open_left
        return "back"

    def _named_by_server(self, key: str, names: Iterable[str]) -> list[str]:
        """Which of ``names`` the server ``key`` is set up with: in the
        upstream registry, in the gateway, or in the saved ``config.yaml``
        (#1092). Every name counts as named while the file cannot be read."""
        wanted = set(names)
        if not wanted:
            return []
        referenced = self._server_references(key)
        if referenced is None:
            return sorted(wanted)
        return sorted(wanted & referenced)

    def _server_references(self, key: str | None = None) -> set[str] | None:
        """The secret names servers are set up with: in the upstream
        registry, in the gateway and in the saved ``config.yaml`` (#1092).
        Only the server ``key``'s, or with ``None`` every server's (#1174).
        ``None`` when the file cannot be read: then any name may be in it.
        The same check ``DELETE /api/secrets?only_unused`` makes (#1269)."""
        configs: list[UpstreamConfig] = [
            u for u in self.dynamic_gateway.config.upstreams if key is None or u.key == key
        ]
        if key is None:
            configs.extend(self.upstream_service.configs.values())
        else:
            with contextlib.suppress(UpstreamNotConfiguredError):
                configs.append(self.upstream_service.config(key))
        users = server_secret_users(self.config_path, configs, key=key)
        return None if users is None else set(users)

    async def _settings_changed(
        self, record: InstalledAddonRecord, change: SettingsChange
    ) -> InstalledAddonOut:
        """After the commit: the secrets no longer used go, and the event fires."""
        record = self._drop_unused_secrets(record)
        self._publish(
            "addon.settings_changed",
            {
                "entry_id": record.entry_id,
                "upstream_key": record.upstream_key,
                "settings": change.changed,
            },
        )
        if record.kind == "container":
            await self._connect_now(record.upstream_key)
        return await self._out(record)

    async def uninstall(
        self,
        upstream_key: str,
        *,
        delete_data: bool = False,
        installed_at: float | None = None,
    ) -> None:
        """Remove an installed add-on.

        Its data stays unless ``delete_data`` (owner decision 2026-12-23):
        a container add-on's volume is kept and remembered in
        :attr:`kept_data`, and installing the same add-on from the same
        source again uses it again.
        The keys and secrets its install stored are always deleted; a new
        install asks for them again.

        ``installed_at`` names the installation the owner was shown (rc24
        review M5): the key comes back with every install, so an old dialog
        could otherwise remove a newer one. Deleting data needs it.
        """
        self._refuse_while_starting(upstream_key)
        async with self._lock_for(upstream_key):
            await self._uninstall_locked(
                upstream_key, delete_data=delete_data, installed_at=installed_at
            )

    async def _uninstall_locked(
        self, upstream_key: str, *, delete_data: bool, installed_at: float | None
    ) -> None:
        record = self.installed_store.get(upstream_key)
        if record is None:
            raise HTTPException(status_code=404, detail=_T("not_installed", key=upstream_key))
        if installed_at != record.installed_at and (delete_data or installed_at is not None):
            raise HTTPException(status_code=409, detail=_T("addon_replaced", name=record.name))
        if record.addon_key is None:
            await self._remove_record(record, delete_data=delete_data)
            return
        async with self._volume_lock(record.addon_key):
            await self._remove_record(record, delete_data=delete_data)

    async def _remove_record(self, record: InstalledAddonRecord, *, delete_data: bool) -> None:
        upstream_key = record.upstream_key
        found = DataVolume(exists=None)
        if record.addon_key is not None:
            # The container goes first: an add-on palaia forgot but that
            # still runs would be invisible to the owner.
            try:
                found = await self.runtime.volume(record.addon_key)
                if delete_data:
                    self._refuse_unproven(record.name, record.volume, found)
                await self.runtime.remove(
                    record.addon_key, keep_data=not delete_data, volume=found.id
                )
            except (SupervisorUnavailable, SupervisorRequestError) as exc:
                raise HTTPException(
                    status_code=503,
                    detail=_T("cannot_remove_now", name=record.name, reason=exc),
                ) from exc
        # The keys the install stored go with it: a later install of an
        # entry under the same name starts from nothing.
        stored = [*record.secret_env.values(), *record.unused_secrets]
        with contextlib.suppress(UpstreamNotConfiguredError):
            auth = self.upstream_service.config(upstream_key).auth
            if auth is not None and auth.secret_name is not None:
                stored.append(auth.secret_name)
        try:
            await self.dynamic_gateway.remove_upstream(upstream_key)
        except KeyError:
            pass
        await self.upstream_service.unregister(upstream_key)
        self._persist()
        if record.addon_key is not None:
            if delete_data:
                self.kept_data.delete(record.addon_key)
            else:
                kept = KeptData(
                    addon_key=record.addon_key,
                    entry_id=record.entry_id,
                    name=record.name,
                    removed_at=time.time(),
                    provenance=record.provenance,
                    installed_ref=record.installed_ref,
                    volume=record.volume,
                )
                if found.exists and found.id is not None:
                    # What the volume itself says now, or that it is not its.
                    kept = (
                        replace(kept, volume=found.id)
                        if proves_volume(record.volume, found)
                        else KeptData.of_nobody(record.addon_key, found)
                    )
                self.kept_data.put(kept)
        self.installed_store.delete(upstream_key)
        self._delete_secrets(sorted(set(stored)), key=upstream_key)
        self._publish(
            "addon.uninstalled", {"entry_id": record.entry_id, "upstream_key": upstream_key}
        )

    # -------------------------------------------------------- kept data

    async def list_kept_data(self) -> list[KeptDataOut]:
        """The data removed add-ons left on this server and that is still
        there (owner decision 2026-12-23). A record whose volume is gone is
        dropped; one the supervisor cannot answer for is listed."""
        installed = {r.addon_key for r in self.installed_store.list() if r.addon_key}
        kept: list[KeptDataOut] = []
        for record in self.kept_data.list():
            if record.addon_key in installed:
                # Installed again: the data is in use, not left behind.
                continue
            found = await self._data_volume(record.addon_key)
            if found.exists is False:
                # Only this removal's record: another may have replaced it
                # while the supervisor was asked.
                self.kept_data.delete(record.addon_key, removal_id=record.removal_id)
                continue
            record = self._kept_now(record, found)
            kept.append(
                KeptDataOut(
                    addon_key=record.addon_key,
                    entry_id=record.entry_id,
                    name=record.name,
                    removed_at=record.removed_at,
                    removal_id=record.removal_id,
                )
            )
        return kept

    async def delete_kept_data(self, addon_key: str, *, removal_id: str | None) -> None:
        """Delete the data a removed add-on left behind. Refused (409) while
        the add-on is installed again and uses it, and unless ``removal_id``
        names the removal whose data it is now (rc24 review M5)."""
        # The volume's lock: no install may start on a volume that is being
        # deleted, whichever add-on it is.
        async with self._volume_lock(addon_key):
            record = self.kept_data.get(addon_key)
            if record is None:
                raise HTTPException(status_code=404, detail=_T("no_kept_data", key=addon_key))
            if any(r.addon_key == addon_key for r in self.installed_store.list()):
                raise HTTPException(
                    status_code=409, detail=_T("kept_data_in_use", name=record.name)
                )
            changed = HTTPException(
                status_code=409, detail=_T("kept_data_changed", name=record.name)
            )
            if removal_id != record.removal_id:
                raise changed
            try:
                found = await self.runtime.volume(addon_key)
                if self._kept_now(record, found) is not record:
                    # After a restore: another volume than the one it names.
                    raise changed
                self._refuse_unproven(record.name, record.volume, found)
                # Nothing of the add-on runs any more: this removes its
                # volume, and only the one just compared.
                await self.runtime.remove(addon_key, keep_data=False, volume=found.id)
            except (SupervisorUnavailable, SupervisorRequestError) as exc:
                raise HTTPException(
                    status_code=503,
                    detail=_T("cannot_delete_data_now", name=record.name, reason=exc),
                ) from exc
            self.kept_data.delete(addon_key)

    async def screen_url(self, upstream_key: str) -> str:
        """Where the add-on's screen answers, for :func:`relay_screen`.

        The port is the approved version's; for a record from before rc16,
        which keeps none, the running container's (the supervisor's label,
        set from the listing the owner consented to), never today's listing.
        """
        try:
            record = self.installed_store.get(upstream_key)
        except StateError as exc:
            raise ScreenUnavailable(str(exc), code=CLOSE_UNREACHABLE) from exc
        if record is None or record.addon_key is None:
            raise ScreenUnavailable(
                f"No container add-on is installed under {upstream_key!r}.",
                code=CLOSE_NO_SCREEN,
            )
        try:
            status = await self.runtime.status(record.addon_key)
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            raise ScreenUnavailable(
                f"palaia cannot reach its add-on supervisor: {exc}", code=CLOSE_UNREACHABLE
            ) from exc
        # #1047: the approved version's port, not the one the container reports.
        web_port = record.approved.web_port if record.approved is not None else status.web_port
        if web_port is None:
            raise ScreenUnavailable(f"{record.name} has no screen.", code=CLOSE_NO_SCREEN)
        if status.state != "running" or status.address is None:
            raise ScreenUnavailable(
                f"{record.name} is not running (state: {status.state}).",
                code=CLOSE_UNREACHABLE,
            )
        # #1047: the screen is the add-on's too. One palaia holds back (a
        # version or settings it did not approve, or a change it could not
        # finish) is not opened.
        if record.pending is not None or not self._runs_approved(record, status):
            raise ScreenUnavailable(
                f"{record.name} runs a version or settings palaia did not approve, so palaia "
                "does not open its screen. Fix: update it in Add-ons, or uninstall it and "
                "install it again.",
                code=CLOSE_NO_SCREEN,
            )
        return websockify_url(status.address, web_port)

    # ------------------------------------------------------- supervisor

    async def supervisor_state(self) -> SupervisorStateOut:
        try:
            info = await self.runtime.info()
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            return SupervisorStateOut(available=False, detail=str(exc))
        return SupervisorStateOut(
            available=True,
            detail="running",
            docker_version=info.docker_version,
            hub_network=info.hub_network,
        )

    async def reconcile_containers(self, only: Iterable[str] | None = None) -> int:
        """Reconnect every container add-on where the supervisor says it is now.

        After a hub update the new hub container is joined to nothing, and
        an add-on restarted by Docker may have a new address. Returns how
        many upstreams were pointed somewhere new.

        Each add-on is checked under its key's lock, from its record as it is
        then (#1091): an uninstall, update or settings change that ran while
        the supervisor was asked is never undone by an older copy. An add-on
        is released to the health monitor and the profiles only once its
        container was checked and its address is known; one that is not the
        approved version stays held, and so does one whose container does
        not run (#1172), until a later try finds it running.

        One that has no container (a backup restored on another server, a
        container somebody deleted) is started again in its approved version
        (#1293), once every other add-on was checked: its image may have to
        be downloaded first.

        ``only``: just these keys (the ones the start still holds), also when
        their record has gone meanwhile, for instance a cut-off install that
        was taken back: their hold ends, so a new install under the same key
        connects. An add-on whose check fails does not keep the others from
        theirs, also when the supervisor refuses its request (#1195: a
        foreign container of the same name, every time); they are named in
        :class:`_ReconcileIncomplete` at the end. A supervisor that cannot
        be reached is raised at once.
        """
        unsettled = await self._finish_interrupted()
        if only is None:
            keys = [r.upstream_key for r in self.installed_store.list() if r.addon_key is not None]
        else:
            keys = sorted(set(only))
        if not keys:
            return 0
        if any(self._is_container(key) for key in keys):
            await self.runtime.attach_hub()
        self._supervisor_down = False
        moved = 0
        failed: set[str] = set()
        waiting: set[str] = set()
        gone: list[str] = []
        for key in keys:
            if key in unsettled:
                # Its interrupted change is still open: it stays held.
                failed.add(key)
                continue
            try:
                moved += await self._settle_one(key, failed, waiting)
            except _NotStarted:
                gone.append(key)
        for key in gone:
            moved += await self._settle_one(key, failed, waiting, start=True)
        if failed or waiting:
            raise _ReconcileIncomplete(failed, waiting)
        return moved

    async def _settle_one(
        self, key: str, failed: set[str], waiting: set[str], *, start: bool = False
    ) -> int:
        """:meth:`_reconcile_one` under the add-on's lock, its key added to
        ``failed`` or ``waiting`` if it could not be settled. An add-on that
        has no container raises :class:`_NotStarted`; with ``start`` it is
        started."""
        async with self._lock_for(key):
            try:
                try:
                    return await self._reconcile_one(key)
                except _NotStarted:
                    if not start:
                        raise
                return await self._start_again(key)
            except SupervisorBusy:
                # It answers, only not about this add-on yet: a start that
                # an earlier hub process asked for may still be downloading.
                self._busy.add(key)
                logger.warning("the supervisor is still busy with %s", key)
                waiting.add(key)
            except (SupervisorUnavailable, _NotStarted):
                raise
            except SupervisorRequestError as exc:
                logger.warning("the supervisor refused the check of %s: %s", key, exc)
                failed.add(key)
            except _NotRunning:
                waiting.add(key)
            except Exception:  # noqa: BLE001 - the others are checked; this one again later
                logger.exception("could not check the container add-on %s", key)
                failed.add(key)
        return 0

    async def _start_again(self, key: str) -> int:
        """Start an installed add-on whose container is gone, exactly as the
        owner approved it (#1293); 1 if it moved. The caller holds its lock.

        From its record alone: the image digest, rights and settings the
        fingerprint on record was made of, never today's listing, and on its
        network route. What cannot be shown to be that is not started. The
        reason is kept for the add-on's card, and it is tried again, less and
        less often.

        Raises:
            _NotRunning: it does not run yet.
            SupervisorUnavailable: there is no supervisor to start it.
        """
        record = self.installed_store.get(key)
        assert record is not None and record.addon_key is not None
        try:
            current = self.upstream_service.config(key)
        except UpstreamNotConfiguredError:
            # Its server was taken out of the configuration: nothing to connect.
            self.upstream_service.release(key)
            return 0
        after, wait = self._start_after.get(key, (0.0, START_RETRY_SECONDS))
        if time.monotonic() < after:
            raise _NotRunning(key)
        self._why_off[key] = _T.later("starting_again", name=record.name)
        self._starting.add(key)
        logger.warning("the container of %s is gone; starting it again as approved", record.name)
        why: Text | str
        try:
            async with self._volume_lock(record.addon_key):
                record, spec = await self._to_start_again(record)
                status = await self._start(
                    record, spec, name=record.name, mode=self._mode_of(record)
                )
                known = await self._with_volume(record)
                if known != record:
                    record = known
                    self.installed_store.put(record)
            assert record.approved is not None and record.addon_key is not None
            self._on_its_route(record, status.route)
            url = _addon_url(status, record.approved)
            await self._point_upstream_at(current, url, untrusted_content=record.approved.network)
        except SupervisorUnavailable:
            raise
        except _NotStartedAsApproved as exc:
            why = exc.text
        except MarketInstallError as exc:
            cause = exc.__cause__
            if isinstance(cause, SupervisorUnavailable):
                raise cause from None
            if isinstance(cause, SupervisorRequestError) and cause.code == IMAGE_PULL_FAILED:
                why = _T.later("not_downloaded", name=record.name, reason=str(cause))
            else:
                why = _T.later("not_started_again", name=record.name, reason=exc.text)
        except Exception as exc:  # noqa: BLE001 - said on its card; tried again later
            logger.exception("could not start %s again", record.name)
            why = _T.later("not_started_again", name=record.name, reason=_problems(exc))
        else:
            self._tell_started_empty(key)
            return 1 if current.url != url else 0
        finally:
            self._starting.discard(key)
        self._why_off[key] = why
        self._start_after[key] = (
            time.monotonic() + wait,
            min(wait * 2, START_MAX_RETRY_SECONDS),
        )
        logger.warning("%s", why.render("en") if isinstance(why, Text) else why)
        raise _NotRunning(key)

    def _tell_started_empty(self, key: str) -> None:
        """Tell the owner, once, that an add-on that runs again began with an
        empty data volume."""
        record = self.installed_store.get(key)
        if record is None or not record.starts_empty:
            return
        self.installed_store.put(replace(record, starts_empty=False))
        report_problem(_T.later("started_empty", name=record.name))

    def _refuse_while_starting(self, key: str) -> None:
        """Say so at once instead of waiting for minutes, while palaia starts
        the add-on again, which can include its download (#1293)."""
        if key in self._starting:
            record = self.installed_store.get(key)
            name = key if record is None else record.name
            raise HTTPException(status_code=409, detail=_T("starting_again", name=name))

    async def _to_start_again(
        self, record: InstalledAddonRecord
    ) -> tuple[InstalledAddonRecord, AddonSpec]:
        """The approved version of ``record`` and the record to start it for,
        saved with the id of the data volume it gets.

        Raises:
            _NotStartedAsApproved: palaia cannot show that this is what the
                owner approved, or that the data on this server is its own.
        """
        assert record.addon_key is not None
        if record.image is None or record.approved is None:
            raise _NotStartedAsApproved(_T.later("approval_unknown", name=record.name))
        spec = self._approved_spec(
            record.name, record.image, record.approved, record.plain_env, record.secret_env
        )
        if spec is None or record.spec not in (None, spec.fingerprint()):
            raise _NotStartedAsApproved(_T.later("start_settings_changed", name=record.name))
        ready = replace(record, spec=spec.fingerprint())
        found = await self.runtime.volume(record.addon_key)
        if found.exists is False:
            ready = replace(ready, starts_empty=True)
            if found.id is not None and not record.volume:
                # As for an install: on record before it is made, so a try cut
                # off in between still finds its own volume.
                ready = replace(ready, volume=secrets_module.token_hex(16))
        elif found.exists is None or found.id is None:
            raise _NotStartedAsApproved(_T.later("data_unchecked", name=record.name))
        elif record.volume is None:
            # A volume without an id would pass for its own (proves_volume),
            # but after a restore another add-on may have left it here.
            raise _NotStartedAsApproved(_T.later("data_unsure", name=record.name))
        elif not proves_volume(record.volume, found):
            raise _NotStartedAsApproved(_T.later("data_not_its_own", name=record.name))
        if ready != record:
            self.installed_store.put(ready)
        return ready, spec

    def _is_container(self, key: str) -> bool:
        record = self.installed_store.get(key)
        return record is not None and record.addon_key is not None

    async def _reconcile_one(self, key: str) -> int:
        """Check and reconnect one container add-on; 1 if it moved. Holds its
        lock. :class:`_NotStarted` when there is no container to connect to."""
        record = self.installed_store.get(key)
        if record is None or record.addon_key is None:
            # Uninstalled, taken back or no container add-on any more:
            # there is no container to check, and nothing to hold.
            self.upstream_service.release(key)
            return 0
        if record.pending is not None:
            # #1047: neither version of an interrupted change could be
            # brought back; nothing of it is connected.
            await self._hold_back(record)
            return 0
        status = await self.runtime.status(record.addon_key)
        self._busy.discard(key)
        if status.state != "missing" and not self._runs_approved(record, status):
            # #994: not what the owner approved: it is not released to
            # its recorded port and rights, it stays disconnected.
            await self._hold_back(record)
            return 0
        if record.spec is None and record.approved is not None and status.spec is not None:
            # #1047: a record from before #994 gets the fingerprint its
            # approved version was just checked against.
            record = replace(record, spec=status.spec)
            self.installed_store.put(record)
        if status.state != "missing":
            # The approved version runs on it: the volume it has is its own.
            known = await self._with_volume(record)
            if known != record:
                record = known
                self.installed_store.put(record)
        if status.state in ("missing", "created"):
            raise _NotStarted(key)
        if status.address is None:
            # It does not run, for instance because the owner stopped it:
            # where it will listen is not known (#1172). Its recorded address
            # may belong to another container by now, so it stays held, and
            # the start checks it again until it runs.
            raise _NotRunning(key)
        try:
            current = self.upstream_service.config(key)
        except UpstreamNotConfiguredError:
            self.upstream_service.release(key)
            return 0
        # Where the running, approved version listens — not where
        # today's listing says a version listens (rc16 review H4.3).
        untrusted: bool | None = None
        if record.approved is not None:
            url = _addon_url(status, record.approved)
            # The record is what a failed write leaves right (rc16 review):
            # the marking follows the recorded version's rights too.
            untrusted = record.approved.network
        elif status.port is not None:
            path = urlsplit(current.url or "").path or "/mcp"
            url = f"http://{status.address}:{status.port}{path}"
        else:
            # Checked, but where it listens cannot be told: it stays where it is.
            await self._release_checked(key)
            await self.dynamic_gateway.refresh_upstreams([key])
            return 0
        await self._point_upstream_at(current, url, untrusted_content=untrusted)
        # It may only now be ready, after a start that ran out of time.
        self._tell_started_empty(key)
        return 1 if current.url != url else 0

    def _approved_spec(
        self,
        name: str,
        image: str | None,
        approved: ApprovedContainer | None,
        plain_env: dict[str, str],
        secret_env: dict[str, str],
    ) -> AddonSpec | None:
        """The spec an approved version is started with, from the record and
        today's stored settings; ``None`` when that cannot be told."""
        if image is None or approved is None:
            return None
        values: dict[str, str] = {}
        try:
            for env_name, secret_name in secret_env.items():
                value = self.secret_store.get(secret_name)
                if value is None:
                    return None
                values[env_name] = value
            return _addon_spec(name, image, approved, plain_env, values)
        except Exception:  # noqa: BLE001 - any failure: the spec is unknown
            logger.exception("could not rebuild the approved settings of %s", name)
            return None

    def _runs_approved(self, record: InstalledAddonRecord, status: AddonStatus) -> bool:
        """Whether the container is the recorded, approved version (#994, #1047).

        Its image, and the fingerprint of the spec it was started with: the
        one on record, or for a record from before #994 the one rebuilt from
        its approved runtime and settings. A record from before rc16 keeps no
        approved runtime; its rights are read off the running container
        (#966), so only its image is compared.
        """
        if status.image != record.image:
            return False
        if record.spec is not None:
            return status.spec == record.spec
        if record.approved is None:
            return True
        expected = self._approved_spec(
            record.name, record.image, record.approved, record.plain_env, record.secret_env
        )
        return expected is not None and status.spec == expected.fingerprint()

    async def _finish_interrupted(self) -> set[str]:
        """Finish or undo installs, updates and settings changes a process
        end cut off (#994, #844).

        Each record is read again under its key's lock (#1047): an install
        or update of this process that held the lock has finished by then,
        and only a change still open is taken back or completed. A remote
        install needs no supervisor and is settled even while it is down;
        a supervisor that cannot be reached is raised once every other
        record had its turn, so the start-up retries the rest. Returns the
        keys whose request the supervisor refused (#1195) or did not answer
        in time: their change stays open, the others go on. Secret names a committed change no
        longer uses are deleted too (#844).
        """
        failed: SupervisorUnavailable | None = None
        refused: set[str] = set()
        open_keys = [
            r.upstream_key for r in self.installed_store.list() if r.pending or r.unused_secrets
        ]
        for key in open_keys:
            async with self._lock_for(key):
                record = self.installed_store.get(key)
                if record is None:
                    continue
                pending = record.pending
                if pending is None:
                    self._drop_unused_secrets(record)
                    continue
                try:
                    if pending.action == "install":
                        await self._undo_interrupted_install(record, pending)
                    elif record.addon_key is None:
                        await self._settle_interrupted_remote(record, pending)
                    else:
                        await self._settle_interrupted_update(record, pending)
                except SupervisorBusy:
                    logger.warning("the supervisor is still busy with %s", record.name)
                    self._busy.add(key)
                    refused.add(key)
                except SupervisorUnavailable as exc:
                    failed = failed or exc
                except SupervisorRequestError as exc:
                    logger.warning(
                        "the supervisor refused to settle the change of %s: %s", record.name, exc
                    )
                    refused.add(key)
        if failed is not None:
            raise failed
        return refused

    async def _undo_interrupted_install(
        self, record: InstalledAddonRecord, pending: PendingChange
    ) -> None:
        """Take back what a cut-off install started; its record goes last,
        and only when every step was taken back (#1047)."""
        key = record.upstream_key
        logger.warning("the install of %s was cut off; removing what it had started", record.name)
        if record.addon_key is not None:
            # Only the volume this install made: a restored backup may name an
            # install whose place another add-on's data has taken since.
            found = await self.runtime.volume(record.addon_key)
            keep_data = pending.keep_data or not proves_volume(record.volume, found)
            await self.runtime.remove(record.addon_key, keep_data=keep_data, volume=found.id)
        complete = True
        if key in self.upstream_service.configs:
            complete = await self._forget_registration(key)
            self._persist()
        # Its secret names were new ones (#997): this install made them.
        complete = (
            self._delete_secrets(sorted(set(pending.secret_env.values())), key=key) and complete
        )
        if complete:
            self.installed_store.delete(key)
        else:
            logger.error("the install of %s could not be taken back completely yet", record.name)

    async def _settle_interrupted_update(
        self, record: InstalledAddonRecord, pending: PendingChange
    ) -> None:
        """Complete a cut-off update or settings change, or bring the version
        before it back (#994, #1047, #844).

        The new version counts only if its container is exactly the one the
        change started and it runs again; otherwise the recorded version is
        started again from the record and must run. Only then is the change
        closed. If neither can be brought back, it stays open and the add-on
        stays disconnected.
        """
        assert record.addon_key is not None
        status = await self.runtime.status(record.addon_key)
        change = "update" if pending.action == "update" else "settings change"
        new_spec = self._approved_spec(
            record.name, pending.image, pending.approved, pending.plain_env, pending.secret_env
        )
        if (
            new_spec is not None
            and pending.approved is not None
            and new_spec.fingerprint() == pending.spec
            and status.state != "missing"
            and status.image == pending.image
            and status.spec == pending.spec
        ):
            # The new version may take the route another way than the one
            # before it.
            started = replace(record, network_route=pending.network_route or record.network_route)
            try:
                await self._start(record, new_spec, name=record.name, mode=self._mode_of(started))
            except MarketInstallError:
                logger.exception(
                    "the %s of %s was cut off, and its new version does not run",
                    change,
                    record.name,
                )
            else:
                # The secret names only the settings before used go, as a
                # finished update or settings change deletes them (#844).
                self._complete_interrupted(
                    replace(record, image=pending.image, approved=pending.approved), pending
                )
                logger.warning(
                    "the %s of %s was cut off after it started; completed", change, record.name
                )
                return
        old_spec = self._approved_spec(
            record.name, record.image, record.approved, record.plain_env, record.secret_env
        )
        if old_spec is None or (record.spec is not None and old_spec.fingerprint() != record.spec):
            logger.error(
                "the %s of %s was cut off, and palaia cannot tell how the version before "
                "it was started; it stays disconnected",
                change,
                record.name,
            )
            return
        try:
            await self._start(record, old_spec, name=record.name, mode=self._mode_of(record))
        except MarketInstallError:
            logger.exception(
                "the %s of %s was cut off, and the version before it does not run",
                change,
                record.name,
            )
            return
        # The secret names only the cut-off change used were its own (#997).
        self._undo_interrupted(replace(record, spec=old_spec.fingerprint()), pending)
        logger.warning("the %s of %s was cut off; the version before it runs", change, record.name)

    async def _settle_interrupted_remote(
        self, record: InstalledAddonRecord, pending: PendingChange
    ) -> None:
        """A remote add-on's settings change (#844): completed if its
        server's configuration has the new settings, which are written
        after the new keys; undone otherwise. One whose undo had begun is
        undone in any case, its server's settings before it put back first
        (#1092): the owner was told the previous settings stay."""
        try:
            live = self.upstream_service.config(record.upstream_key)
        except UpstreamNotConfiguredError:
            live = None
        if pending.undo and pending.previous is not None:
            previous = dict(pending.previous)
            # A change journaled before #1173 was made at the installed
            # address: a change refuses any other (see _change_remote_settings).
            target = previous.pop("url", pending.installed_ref)
            if live is not None and live.url != target:
                # #1173: the server under this name now connects elsewhere;
                # it gets none of the add-on's previous headers or key.
                message = _T.later("settings_back_elsewhere", name=record.name)
                logger.error("%s", message.render("en"))
                report_problem(message)
                self._undo_interrupted(record, pending)
                return
            if live is not None:
                try:
                    before = UpstreamConfig.model_validate({**live.model_dump(), **previous})
                    await self._put_upstream_back(before, None)
                except Exception:  # noqa: BLE001 - the next start tries again
                    logger.exception(
                        "could not put back the server of %s; the next start tries again",
                        record.name,
                    )
                    return
            self._undo_interrupted(record, pending)
            logger.warning("the settings change of %s was cut off; undone", record.name)
            return
        reached = live is not None and _remote_fingerprint(live) == pending.spec
        if reached:
            try:
                reached = all(
                    self.secret_store.get(name) is not None for name in pending.secret_env.values()
                )
            except Exception:  # noqa: BLE001 - unreadable: nothing is concluded
                logger.exception("cannot settle the settings change of %s", record.name)
                return
        if reached:
            # The setting its server gets as its key goes with it (#1092).
            self._complete_interrupted(replace(record, auth_env=pending.auth_env), pending)
            logger.warning("the settings change of %s was cut off; completed", record.name)
        else:
            self._undo_interrupted(record, pending)
            logger.warning("the settings change of %s was cut off; undone", record.name)

    def _complete_interrupted(self, record: InstalledAddonRecord, pending: PendingChange) -> None:
        """Commit ``pending``; the secret names only the old settings used go,
        except those the change was told to keep (#1242)."""
        kept = {*pending.secret_env.values(), *pending.keep_secrets}
        done = replace(
            record,
            installed_ref=pending.installed_ref,
            plain_env=pending.plain_env,
            secret_env=pending.secret_env,
            spec=pending.spec if record.addon_key is not None else record.spec,
            network_route=pending.network_route or record.network_route,
            config_schema=(
                pending.config_schema if pending.config_schema is not None else record.config_schema
            ),
            pending=None,
            unused_secrets=tuple(
                sorted(
                    {
                        *record.unused_secrets,
                        *(n for n in record.secret_env.values() if n not in kept),
                    }
                )
            ),
        )
        self.installed_store.put(done)
        self._drop_unused_secrets(done)

    def _undo_interrupted(self, record: InstalledAddonRecord, pending: PendingChange) -> None:
        """Drop ``pending``; the secret names only it used were its own (#997)."""
        done = _without_open_change(replace(record, pending=pending))
        self.installed_store.put(done)
        self._drop_unused_secrets(done)

    async def _hold_back(self, record: InstalledAddonRecord) -> None:
        """Keep an add-on whose container is not the approved one disconnected.

        By a hold, not by switching it off (#1091): the owner's own on/off
        stays as it is in memory and in ``config.yaml``, and an update or
        settings change that starts the approved version connects it again.
        """
        message = _T.later("held_back", name=record.name)
        logger.error("%s", message.render("en"))
        report_problem(message)
        self._why_off.pop(record.upstream_key, None)
        self.upstream_service.hold(record.upstream_key)
        await self.dynamic_gateway.refresh_upstreams([record.upstream_key])

    # ---------------------------------------------------- network route

    def _mode_of(self, record: InstalledAddonRecord) -> AddonRouteMode:
        """How ``record``'s add-on takes the route, from the record alone:
        keeping an add-on on its route never waits for the catalog or fails
        with it. A record from before SPEC-709 gets its listing's way at the
        start (:meth:`take_route_settings`); until then palaia's browser
        takes it through its settings, as every version of it does, and any
        other add-on through ``env``. Neither has another way out."""
        if record.network_route in _ROUTE_MODES:
            return record.network_route  # type: ignore[return-value]
        return "settings" if record.entry_id == ROUTE_SETTINGS_ENTRY else "env"

    async def _listed_mode(
        self, record: InstalledAddonRecord, curated: CuratedIndexResult | None
    ) -> AddonRouteMode | None:
        """How the listing of ``record``'s add-on says it takes the route;
        ``None`` when it is not listed or that cannot be told now."""
        if curated is None:
            return None
        try:
            entry = await self.market_service.get_entry(record.entry_id, curated=curated)
        except Exception:  # noqa: BLE001 - asked again at the next start
            logger.exception("could not look up how %s takes the network route", record.name)
            return None
        return entry.network_route if entry is not None else None

    async def _with_route(
        self, spec: AddonSpec, addon_key: str, mode: NetworkRouteMode, *, name: str
    ) -> AddonSpec:
        """``spec`` on the add-on's current route (SPEC-709).

        Only an add-on with the ``network`` permission has a way out to put
        on a route; one without stays without. The route is outside the
        spec's fingerprint, so the approved identity stays the same.
        """
        if not spec.network:
            return spec
        try:
            env = await self.route_provider.addon_route_env(addon_key, mode)
        except Exception as exc:  # noqa: BLE001 - the provider's own plain words
            raise MarketInstallError(
                _T.later("could_not_start", name=name, reason=_reason(exc))
            ) from exc
        base = spec.model_dump(exclude={"route"})
        try:
            return AddonSpec.model_validate(
                {**base, "route": None if env is None else {"env": env}}
            )
        except ValidationError as exc:
            raise MarketInstallError(
                _T.later("cannot_be_started", name=name, reason=_problems(exc))
            ) from exc

    async def _start(
        self, record: InstalledAddonRecord, spec: AddonSpec, *, name: str, mode: NetworkRouteMode
    ) -> AddonStatus:
        """Apply ``spec`` on ``record``'s data and the add-on's route, and
        wait until it is ready."""
        addon_key = record.addon_key
        assert addon_key is not None
        routed = await self._with_route(spec, addon_key, mode, name=name)
        self._route_applied.pop(addon_key, None)
        status = await self._start_and_note(record, routed, name=name)
        # Started on its current route.
        self._route_failures.pop(addon_key, None)
        self._route_stopped.pop(addon_key, None)
        self._route_applied[addon_key] = status.route
        self._why_off.pop(record.upstream_key, None)
        self._start_after.pop(record.upstream_key, None)
        return status

    def route_components(self) -> list[AddonRouteInfo]:
        """Every installed container add-on, for the network route's list of
        components (SPEC-709). From the install records alone, no lookup."""
        return [
            AddonRouteInfo(
                addon_key=record.addon_key,
                upstream_key=record.upstream_key,
                name=record.name,
                mode=self._mode_of(record),
            )
            for record in self.installed_store.list()
            if record.addon_key is not None and record.kind == "container"
        ]

    async def apply_routes(self) -> None:
        """Put every running container add-on on its current route (SPEC-709).

        Called after the route changed. Each approved add-on with the
        ``network`` permission is applied again under its key's lock, from
        its record, with the route as it is now, unless its container
        already runs on that route. One that does not run, runs
        a version palaia did not approve, or has a change open is not
        started or replaced (the next start or change puts it on its
        route); while its route is not direct it only loses its direct way
        out, so it has none however it is started (``docker start``), and
        back on direct it gets it back.

        Everything it needs is in the install records and the supervisor's
        answers: no catalog is asked, and a failure with one add-on never
        keeps the others from their route.

        One whose install, update or start is under way gets its turn right
        after that; one that takes longer than :data:`ROUTE_WAIT_SECONDS`
        gets it in the background (:meth:`_apply_route_later`).

        Each one that could not be put on its route is listed by
        :meth:`route_failures` until it is.

        Raises:
            MarketInstallError: naming the add-ons that could not be put on
                their route; every other one was.
        """
        failed: list[str] = []
        later: list[asyncio.Task[None]] = []
        for record in self.installed_store.list():
            if record.addon_key is None:
                continue
            if self._lock_for(record.upstream_key).locked():
                later.append(self._apply_route_later(record.upstream_key))
                continue
            async with self._lock_for(record.upstream_key):
                try:
                    await self._apply_route_one(record.upstream_key)
                except Exception as exc:  # noqa: BLE001 - the others still get theirs
                    logger.exception("could not put %s on its network route", record.name)
                    failed.append(f"{record.name} ({exc})")
                    self._route_failures[record.addon_key] = str(exc)
                else:
                    self._route_failures.pop(record.addon_key, None)
        if later:
            # Most of what holds the lock is over in a moment.
            await asyncio.wait(later, timeout=ROUTE_WAIT_SECONDS)
        if failed:
            raise MarketInstallError(
                "palaia could not put these add-ons on the network route: " + "; ".join(failed)
            )

    def _apply_route_later(self, key: str) -> asyncio.Task[None]:
        """Put the add-on on its route as soon as its lock is free, without
        keeping the others or whoever changed the route waiting: an install,
        an update or a start that downloads its image holds it for minutes
        and may have begun with the route from before."""
        waiting = self._route_later.get(key)
        if waiting is not None:
            return waiting

        async def _run() -> None:
            async with self._lock_for(key):
                # From here on a further change of the route needs a turn of
                # its own: this one reads the route now.
                self._route_later.pop(key, None)
                record = self.installed_store.get(key)
                if record is None or record.addon_key is None:
                    return
                try:
                    await self._apply_route_one(key)
                except Exception as exc:  # noqa: BLE001 - shown; checked again every minute
                    logger.exception("could not put %s on its network route", record.name)
                    self._route_failures[record.addon_key] = str(exc)
                else:
                    self._route_failures.pop(record.addon_key, None)

        task = asyncio.create_task(_run())
        self._route_later[key] = task
        self._route_tasks.add(task)
        task.add_done_callback(self._route_tasks.discard)
        return task

    async def recheck_routes(self) -> None:
        """Check every add-on's real network state, as the supervisor sees
        it, and put it on its route where that is not so: one started
        outside palaia, connected to another network by hand, or not
        settled by the last :meth:`apply_routes` (SPEC-709). One with an
        install, update or settings change under way is left to that, which
        puts it on its route itself."""
        for record in self.installed_store.list():
            if record.addon_key is None or self._lock_for(record.upstream_key).locked():
                continue
            async with self._lock_for(record.upstream_key):
                try:
                    await self._apply_route_one(record.upstream_key)
                except (SupervisorUnavailable, SupervisorRequestError) as exc:
                    logger.warning("could not check the network route of %s: %s", record.name, exc)
                    self._route_failures[record.addon_key] = str(exc)
                except Exception as exc:  # noqa: BLE001 - the others still get theirs
                    logger.exception("could not put %s on its network route", record.name)
                    self._route_failures[record.addon_key] = str(exc)
                else:
                    self._route_failures.pop(record.addon_key, None)

    def route_failures(self) -> dict[str, str]:
        """Add-ons whose container could not be put on its current route
        yet (the last :meth:`apply_routes` failed for them, and nothing
        started them since), by add-on key, with the reason."""
        installed = {r.addon_key for r in self.installed_store.list()}
        return {k: v for k, v in self._route_failures.items() if k in installed}

    def applied_routes(self) -> dict[str, str | None]:
        """Per add-on key, the route (its fingerprint, ``None`` for none)
        the supervisor last confirmed the add-on's running container has
        (SPEC-709 status, #1269). Not listed: not confirmed on any."""
        installed = {r.addon_key for r in self.installed_store.list()}
        return {k: v for k, v in self._route_applied.items() if k in installed}

    async def _wants_route(self, addon_key: str, mode: AddonRouteMode) -> bool:
        """Whether the owner wants a route for the add-on now (a provider
        that cannot say counts as yes: fail closed)."""
        try:
            return await self.route_provider.addon_route_env(addon_key, mode) is not None
        except Exception:  # noqa: BLE001 - a route it cannot hand out is still a route
            return True

    def _note(self, key: str, **marks: str | None) -> None:
        """Write ``marks`` (``cut_off_container``, ``route_stopped``) into the
        add-on's record. Never an error: keeping it on its route comes
        first, and without the mark it only stays offline or stopped."""
        try:
            record = self.installed_store.get(key)
            if record is None or all(getattr(record, k) == v for k, v in marks.items()):
                return
            self.installed_store.put(replace(record, **marks))  # type: ignore[arg-type]
        except _STORAGE_ERRORS:
            logger.exception("could not update the install record of %s", key)

    async def _container(self, addon_key: str) -> ContainerIdentity | None:
        """Which container the add-on's is now; ``None`` when there is none
        or the supervisor does not say."""
        try:
            return await self.runtime.container(addon_key)
        except (SupervisorUnavailable, SupervisorRequestError) as exc:
            logger.warning("could not ask which container %s runs in: %s", addon_key, exc)
            return None

    async def _stop_off_route(self, record: InstalledAddonRecord, status: AddonStatus) -> None:
        """Stop an add-on that could still go out directly while its route
        is not direct (#1269): it is put on its route, and so started, once
        that is possible, also after a restart of the hub."""
        assert record.addon_key is not None
        # On record first: a process end right after the stop would leave an
        # add-on nobody starts again.
        await self._remember_stop(record)
        try:
            # Before the stop, so that it has no direct way out even if that
            # fails or something else starts it again.
            await self._take_direct_way_out(record, status)
        except Exception:  # noqa: BLE001 - it is stopped all the same
            logger.exception("could not take away the direct way out of %s", record.name)
        try:
            await self.runtime.stop(record.addon_key)
        except Exception:  # noqa: BLE001 - shown as failing; tried again with the route
            logger.exception("could not stop %s, which may still go out directly", record.name)
            return
        # Docker may have started it again between the two.
        await self._remember_stop(record)
        self._route_applied.pop(record.addon_key, None)
        self._started_at.pop(record.upstream_key, None)
        logger.warning(
            "stopped %s: it could not be put on its network route and would otherwise still "
            "go out directly",
            record.name,
        )

    async def _remember_stop(self, record: InstalledAddonRecord) -> None:
        """Note that palaia itself keeps the add-on's container, as it is
        now, stopped."""
        assert record.addon_key is not None
        found = await self._container(record.addon_key)
        if found is None:
            # This supervisor cannot say which one: known until a restart.
            if record.route_stopped is None:
                self._route_stopped.setdefault(record.addon_key, "")
            return
        mark = _started_container(found)
        self._route_stopped[record.addon_key] = mark
        self._note(record.upstream_key, route_stopped=mark)

    async def _stopped_by_route(self, record: InstalledAddonRecord) -> bool:
        """Whether palaia stopped the add-on's container because of its
        route and nobody started it since: then palaia starts it again. One
        somebody else stopped stays stopped."""
        assert record.addon_key is not None
        mark = self._route_stopped.get(record.addon_key, record.route_stopped)
        if mark is None:
            return False
        found = await self.runtime.container(record.addon_key)
        # "": this supervisor could not say which container it was.
        return mark == "" or (found is not None and mark == _started_container(found))

    async def _take_direct_way_out(self, record: InstalledAddonRecord, status: AddonStatus) -> None:
        """Take the container off the egress network and note which one it
        was, so that one gets it back on direct; a supervisor too old to do
        that is no failure (it is updated together with the hub)."""
        assert record.addon_key is not None
        if status.network:
            found = await self._container(record.addon_key)
            if found is not None:
                self._note(record.upstream_key, cut_off_container=found.container)
        try:
            await self.runtime.cut_off(record.addon_key)
        except SupervisorRequestError as exc:
            if exc.status not in (404, 405):
                raise
            logger.warning("this supervisor cannot take away an add-on's direct way out")

    async def _give_direct_way_out_back(
        self, record: InstalledAddonRecord, status: AddonStatus
    ) -> None:
        """Back on direct, the container palaia took off the egress network
        is connected to it again: exactly that one, running or not, so
        nothing gets a right it did not have and nothing is started."""
        assert record.addon_key is not None
        if record.cut_off_container is None:
            return
        if not status.network:
            found = await self.runtime.container(record.addon_key)
            if found is not None and found.container == record.cut_off_container:
                try:
                    await self.runtime.reconnect(record.addon_key, found.container)
                except SupervisorRequestError as exc:
                    if exc.status != 400:
                        raise
                    # Not the container that had it, or one made for a route.
                    logger.warning("%s does not get a direct way out: %s", record.name, exc)
        self._note(record.upstream_key, cut_off_container=None)

    async def _settle_way_out(self, record: InstalledAddonRecord, status: AddonStatus) -> None:
        """An add-on that is not applied again now keeps no direct way out
        while its route is not direct (started outside palaia, it would use
        it until the next change), and has it again once it is."""
        assert record.addon_key is not None
        if not await self._wants_route(record.addon_key, self._mode_of(record)):
            await self._give_direct_way_out_back(record, status)
        elif status.network:
            await self._take_direct_way_out(record, status)

    def _on_its_route(self, record: InstalledAddonRecord, route: str | None) -> None:
        """The supervisor confirmed the add-on's container runs on ``route``."""
        assert record.addon_key is not None
        self._route_applied[record.addon_key] = route
        self._route_stopped.pop(record.addon_key, None)
        self._note(record.upstream_key, cut_off_container=None, route_stopped=None)

    async def _run_direct_as_it_is(self, record: InstalledAddonRecord, status: AddonStatus) -> bool:
        """For an add-on palaia cannot rebuild (one of its stored settings
        is gone): on direct its own container, made without a route, needs
        no rebuilding. It gets its way out back and runs. False when that is
        not possible."""
        assert record.addon_key is not None
        if status.route is not None or await self._wants_route(
            record.addon_key, self._mode_of(record)
        ):
            return False
        await self._give_direct_way_out_back(record, status)
        if status.state != "running":
            # Only one palaia itself stopped gets here.
            await self.runtime.start(record.addon_key)
        status = await self.runtime.status(record.addon_key)
        if status.state != "running" or not status.network:
            return False
        self._on_its_route(record, None)
        return True

    async def _apply_route_one(self, key: str) -> None:
        record = self.installed_store.get(key)
        if record is None or record.addon_key is None:
            return
        if record.pending is None and (
            record.image is None or (record.approved is not None and not record.approved.network)
        ):
            # No way out to route.
            return
        addon_key = record.addon_key
        status = await self.runtime.status(addon_key)
        if (
            # An open change is settled by the next start; a record from
            # before rc16 has no approved runtime to start it again with.
            record.pending is not None
            or record.approved is None
            or not self._runs_approved(record, status)
            # Only a running container is put on the route here: applying
            # one that does not run would start it, also one the owner
            # stopped on purpose. Its next start puts it on the route. One
            # palaia stopped itself because it was off its route is started
            # on it now.
            or (
                status.state != "running"
                and not (
                    status.state in ("exited", "created") and await self._stopped_by_route(record)
                )
            )
        ):
            self._route_applied.pop(addon_key, None)
            await self._settle_way_out(record, status)
            return
        mode = self._mode_of(record)
        try:
            spec = self._approved_spec(
                record.name, record.image, record.approved, record.plain_env, record.secret_env
            )
            if spec is None or (record.spec is not None and spec.fingerprint() != record.spec):
                if await self._run_direct_as_it_is(record, status):
                    return
                # Not a success (#1269): it stays where it is, which may be
                # a way out the owner no longer wants for it.
                raise MarketInstallError(
                    f"palaia cannot rebuild how {record.name!r} was started (one of its stored "
                    "settings is missing or changed), so it cannot put it on its network route"
                )
            routed = await self._with_route(spec, addon_key, mode, name=record.name)
            if (
                status.state == "running"
                and status.route == routed.route_fingerprint()
                # Without a route it needs the direct way out a cut-off took.
                and status.network == (routed.route is None)
            ):
                # Already on this route: nothing to apply, nothing to reconnect.
                self._on_its_route(record, status.route)
                return
            self._route_applied.pop(addon_key, None)
            applied = await self._start_and_note(record, routed, name=record.name)
        except Exception:
            self._route_applied.pop(addon_key, None)
            if status.state != "running":
                # palaia stopped it and could not bring it back: what is
                # there now (maybe a new container) is still its to start.
                with contextlib.suppress(SupervisorUnavailable, SupervisorRequestError):
                    if (await self.runtime.status(addon_key)).state != "running":
                        await self._remember_stop(record)
            elif (status.route is None or status.network) and await self._wants_route(
                addon_key, mode
            ):
                # Its container may still have its direct way out.
                await self._stop_off_route(record, status)
            raise
        self._on_its_route(record, applied.route)
        try:
            current = self.upstream_service.config(key)
        except UpstreamNotConfiguredError:
            return
        await self._point_upstream_at(
            current, _addon_url(applied, record.approved), untrusted_content=record.approved.network
        )
        # In the background: the next add-on's turn does not wait for this
        # one's container to answer.
        connecting = asyncio.create_task(self._connect_now(key))
        self._route_tasks.add(connecting)
        connecting.add_done_callback(self._route_tasks.discard)

    async def take_route_settings(self) -> list[MigratedRoute]:
        """The route settings add-ons kept themselves, for palaia's route to
        adopt (SPEC-709 "Migration"; called once at start, before the
        add-ons are reconciled).

        An add-on of the browser's entry, or of any entry that takes the
        route through its settings, whose own ``ROUTE`` is ``proxy`` or
        ``tailscale``, is returned with its values and the names of its
        stored secrets; nothing of it changes here. The caller copies what
        it adopts, then calls :meth:`drop_route_settings`. Such an add-on
        whose own route is direct is returned as ``direct`` while it still
        names a stored proxy password or auth key (deleted only once copied,
        #1242); without one it has nothing to adopt, and its route settings
        are dropped here. Records from before SPEC-709 get the way their
        listing takes the route written to them. Idempotent: an add-on
        without route settings is not returned again.
        """
        curated: CuratedIndexResult | None = None
        try:
            curated = await self.market_service.curated_client.fetch()
        except Exception:  # noqa: BLE001 - what the records say is enough to go on
            logger.exception("could not look up how add-ons take the network route")
        found: list[MigratedRoute] = []
        direct: list[str] = []
        for listed in self.installed_store.list():
            if listed.addon_key is None:
                continue
            if listed.network_route is not None and not _has_route_fields(listed):
                # Nothing to take: do not wait for its lock, which the start
                # may hold while it downloads the add-on again (#1293). The
                # network route is applied only after this.
                continue
            try:
                async with self._lock_for(listed.upstream_key):
                    settings = await self._route_settings_of(listed.upstream_key, curated)
            except Exception:  # noqa: BLE001 - tried again at the next start
                logger.exception("could not read the route settings of %s", listed.name)
                continue
            if settings is None:
                continue
            if settings.route == "direct" and not (
                settings.proxy_password_secret or settings.tailscale_auth_key_secret
            ):
                direct.append(settings.addon_key)
            else:
                found.append(settings)
        for addon_key in direct:
            try:
                # It names no stored secret: there is nothing to delete.
                await self.drop_route_settings(addon_key, delete_secrets=True)
            except Exception:  # noqa: BLE001 - tried again at the next start
                logger.exception("could not drop the route settings of the add-on %s", addon_key)
        return found

    async def _route_settings_of(
        self, key: str, curated: CuratedIndexResult | None
    ) -> MigratedRoute | None:
        """One add-on's own route settings, ``None`` without any; see
        :meth:`take_route_settings`. The caller holds the add-on's lock."""
        record = self.installed_store.get(key)
        if record is None or record.addon_key is None:
            return None
        if record.network_route is None:
            listed_mode = await self._listed_mode(record, curated)
            if listed_mode is not None:
                # Only what the listing says is written down.
                record = replace(record, network_route=listed_mode)
                self.installed_store.put(record)
        if record.pending is not None or not _has_route_fields(record):
            return None
        if record.entry_id != ROUTE_SETTINGS_ENTRY and self._mode_of(record) != "settings":
            return None
        route = record.plain_env.get("ROUTE")
        return MigratedRoute(
            addon_key=record.addon_key or key,
            upstream_key=record.upstream_key,
            route=route if route in ("proxy", "tailscale") else "direct",  # type: ignore[arg-type]
            proxy_url=record.plain_env.get("PROXY_URL") or None,
            proxy_username=record.plain_env.get("PROXY_USERNAME") or None,
            tailscale_exit_node=record.plain_env.get("TAILSCALE_EXIT_NODE") or None,
            proxy_password_secret=record.secret_env.get("PROXY_PASSWORD"),
            tailscale_auth_key_secret=record.secret_env.get("TAILSCALE_AUTH_KEY"),
        )

    async def drop_route_settings(self, addon_key: str, *, delete_secrets: bool = False) -> None:
        """Remove an add-on's own route settings (SPEC-709 "Migration").

        The six route fields leave its settings and its settings form; its
        stored proxy password and auth key are deleted from the secret store
        only with ``delete_secrets``, which the caller passes only once their
        copy is stored (#1242). Without it they stay, also when the next
        start completes a change a process end cut off. The approved
        fingerprint is recorded for the settings without them, and the
        add-on is started again with them, crash-safe like a settings
        change (#844). An add-on that does not run only has its record
        changed. Idempotent: an add-on without route settings is left as it
        is.

        Raises:
            MarketInstallError: the add-on has a change open, runs a version
                palaia did not approve, or cannot be started again with its
                stored settings; nothing was changed then.
        """
        listed = next((r for r in self.installed_store.list() if r.addon_key == addon_key), None)
        if listed is None:
            return
        key = listed.upstream_key
        async with self._lock_for(key):
            record = self.installed_store.get(key)
            if record is None or record.addon_key != addon_key or not _has_route_fields(record):
                return
            if record.pending is not None:
                raise MarketInstallError(
                    f"a change of {record.name!r} was cut off and is not settled yet; "
                    "palaia moves its route settings at the next start."
                )
            if record.image is None or record.approved is None:
                raise MarketInstallError(_T("older_palaia", name=record.name))
            plain = {k: v for k, v in record.plain_env.items() if k not in _ROUTE_ENVS}
            secret_env = {k: v for k, v in record.secret_env.items() if k not in _ROUTE_ENVS}
            dropped = sorted({v for k, v in record.secret_env.items() if k in _ROUTE_ENVS})
            schema = _schema_without_route_fields(record.config_schema)
            old_spec = self._approved_spec(
                record.name, record.image, record.approved, record.plain_env, record.secret_env
            )
            new_spec = self._approved_spec(
                record.name, record.image, record.approved, plain, secret_env
            )
            if old_spec is None or new_spec is None:
                raise MarketInstallError(
                    f"palaia cannot read the stored settings of {record.name!r}, so it does "
                    "not move its route settings."
                )
            new_record = replace(
                record,
                plain_env=plain,
                secret_env=secret_env,
                config_schema=schema,
                spec=new_spec.fingerprint(),
                unused_secrets=(
                    _still_unused(record, dropped) if delete_secrets else record.unused_secrets
                ),
            )
            status = await self.runtime.status(addon_key)
            if status.state == "missing":
                self.installed_store.put(new_record)
                self._drop_unused_secrets(new_record)
                return
            if status.state != "running":
                # Stopped (by the owner, or it stopped itself): moving the
                # settings would start it (#1269). Nothing changes; the
                # next start of palaia moves them once it runs again, and
                # until then it keeps its own route, never direct.
                logger.info(
                    "%s does not run; its route settings move once it runs again", record.name
                )
                return
            if not self._runs_approved(record, status):
                raise MarketInstallError(_T("held_back", name=record.name))
            try:
                current = self.upstream_service.config(key)
            except UpstreamNotConfiguredError as exc:
                raise MarketInstallError(str(exc)) from exc
            base = replace(record, spec=old_spec.fingerprint())
            self.installed_store.put(
                replace(
                    base,
                    pending=PendingChange(
                        action="settings",
                        image=record.image,
                        spec=new_spec.fingerprint(),
                        approved=record.approved,
                        installed_ref=record.installed_ref,
                        plain_env=plain,
                        secret_env=secret_env,
                        config_schema=schema,
                        # Recorded with the change, so the next start
                        # completing a cut-off one keeps them as well.
                        keep_secrets=() if delete_secrets else tuple(dropped),
                    ),
                )
            )
            mode = self._mode_of(record)
            try:
                status = await self._start(record, new_spec, name=record.name, mode=mode)
                await self._point_upstream_at(current, _addon_url(status, record.approved))
                self.installed_store.put(new_record)
            except BaseException:
                await _finish(self._undo_update(base, old_spec, record.approved, current))
                raise
        self._drop_unused_secrets(new_record)

    def start_reconcile(self) -> None:
        """Run :meth:`reconcile_containers` in the background at startup.

        The supervisor may start after the hub, or long after it: it is
        tried again until it answers, a while every
        :data:`RECONCILE_RETRY_SECONDS`, then less often, at most
        :data:`RECONCILE_MAX_RETRY_SECONDS` apart. Every container add-on is
        held until its container was checked (#1091): call this before the
        health monitor starts. Each hold the start made is settled: released
        once checked, kept for one that is not the approved version.
        """
        if self._reconcile_task is not None:
            return
        try:
            records = self.installed_store.list()
        except StateError as exc:
            # #1047: the marketplace says so (its list answers with this
            # message); the rest of the hub starts.
            logger.error("%s", exc)
            report_problem(str(exc))
            # #1172: without the list no container add-on can be checked,
            # and its recorded address may belong to another container by
            # now: every server that can be one stays held.
            for key, config in self.upstream_service.configs.items():
                if _may_be_container_upstream(config):
                    self.upstream_service.hold(key)
            return
        # #1091: no container add-on is probed or mounted before its
        # container was checked; whatever answers at its address until then
        # (another version, other settings) is not asked for tools.
        held = {r.upstream_key for r in records if r.addon_key is not None}
        for key in held:
            self.upstream_service.hold(key)
        # A remote add-on's interrupted install is settled too (#1047).
        # So are secret names a committed change no longer uses (#844).
        if not held and not any(r.pending is not None or r.unused_secrets for r in records):
            return

        async def _run() -> None:
            todo = held
            delay = RECONCILE_RETRY_SECONDS
            attempt = 0
            while True:
                attempt += 1
                try:
                    moved = await self.reconcile_containers(todo)
                    logger.info("container add-ons reconnected (%d moved)", moved)
                    return
                except _ReconcileIncomplete as exc:
                    todo = exc.keys
                    logger.warning("%s; try %d, the next in %g s", exc, attempt, delay)
                except (SupervisorUnavailable, SupervisorRequestError) as exc:
                    self._supervisor_down = isinstance(
                        exc, SupervisorUnavailable
                    ) and not isinstance(exc, SupervisorBusy)
                    logger.warning(
                        "add-on supervisor not ready (%s); try %d, the next in %g s",
                        exc,
                        attempt,
                        delay,
                    )
                except Exception:  # noqa: BLE001 - never crash the hub over this
                    logger.exception(
                        "reconnecting container add-ons failed; try %d, the next in %g s",
                        attempt,
                        delay,
                    )
                await asyncio.sleep(delay)
                if attempt >= RECONCILE_ATTEMPTS:
                    delay = min(delay * 2, RECONCILE_MAX_RETRY_SECONDS)

        self._reconcile_task = asyncio.create_task(_run())

    async def aclose(self) -> None:
        if self._reconcile_task is not None:
            self._reconcile_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._reconcile_task
            self._reconcile_task = None
        for task in list(self._route_tasks):
            task.cancel()
        await asyncio.gather(*self._route_tasks, return_exceptions=True)

    async def check_updates(self) -> list[InstalledAddonOut]:
        """Recompute every installed container's update status and publish
        ``addon.update_available`` for one whose availability just turned
        on — called after the curated index refreshes (deliverable #4)."""
        changed: list[InstalledAddonOut] = []
        for out in await self._outs():
            if not out.update_available:
                self._update_announced.discard(out.upstream_key)
                continue
            changed.append(out)
            if out.upstream_key not in self._update_announced:
                # Issue #397: the event fires when availability *turns on*,
                # not on every index refresh while it stays on.
                self._update_announced.add(out.upstream_key)
                self._publish(
                    "addon.update_available",
                    {
                        "entry_id": out.entry_id,
                        "upstream_key": out.upstream_key,
                        "installed_ref": out.installed_ref,
                        "available_ref": out.current_ref,
                    },
                )
        return changed


@contextlib.contextmanager
def _state_errors() -> Iterator[None]:
    """A list of installed add-ons that cannot be read, or is damaged, is
    the marketplace's answer, in its plain words (#995, #1047), not a bare
    server error; the rest of the hub is not affected."""
    try:
        yield
    except StateError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def build_market_install_router(service: InstallService) -> APIRouter:
    router = APIRouter(prefix="/api/market", tags=["market"])

    @router.get("/entry/{entry_id:path}/plan", response_model=PlanPreview)
    async def plan_preview(entry_id: str) -> PlanPreview:
        """What installing this entry would run — for the consent screen (#349)."""
        with _state_errors():
            return await service.preview(entry_id)

    @router.post("/entry/{entry_id:path}/consent", response_model=ConsentTokenOut)
    async def issue_consent(entry_id: str) -> ConsentTokenOut:
        with _state_errors():
            return await service.issue_consent(entry_id)

    @router.post("/entry/{entry_id:path}/install", response_model=InstalledAddonOut)
    async def install_entry(
        entry_id: str, body: InstallRequest
    ) -> InstalledAddonOut | JSONResponse:
        try:
            with _state_errors():
                return await service.install(entry_id, body)
        except MarketConflict as exc:
            return JSONResponse(
                {"detail": exc.detail, "code": exc.code}, status_code=exc.status_code
            )

    @router.get("/installed", response_model=list[InstalledAddonOut])
    async def list_installed() -> list[InstalledAddonOut]:
        with _state_errors():
            return await service.list_installed()

    @router.get("/installed/{upstream_key}/route", response_model=AddonRouteStateOut)
    async def installed_route(upstream_key: str) -> AddonRouteStateOut:
        """The way a container add-on reaches the internet, and whether it
        works (issue #1204)."""
        with _state_errors():
            return await service.route_state(upstream_key)

    @router.post("/installed/{upstream_key}/update", response_model=InstalledAddonOut)
    async def update_installed(upstream_key: str, body: UpdateRequest) -> InstalledAddonOut:
        with _state_errors():
            return await service.update(upstream_key, body)

    @router.post("/installed/{upstream_key}/settings", response_model=InstalledAddonOut)
    async def change_settings(
        upstream_key: str, body: SettingsRequest, request: Request
    ) -> InstalledAddonOut:
        """Change an installed add-on's settings without a reinstall (#844)."""
        # Like removing it (#1054): what palaia sends with an add-on's sign-in
        # is the owner's to change.
        refuse_unless_owner_for_sign_in(request, service.upstream_service.oauth, upstream_key)
        return await service.change_settings(upstream_key, body)

    @router.get("/supervisor", response_model=SupervisorStateOut)
    async def supervisor_state() -> SupervisorStateOut:
        """Whether the add-on supervisor runs, for the dashboard (ADR-008)."""
        return await service.supervisor_state()

    @router.post("/installed/check_updates", response_model=list[InstalledAddonOut])
    async def check_updates() -> list[InstalledAddonOut]:
        with _state_errors():
            return await service.check_updates()

    @router.delete("/installed/{upstream_key}", status_code=204)
    async def uninstall_installed(
        upstream_key: str,
        request: Request,
        delete_data: bool = False,
        installed_at: float | None = None,
    ) -> None:
        # Uninstalling ends the add-on's sign-in: the owner's step, like
        # signing out (SPEC-706). Its data stays unless ``delete_data``
        # (owner decision 2026-12-23), which needs the ``installed_at`` of the
        # installation the owner was shown (rc24 review M5).
        refuse_unless_owner_for_sign_in(request, service.upstream_service.oauth, upstream_key)
        with _state_errors():
            await service.uninstall(
                upstream_key, delete_data=delete_data, installed_at=installed_at
            )

    @router.get("/kept-data", response_model=list[KeptDataOut])
    async def kept_data() -> list[KeptDataOut]:
        with _state_errors():
            return await service.list_kept_data()

    @router.delete("/kept-data/{addon_key}", status_code=204)
    async def delete_kept_data(addon_key: str, removal_id: str | None = None) -> None:
        with _state_errors():
            await service.delete_kept_data(addon_key, removal_id=removal_id)

    @router.websocket("/installed/{upstream_key}/screen")
    async def screen(websocket: WebSocket, upstream_key: str) -> None:
        """The add-on's screen as VNC over this WebSocket (issue #493)."""
        await relay_screen(websocket, service, upstream_key)

    return router


def wire_market_index_updates(event_bus: EventBus, service: InstallService) -> Callable[[], None]:
    """Subscribe ``service.check_updates()`` onto ``market.index.updated``
    (deliverable #4: "addon.update_available event, curated index version
    vs installed"). ``EventBus.on`` callbacks are synchronous, so the
    actual (async) check is scheduled as a background task — a failure in
    it is logged, never raised into the publisher (same posture every
    other bus subscriber in this codebase takes)."""

    _pending_checks: set[asyncio.Task[None]] = set()

    def _on_event(envelope: Envelope) -> None:
        if envelope.event != "market.index.updated":
            return

        async def _run() -> None:
            try:
                await service.check_updates()
            except Exception:  # noqa: BLE001 - a failed check must not break the bus
                logger.exception("checking for marketplace add-on updates failed")

        task = asyncio.create_task(_run())
        # Issue #397: a bare create_task can be garbage-collected mid-flight.
        _pending_checks.add(task)
        task.add_done_callback(_pending_checks.discard)

    return event_bus.on(_on_event)


__all__ = [
    "CONSENT_TTL_SECONDS",
    "ROUTE_FIELDS",
    "AddonRouteInfo",
    "MigratedRoute",
    "ConsentStore",
    "ConsentTokenOut",
    "InstallPlan",
    "InstallRequest",
    "InstallService",
    "InstalledAddonOut",
    "MarketConflict",
    "MarketInstallError",
    "SettingsRequest",
    "SupervisorStateOut",
    "UpdateRequest",
    "build_market_install_router",
    "wire_market_index_updates",
]
