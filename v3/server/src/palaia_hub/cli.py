"""``palaia`` command-line entry point.

Subcommands: ``serve`` (load config, build the app, run it under uvicorn with
graceful shutdown — in-flight requests drain on SIGTERM/SIGINT up to
``graceful_shutdown_timeout``), ``token`` (per-client bearer tokens),
``oauth`` (the OAuth 2.1 server's owner password, machine clients, GC),
``curator`` (inbox curation), ``doctor`` (check the whole hub and perform
the safe repairs), ``import`` (one subcommand per import source, plus
``auto``), ``update`` (switch the compose file's channel), ``backup``,
``backup-password`` and ``restore`` (SPEC-705: encrypted archives).

Every subcommand shares one error boundary in :func:`main`: a broken
``config.yaml`` or an unknown vault is a one-line ``palaia: …`` message
and exit code 1, never a traceback (issue #396).
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import getpass
import json
import os
import sys
import tempfile
import zipfile
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import uvicorn

from . import backup_crypto
from .aitools.client import HelperClient
from .aitools.runner import ModelSelection, build_curator_model_runner
from .aitools.spending import SpendingLedger
from .auth import TokenError, TokenStore
from .auth.scopes import vault_scope
from .backup import ArchivePlan, BackupError, write_archive_file
from .backup_schedule import BackupLedger
from .backup_targets import BackupTarget, BackupTargetError, run_target
from .backup_targets import build_targets as build_backup_targets
from .compose_update import DEFAULT_IMAGE, other_references, rewrite_compose_channel
from .config import (
    ConfigError,
    HubConfig,
    apply_config_overrides,
    config_file_path,
    load_config,
    palaia_home,
)
from .consolidation import cli as consolidation_cli
from .consolidation.apply import UndoRefused
from .consolidation.service import ConsolidationRefused, ConsolidationService, UnknownRun
from .consolidation.store import FILENAME as CONSOLIDATION_DB
from .consolidation.store import ConsolidationStore
from .curator import CURATOR_PROFILE_PATH, ApplyReport, CuratorRunReport, ProposalApplier
from .curator.wiring import TOKEN_ENV, CuratorWiring, build_curator
from .doctor import (
    HubDoctor,
    HubReport,
    RepairOutcome,
    default_checks,
    open_doctor_context,
    render_repairs,
    render_report,
)
from .gateway.config import (
    CONSOLIDATION_PROFILE_PATH,
    DEFAULT_GATEWAY_PROFILE,
    ProfileConfig,
    VaultMountConfig,
    profile_scopes,
)
from .gateway.settings_bridge import GatewaySettingsError, resolve_full_gateway_profiles
from .i18n import define_messages
from .importers import AUTO as IMPORT_AUTO
from .importers import (
    CLI_LIMITS,
    IMPORT_INPUT_ERRORS,
    ImportOptions,
    ImportReport,
    ImportService,
    LoaderFilter,
    LoadResult,
    items_from_directory,
    items_from_file,
    v2_source,
)
from .importers import get_source as get_import_source
from .importers import sources as import_sources
from .importers.items import extract_zip, path_sort_key
from .importers.models import DESTINATIONS as IMPORT_DESTINATIONS
from .index import VaultIndex, embed_progress
from .oauth import (
    AuthorizationServer,
    OAuthError,
    OAuthStore,
    ResourceRegistry,
    now_seconds,
    provision_machine_client,
    set_owner_password,
)
from .profile_generations import read_generation
from .restore import RestoreError, restore_archive
from .restore import finish_interrupted as finish_interrupted_restore
from .serve import build_production_app
from .startup import report_problem
from .state import StateError
from .state.startup import recover_home
from .update import (
    COMPOSE_UPDATE_LINE,
    COMPOSE_UPDATE_POWERSHELL,
    compose_update_line,
    compose_update_powershell,
)
from .upstream.secrets import SecretStore
from .vault import EventBus, VaultConfigError, VaultNotFoundError, VaultRegistry
from .vault.atomic import replace_file_bytes
from .vault.engine import VaultEngine

#: Start-up problems the dashboard shows, in its language (issue 718); the
#: terminal gets the English.
_T = define_messages(
    "cli",
    {
        "en": {
            "no_memory_yet": (
                "Sign-in is turned on, but this hub has no memory yet, so AI apps have nothing "
                "to connect to. Fix: create your first memory, then restart the hub."
            ),
        },
        "de": {
            "no_memory_yet": (
                "Die Anmeldung ist eingeschaltet, aber dieser hub hat noch kein Gedächtnis, also "
                "können sich KI-Apps mit nichts verbinden. Lösung: leg dein erstes Gedächtnis "
                "an und starte den hub dann neu."
            ),
        },
        "es": {
            "no_memory_yet": (
                "El inicio de sesión está activado, pero este hub aún no tiene ninguna "
                "memoria, así que las apps de IA no tienen a qué conectarse. Solución: crea tu "
                "primera memoria y luego reinicia el hub."
            ),
        },
        "fr": {
            "no_memory_yet": (
                "La connexion est activée, mais ce hub n'a encore aucune mémoire : les apps "
                "d'IA n'ont donc rien à quoi se connecter. Solution : crée ta première mémoire, "
                "puis redémarre le hub."
            ),
        },
        "it": {
            "no_memory_yet": (
                "L'accesso è attivo, ma questo hub non ha ancora nessuna memoria, quindi le app "
                "di AI non hanno niente a cui collegarsi. Soluzione: crea la tua prima memoria, "
                "poi riavvia l'hub."
            ),
        },
    },
)

#: Issue #396: the help used to list only the vault family, although the
#: token store accepts (and the team features need) the others. Telegram
#: joined with issue #439.
_SCOPE_HELP = (
    "Repeatable. 'vault:<key>:read' / 'vault:<key>:write' for a vault, "
    "'stash:read' / 'stash:write' for the stash, 'directory:read' / "
    "'directory:write' for the session directory, 'messenger:read' / "
    "'messenger:send' for the messenger, 'telegram:read' / 'telegram:send' "
    "for the Telegram connector. Omit for everything the profile mounts."
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="palaia")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "supervisor",
        help="Run the add-on supervisor (its own container, holds the docker socket; ADR-008)",
    )

    serve_parser = subparsers.add_parser("serve", help="Run the hub daemon")
    serve_parser.add_argument("--host", default=None, help="Override config host")
    serve_parser.add_argument("--port", type=int, default=None, help="Override config port")

    token_parser = subparsers.add_parser("token", help="Manage MCP client tokens")
    token_subparsers = token_parser.add_subparsers(dest="token_command", required=True)

    create_parser = token_subparsers.add_parser("create", help="Issue a new client token")
    create_parser.add_argument("--name", required=True, help="Human-readable client name")
    create_parser.add_argument("--profile", required=True, help="Gateway profile path to bind to")
    create_parser.add_argument(
        "--scope",
        dest="scopes",
        action="append",
        default=[],
        help=_SCOPE_HELP,
    )

    token_subparsers.add_parser("list", help="List known tokens (no secrets shown)")

    revoke_parser = token_subparsers.add_parser("revoke", help="Revoke a token by id")
    revoke_parser.add_argument(
        "token_id",
        help=(
            "Token id, from 'token list'. An id that starts with '-' (older "
            "tokens can) needs '--' before it: 'token revoke -- -AbC...'."
        ),
    )

    _add_oauth_parser(subparsers)
    _add_curator_parser(subparsers)
    _add_doctor_parser(subparsers)

    update_parser = subparsers.add_parser(
        "update",
        help="Set the palaia tag in a compose file and print the one command that updates it",
    )
    update_parser.add_argument(
        "--channel",
        choices=["stable", "beta"],
        default=None,
        help="Switch to this release channel (leaves the current one alone if omitted)",
    )
    update_parser.add_argument(
        "--file",
        default="docker-compose.yml",
        help="Path to your compose file (default: ./docker-compose.yml)",
    )

    backup_parser = subparsers.add_parser(
        "backup",
        help=(
            "Write everything this hub has saved — every vault, config, sign-in and "
            "connection setup, and the keys for connected tools — as one file on this "
            "machine (a tar.gz, or an encrypted .zip once a backup password is set). The "
            "same archive the dashboard's Back up action downloads; this is "
            "the way to take one on a hub whose dashboard has no sign-in turned on. With "
            "--target, writes it into a destination configured in config.yaml instead."
        ),
    )
    backup_parser.add_argument(
        "--out",
        default=None,
        help=(
            "Where to write the archive (a file, or a directory to put a timestamped file "
            "in). Default: a timestamped file in the current directory."
        ),
    )
    backup_parser.add_argument(
        "--target",
        dest="targets",
        action="append",
        default=[],
        metavar="NAME",
        help=(
            "Write to a destination configured under `backup.targets` in config.yaml "
            "instead (repeatable), applying its retention. Use --list-targets to see "
            "which are configured."
        ),
    )
    backup_parser.add_argument(
        "--all-targets",
        action="store_true",
        help="Write to every configured destination, in config.yaml order.",
    )
    backup_parser.add_argument(
        "--list-targets",
        action="store_true",
        help="List the configured destinations and exit, writing nothing.",
    )

    password_parser = subparsers.add_parser(
        "backup-password",
        help=(
            "Set the backup password on this machine (the dashboard's Backups screen does "
            "the same). From then on every backup is encrypted, and only this password "
            "opens it: a lost password makes those backups unrecoverable."
        ),
    )
    password_action = password_parser.add_mutually_exclusive_group()
    password_action.add_argument(
        "--change",
        action="store_true",
        help="Change it (asks for the current one). Earlier backups keep needing the old one.",
    )
    password_action.add_argument(
        "--forgot",
        action="store_true",
        help=(
            "Replace a lost password with a new one. Protects new backups only; earlier "
            "backups still need the lost password."
        ),
    )
    password_action.add_argument(
        "--status", action="store_true", help="Say whether a backup password is set."
    )

    restore_parser = subparsers.add_parser(
        "restore",
        help=(
            "Unpack a backup into an empty folder (the data folder of a stopped palaia). "
            "Asks for the backup password when the backup is encrypted."
        ),
    )
    restore_parser.add_argument("archive", help="The backup file (.zip or .tar.gz)")
    restore_parser.add_argument(
        "--into",
        required=True,
        help="The folder to restore into. It must be empty, unless --replace is given.",
    )
    restore_parser.add_argument(
        "--replace",
        action="store_true",
        help=(
            "Delete what is in --into first (only after the password was accepted). Stop "
            "palaia before you use it."
        ),
    )
    restore_parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="Read the backup password from the first line of standard input.",
    )

    consolidate_parser = subparsers.add_parser(
        "consolidate",
        help="Tidy a memory up: run it now, change the setting, list or undo runs",
        description=(
            "Without options: ask the palaia server to tidy MEMORY up now (it starts "
            "within a minute, with the model chosen in Settings > Model)."
        ),
    )
    consolidate_parser.add_argument("memory", help="The memory's name")
    consolidate_choice = consolidate_parser.add_mutually_exclusive_group()
    consolidate_choice.add_argument(
        "--mode",
        choices=["off", "suggest", "auto"],
        default=None,
        help="Set the memory's consolidation: off, suggest or auto",
    )
    consolidate_choice.add_argument(
        "--runs", action="store_true", help="List the memory's latest runs"
    )
    consolidate_choice.add_argument(
        "--undo", metavar="RUN", default=None, help="Undo every change of the run RUN"
    )

    import_parser = subparsers.add_parser("import", help="Import notes from another store")
    import_subparsers = import_parser.add_subparsers(dest="import_source", required=True)
    # One subcommand per registered import source (importers/registry.py),
    # plus `auto`: a new source is usable from the CLI without touching it.
    for source in import_sources().values():
        source_help, path_help = _IMPORT_HELP.get(
            source.name,
            (f"Import from {source.label}", "Path to the export folder, or a .zip of it"),
        )
        source_parser = import_subparsers.add_parser(source.name, help=source_help)
        source_parser.add_argument("path", help=path_help)
        _add_import_args(source_parser)
    auto_parser = import_subparsers.add_parser(
        IMPORT_AUTO, help="Detect the source from the files, then import"
    )
    auto_parser.add_argument(
        "path", help="Path to the export folder, a .zip of it, or a single export file"
    )
    _add_import_args(auto_parser)

    return parser


def _add_oauth_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The ``palaia oauth ...`` admin surface (SPEC-203).

    Deliberately CLI-only, not REST: setting the owner password and minting a
    machine identity change who can reach the hub, and MASTERPLAN §5.7 keeps
    "decisions that change the attack surface" off the chat/app surfaces. The
    dashboard's read-only client list is a later SPEC's job.
    """
    oauth_parser = subparsers.add_parser("oauth", help="Manage the OAuth 2.1 server")
    oauth_subparsers = oauth_parser.add_subparsers(dest="oauth_command", required=True)

    password_parser = oauth_subparsers.add_parser(
        "set-password", help="Create or replace the local owner account"
    )
    password_parser.add_argument("--username", required=True, help="Owner account username")

    machine_parser = oauth_subparsers.add_parser(
        "machine-client",
        help="Provision a machine client (client_credentials, pinned audience)",
    )
    machine_parser.add_argument("--name", required=True, help="Human-readable client name")
    machine_parser.add_argument(
        "--profile", required=True, help="MCP profile path this client is pinned to"
    )
    machine_parser.add_argument(
        "--scope",
        dest="scopes",
        action="append",
        default=[],
        help=_SCOPE_HELP,
    )

    oauth_subparsers.add_parser("clients", help="List registered clients (no secrets shown)")
    oauth_subparsers.add_parser("gc", help="Prune orphaned registered clients now")


def _add_curator_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The ``palaia curator ...`` surface (SPEC-206).

    ``run`` and ``apply`` are the same two passes the hub runs on a schedule
    when ``curator.enabled`` is on — exposed as commands so an operator can
    curate on demand, and so the curator is usable at all on a hub that
    would rather not run a background job.
    """
    curator_parser = subparsers.add_parser("curator", help="Curate the inbox into the vault")
    curator_subparsers = curator_parser.add_subparsers(dest="curator_command", required=True)

    run_parser = curator_subparsers.add_parser(
        "run", help="Curate every pending inbox capture once"
    )
    _add_curator_common_args(run_parser)

    apply_parser = curator_subparsers.add_parser(
        "apply", help="Apply approved review/ proposals (no model involved)"
    )
    _add_curator_common_args(apply_parser)

    token_parser = curator_subparsers.add_parser(
        "token", help="Mint the curator's own token, bound to the curator profile"
    )
    token_parser.add_argument("--name", default="curator", help="Human-readable name for the token")


def _add_doctor_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """The ``palaia doctor`` surface (issue #296).

    Runs on a hub that is not running: it opens everything read-only and
    never starts a background worker, so an operator whose hub will not
    come up can still ask what is wrong with it.
    """
    doctor_parser = subparsers.add_parser(
        "doctor",
        help=(
            "Check this whole hub — vaults, search, connected clients, configuration, "
            "storage — and say what to do about anything it finds"
        ),
    )
    doctor_parser.add_argument(
        "--vault",
        dest="vaults",
        action="append",
        default=[],
        help="Only check this vault; repeatable. Default: every registered vault.",
    )
    doctor_parser.add_argument(
        "--fix",
        action="store_true",
        help=(
            "Also perform the repairs that cannot lose anything (clear a stale git lock, "
            "sweep crash leftovers, rebuild the search index from the files, narrow file "
            "permissions), then report what was done."
        ),
    )
    doctor_parser.add_argument("--json", action="store_true", help="Print the report as JSON")


def _add_curator_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--vault",
        dest="vaults",
        action="append",
        default=[],
        help="Vault to work on; repeatable. Default: every registered vault.",
    )
    parser.add_argument("--json", action="store_true", help="Print the report as JSON")


#: Help texts of the original two import subcommands, kept as they were.
_IMPORT_HELP: dict[str, tuple[str, str]] = {
    "v2": (
        "Import a palaia v2 .palaia/ store",
        "Path to the v2 store (.palaia/ dir, or its parent)",
    ),
    "basic-memory": ("Import a basic-memory vault", "Path to the basic-memory vault directory"),
    "evernote": (
        "Import Evernote notebooks (.enex export)",
        "Path to one .enex file, a folder of them, or a .zip",
    ),
    "roam": (
        "Import a Roam Research graph (Export All > JSON)",
        "Path to the export .zip, its .json file, or a folder holding it",
    ),
    "notion": (
        "Import Notion pages and databases (Markdown & CSV export)",
        "Path to the export .zip, or its unzipped folder",
    ),
    "joplin-jex": (
        "Import a Joplin JEX (unpacked) or RAW export",
        "Path to the folder a .jex was unpacked into (tar -xf), or a RAW export folder",
    ),
    "bear": (
        "Import a Bear backup (.bear2bk)",
        "Path to the .bear2bk file, or its unzipped folder",
    ),
    "openviking": (
        "Import OpenViking memories (an .ovpack from 'ov export')",
        "Path to the .ovpack file, or its unzipped folder",
    ),
    "apple-notes": (
        "Import Apple Notes (the folder palaia's export script writes on the Mac)",
        "Path to the apple-notes-export folder, or a .zip of it",
    ),
}


def _add_import_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--vault", required=True, help="Destination v3 vault root (created if absent)"
    )
    parser.add_argument(
        "--vault-name", default="default", help="Vault name if the vault does not exist yet"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would be imported without writing anything",
    )
    parser.add_argument("--json", action="store_true", help="Print the report as JSON")
    parser.add_argument(
        "--exported-at",
        default=None,
        help="When the export was made (ISO 8601); recorded in each note's provenance",
    )
    parser.add_argument(
        "--as",
        dest="destination",
        choices=list(IMPORT_DESTINATIONS),
        default=None,
        help="Land items as finished notes or as inbox captures, for sources that offer both",
    )
    parser.add_argument(
        "--option",
        dest="options",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="A source-specific option (see docs/import-mappings.md); repeatable",
    )
    parser.add_argument(
        "--consolidate",
        choices=["off", "suggest", "auto"],
        default=None,
        help=(
            "Tidy this memory up after the import: off, suggest (proposals to approve) "
            "or auto. Asked on a terminal; needed without one while the memory has no "
            "consolidation setting yet"
        ),
    )


def serve(host: str | None = None, port: int | None = None) -> None:
    """Load config, build the app, and run it under uvicorn."""
    # SPEC-707: a change a process end interrupted is finished or undone
    # before anything reads the state it touched, config.yaml included.
    try:
        # A restore into the home that a process end cut off first: its
        # files are the state the rest recovers (palaia_hub.restore).
        finish_interrupted_restore(palaia_home())
        recover_home(palaia_home())
    except (StateError, RestoreError) as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"palaia: configuration error:\n{exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    overrides: dict[str, object] = {}
    if host is not None:
        overrides["host"] = host
    if port is not None:
        overrides["port"] = port
    if overrides:
        # Issue #327: `--host`/`--port` are subject to the same operating-mode
        # policy as config.yaml — `model_copy(update=...)` skipped it.
        try:
            config = apply_config_overrides(config, overrides)
        except ConfigError as exc:
            print(f"palaia: configuration error:\n{exc}", file=sys.stderr)
            raise SystemExit(1) from exc

    try:
        asyncio.run(_serve_async(config))
    except GatewaySettingsError as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


async def _serve_async(config: HubConfig) -> None:
    """Build the production app and serve it under uvicorn's async server.

    A separate ``asyncio.run`` boundary from ``uvicorn.Server.run()`` would
    mean two event loops (one to await :func:`build_production_app`'s
    vault/index opens, a second uvicorn starts internally) — using
    ``server.serve()`` directly inside this coroutine keeps everything on
    one loop, which is what lets a vault created at runtime (SPEC-210)
    actually reach the same :class:`~palaia_hub.gateway.dynamic.DynamicGateway`
    instance this function built.
    """
    production = await build_production_app(config, oauth_server=_maybe_oauth_server(config))
    uvicorn_config = uvicorn.Config(
        production.app,
        host=config.host,
        port=config.port,
        log_config=None,
        timeout_graceful_shutdown=int(config.graceful_shutdown_timeout),
    )
    server = uvicorn.Server(uvicorn_config)
    await server.serve()


def _profile_scopes(profiles: Sequence[ProfileConfig]) -> dict[str, list[str]]:
    """``{profile: grantable scopes}``, one entry per profile, scoped to
    exactly what *that* profile mounts (SPEC-301) — every vault it serves
    contributes a read and a write scope, and each mounted built-in family
    (stash SPEC-202, directory SPEC-402, messenger SPEC-403) contributes its
    own pair. The same vocabulary SPEC-108 tokens use, so a client's scopes
    mean the same thing whichever credential carried them; before this
    listed the built-ins, an OAuth client could never be granted them at
    all, only a ``plt_`` token could (found during SPEC-403).
    """

    return {profile.path: profile_scopes(profile) for profile in profiles}


def _gateway_profiles_for_oauth(
    config: HubConfig, vault_keys: Sequence[str] | None = None
) -> list[ProfileConfig]:
    """The profiles the OAuth server should issue tokens for — the *same*
    resolution ``palaia_hub.serve.build_production_app`` uses to build the
    real gateway (SPEC-301 deliverable #3's "one source of truth"), so the
    CLI's OAuth-server assembly (built before the gateway exists, see
    ``_maybe_oauth_server``'s caller) never disagrees with it about which
    profiles exist or what else each one carries.

    ``include_pending=True`` (#273): unlike ``build_production_app``, which
    only wants what it can mount *right now*, the OAuth server's grantable
    scope ceiling has to be decided once, at construction, and never
    changes after (:class:`~palaia_hub.oauth.service.AuthorizationServer`'s
    class docstring) — so a vault a ``gateway.profiles`` entry pre-declares
    but the wizard has not created yet still has to contribute its scopes
    here, or an operator could never turn on Cloud mode + OAuth before
    running the wizard's first "create a vault" step. See
    ``resolve_profiles``'s own docstring for the full reasoning, including
    why this never lets a live token do anything the real mount does not
    also allow.

    The consolidation profile (SPEC-702) is left out: only the hub's own
    runs use it, with tokens it mints per run.

    Falls back to the deprecated ``oauth.profiles`` list only when nothing
    resolves from the gateway's own shape at all (no ``gateway:`` section
    *and* no vault registered yet, pending or real) — "an old config still
    works" (SPEC-301 acceptance criterion), for the one case that
    genuinely has nothing else to go on. The moment even one vault exists
    (or is pre-declared), the gateway's own ``default`` profile resolves
    and takes over, same as any other config.
    """
    keys = sorted(VaultRegistry().names()) if vault_keys is None else sorted(vault_keys)
    try:
        profiles = resolve_full_gateway_profiles(
            config, keys, default_profile=DEFAULT_GATEWAY_PROFILE, include_pending=True
        )
    except GatewaySettingsError as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    # SPEC-702: the consolidation profile serves only the hub's own runs,
    # with tokens the hub mints per run; no AI app signs in to it.
    profiles = [p for p in profiles if p.path != CONSOLIDATION_PROFILE_PATH]
    if not profiles and config.oauth.profiles:
        profiles = [ProfileConfig(path=legacy) for legacy in config.oauth.profiles]
    return profiles


def _maybe_oauth_server(config: HubConfig) -> AuthorizationServer | None:
    """Build the authorization server if config asks for one; else ``None``.

    It also serves the owner's sign-in, which the admin session gate
    (:mod:`palaia_hub.admin_session`) resolves every dashboard call against,
    so it starts even with zero profiles: AI apps then have nothing to be
    granted until the first memory exists (its profile joins the server
    then, issue #971), but the
    owner's sign-in — and with it the admin API's protection — never
    depends on memories existing. Issue #273 still applies upstream, in
    ``_gateway_profiles_for_oauth``: a ``gateway.profiles`` entry that
    pre-declares a vault the wizard has not created yet reserves its scopes.
    """
    if not config.oauth.enabled:
        return None
    if not config.oauth.issuer:
        print(
            "palaia: oauth.enabled is true but oauth.issuer is not set. Fix: set "
            "`oauth.issuer` in config.yaml to the public https URL clients reach this "
            "hub at.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    profiles = _gateway_profiles_for_oauth(config)
    if not profiles:
        # Issue #561: this used to exit — and in a container that restarts
        # into the same exit forever, taking the dashboard (the one place
        # that could create the missing memory) down with it. Leaving the
        # server out instead took the owner's sign-in with it, and with that
        # the admin session gate, so the server starts with nothing to grant.
        problem = _T.later("no_memory_yet")
        print(f"palaia: {problem.render('en')}", file=sys.stderr)
        report_problem(problem)
    server = AuthorizationServer.build(config, _profile_scopes(profiles))
    print(
        f"OAuth 2.1 authorization server enabled (issuer {server.issuer}); "
        f"profiles: {', '.join(p.path for p in profiles) or 'none yet'}"
    )
    return server


def _oauth_server_for_admin() -> tuple[OAuthStore, HubConfig]:
    """Open the OAuth store for a CLI admin command, without an HTTP surface."""
    config = load_config()
    store = OAuthStore(palaia_home())
    store.open()
    return store, config


def _oauth_set_password(username: str) -> None:
    store, _config = _oauth_server_for_admin()
    password = getpass.getpass("New owner password: ")
    confirm = getpass.getpass("Repeat password: ")
    if password != confirm:
        print("palaia: the two passwords do not match.", file=sys.stderr)
        raise SystemExit(1)
    try:
        set_owner_password(store, username, password, now=now_seconds())
    except OAuthError as exc:
        print(f"palaia: {exc.description}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"Owner account set for {username!r}. Existing login sessions were cleared.")


def _oauth_machine_client(name: str, profile: str, scopes: list[str]) -> None:
    store, config = _oauth_server_for_admin()
    if not config.oauth.issuer:
        print(
            "palaia: oauth.issuer is not set, so a machine client cannot be "
            "pinned to a resource. Fix: set `oauth.issuer` in config.yaml.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    profile_paths = [p.path for p in _gateway_profiles_for_oauth(config)] or [profile]
    registry = ResourceRegistry(config.oauth.issuer, profile_paths)
    try:
        audience = registry.audience(profile)
        generation = read_generation(palaia_home(), profile)
        provisioned = provision_machine_client(
            store,
            client_name=name,
            audience=audience,
            scopes=scopes,
            now=now_seconds(),
            generation=generation.id if generation is not None else None,
        )
    except (KeyError, OAuthError) as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"Provisioned machine client {provisioned.client.client_id!r} for {audience}.")
    print("Copy the secret now — it will not be shown again:")
    print(f"  {provisioned.client_secret}")


def _oauth_clients() -> None:
    store, _config = _oauth_server_for_admin()
    clients = store.list_clients()
    if not clients:
        print("No registered OAuth clients yet.")
        return
    for client in clients:
        kind = "machine" if client.is_machine else client.source
        print(f"{client.client_id}  {kind:8}  {client.client_name!r}  scopes={list(client.scopes)}")


def _oauth_gc() -> None:
    store, config = _oauth_server_for_admin()
    report = store.prune_clients(
        now=now_seconds(),
        ttl_seconds=config.oauth.client_gc_ttl,
        throttle_seconds=config.oauth.client_gc_interval,
        force=True,
    )
    print(
        f"Pruned {report.pruned_count} orphaned client(s); kept "
        f"{report.kept_machine} machine and {report.kept_active} active client(s)."
    )


def _token_create(name: str, profile: str, scopes: list[str]) -> None:
    store = TokenStore()
    try:
        created = store.create(name, profile, scopes)
    except TokenError as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"Created token {created.info.id!r} for {name!r} (profile={profile!r}).")
    print("Copy it now — it will not be shown again:")
    print(f"  {created.token}")


def _token_list() -> None:
    store = TokenStore()
    tokens = store.list_tokens()
    if not tokens:
        print("No tokens yet. Create one with `palaia token create`.")
        return
    for info in tokens:
        status = "revoked" if info.revoked_at else "active"
        print(
            f"{info.id}  {status:8}  {info.name!r}  profile={info.profile!r}  scopes={info.scopes}"
        )


def _token_revoke(token_id: str) -> None:
    store = TokenStore()
    try:
        info = store.revoke(token_id)
    except TokenError as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"Revoked token {info.id!r} ({info.name!r}).")


async def _curator_context(
    vault_keys: Sequence[str],
) -> tuple[CuratorWiring, dict[str, VaultEngine]]:
    """Open the requested vaults (all of them by default) and wire the curator."""
    config = load_config()
    registry = VaultRegistry()
    names = list(vault_keys) or sorted(registry.names())
    engines: dict[str, VaultEngine] = {}
    mounts: list[VaultMountConfig] = []
    for name in names:
        engine = await registry.get(name)
        engines[name] = engine
        mounts.append(
            VaultMountConfig(
                key=name,
                name=name,
                purpose=engine.info().purpose or "A palaia memory vault.",
            )
        )
    home = palaia_home()

    def secret(name: str) -> str | None:
        # Opened only when an API-key session asks, and closed right after.
        store = SecretStore(home)
        try:
            return store.get(name)
        finally:
            store.close()

    # SPEC-701: the model chosen in Settings > Model, like the hub's own
    # curator. This process cannot mint tokens the running hub accepts, so
    # sessions sign in with the static curator token (`palaia curator token`).
    # Running this command is itself the request, so with no model ever chosen
    # the old default command runs, as it always did; a saved "No model" stays
    # no model.
    session_runner = build_curator_model_runner(
        config,
        selection=ModelSelection(config.model),
        client=HelperClient.from_env(),
        key_provider=secret,
        ledger=SpendingLedger(home),
        tokens=None,
        scopes=list,
        default_enabled=True,
    )
    return build_curator(config, engines, mounts, home=home, session_runner=session_runner), engines


async def _run_curator(vault_keys: Sequence[str]) -> list[CuratorRunReport]:
    wiring, _engines = await _curator_context(vault_keys)
    try:
        return [await runner.run_once() for runner in wiring.runners.values()]
    finally:
        await wiring.aclose()


async def _run_curator_apply(vault_keys: Sequence[str]) -> list[ApplyReport]:
    wiring, engines = await _curator_context(vault_keys)
    try:
        # `curator.auto_apply: false` means "do not apply on the schedule",
        # never "do not apply when asked" — an explicit `curator apply` is
        # exactly the asking.
        appliers = wiring.appliers or {
            key: ProposalApplier(engine) for key, engine in engines.items()
        }
        return [await applier.run_once() for applier in appliers.values()]
    finally:
        await wiring.aclose()


def _curator_run(args: argparse.Namespace) -> None:
    reports = asyncio.run(_run_curator(args.vaults))
    if args.json:
        print(json.dumps([report.model_dump() for report in reports], indent=2))
        return
    if not reports:
        print("No vaults to curate. Create one first (`palaia serve`, then the wizard).")
        return
    for report in reports:
        print(report.summary())


def _curator_apply(args: argparse.Namespace) -> None:
    reports = asyncio.run(_run_curator_apply(args.vaults))
    if args.json:
        print(json.dumps([report.model_dump() for report in reports], indent=2))
        return
    for report in reports:
        print(report.summary())


def _curator_token(name: str) -> None:
    """Mint a token bound to the curator profile, with every vault's scopes.

    The curator needs read *and* write on every vault it curates — the
    narrowing that makes it safe is its profile's tool surface (SPEC-206 rule
    2), not a thinner scope set.
    """
    store = TokenStore()
    scopes = [
        scope
        for key in sorted(VaultRegistry().names())
        for scope in (vault_scope(key, "read"), vault_scope(key, "write"))
    ]
    try:
        created = store.create(name, CURATOR_PROFILE_PATH, scopes)
    except TokenError as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"Created curator token {created.info.id!r} (profile={CURATOR_PROFILE_PATH!r}).")
    print("Copy it now — it will not be shown again, and put it in the environment:")
    print(f"  export {TOKEN_ENV}={created.token}")


async def _run_doctor(
    vault_keys: Sequence[str], *, fix: bool
) -> tuple[HubReport, list[RepairOutcome]]:
    """One doctor pass, plus the safe repairs when ``--fix`` asked for them.

    The diagnosis runs *before* the repairs on purpose: the operator gets to
    see what was wrong, not only what changed. ``--fix`` then reports what
    it did and says to re-run — which is also the only honest way to show
    the result, since a repair can reveal a second finding underneath.
    """
    doctor = HubDoctor(default_checks())
    async with open_doctor_context(vault_keys=vault_keys) as context:
        report = await doctor.run(context)
        repairs = await doctor.repair(context) if fix else []
    return report, repairs


def _doctor(args: argparse.Namespace) -> None:
    report, repairs = asyncio.run(_run_doctor(args.vaults, fix=args.fix))
    if args.json:
        payload: dict[str, object] = dict(report.as_dict())
        if args.fix:
            payload["repairs"] = [outcome.as_dict() for outcome in repairs]
        print(json.dumps(payload, indent=2))
    else:
        print(render_report(report), end="")
        if args.fix:
            print()
            print(render_repairs(repairs), end="")
    if report.status == "error":
        # Exit 1 only for findings that actually break something, so this
        # command is usable as a health gate in a script without a warning
        # about a pending embed backlog failing the whole deployment.
        raise SystemExit(1)


async def _open_engine_and_index(
    vault_root: str, vault_name: str, *, dry_run: bool
) -> tuple[VaultEngine, VaultIndex | None]:
    """Open the destination engine and, for a real (non-dry-run) import, its
    index too — so imported notes actually reach the SPEC-104 embed backlog
    (SPEC-210 deliverable #2) instead of only ever being written to files.

    ``dry_run`` skips the index entirely: nothing is written, so there is
    nothing to index either, and a dry run must never create a
    ``.palaia/index.db`` as a side effect.
    """
    engine = VaultEngine(Path(vault_root), name=vault_name, bus=EventBus())
    await engine.open()
    if dry_run:
        return engine, None
    index = VaultIndex(engine)
    await index.open()
    return engine, index


async def _index_status_line(index: VaultIndex | None) -> str | None:
    """The embed-progress summary for a just-finished import, or ``None``
    for a dry run (which never opened an index at all)."""
    if index is None:
        return None
    _, summary = embed_progress(index.status().embeds)
    await index.close()
    return (
        f"{summary} (the hub's own background worker for this vault will "
        f"finish draining the backlog the next time it opens this index)."
    )


async def _run_import(
    source_name: str,
    source_path: str,
    vault_root: str,
    vault_name: str,
    *,
    dry_run: bool,
    options: ImportOptions,
) -> tuple[ImportReport, str | None]:
    """Load ``source_path`` (a folder, a .zip, or one file that is a whole
    export, like an Evernote .enex) and import it through the same
    :class:`ImportService` the MCP tools and the dashboard use."""
    path = Path(source_path)
    if source_name == "v2":
        path = v2_source.find_store_root(path)
    wants = None if source_name == IMPORT_AUTO else LoaderFilter(get_import_source(source_name))
    with tempfile.TemporaryDirectory(prefix="palaia-import-") as workdir:
        work = Path(workdir)
        load = await asyncio.to_thread(_load_import_input, path, wants, work / "unpacked")
        engine, index = await _open_engine_and_index(vault_root, vault_name, dry_run=dry_run)

        async def engine_for(_name: str) -> VaultEngine:
            return engine

        service = ImportService(engine_for, limits=CLI_LIMITS)
        try:
            # The mapped notes wait on disk, not in memory: a 2 GB Evernote
            # export or 50,000 notes import with bounded memory (issue #760, #782).
            spill = work / "mapped"
            spill.mkdir()
            report = await service.run(
                load,
                source=source_name,
                vault=engine.name,
                options=options,
                origin=str(path),
                dry_run=dry_run,
                workdir=spill,
            )
        except BaseException:
            if index is not None:
                await index.close()
            raise
    return report, await _index_status_line(index)


def _load_import_input(path: Path, wants: LoaderFilter | None, unpacked: Path) -> LoadResult:
    """The import's files, checked and left on disk: each is read when the
    source reads it, so no folder or zip is held in memory whole (issue
    #926). A zip is unpacked into ``unpacked`` first, under the same rules
    as a dashboard upload, so an ENEX export in it may be as large as on its
    own (issue #925). The folder must not change while the import runs."""
    if path.is_file() and zipfile.is_zipfile(path):
        unpacked.mkdir(parents=True)
        untimed: list[str] = []
        skipped = extract_zip(path, unpacked, limits=CLI_LIMITS, wants=wants, untimed=untimed)
        load = items_from_directory(unpacked, limits=CLI_LIMITS, lazy=True)
        load.skipped.extend(skipped)
        load.skipped.sort(key=lambda item: path_sort_key(item.source_path))
        if untimed:
            # An entry without a time of its own has none, not its unpacking time.
            no_time = set(untimed)
            load.items = [
                dataclasses.replace(item, mtime=None) if item.path in no_time else item
                for item in load.items
            ]
    elif path.is_file():
        load = items_from_file(path, limits=CLI_LIMITS, wants=wants)
    else:
        load = items_from_directory(path, limits=CLI_LIMITS, wants=wants, lazy=True)
    if wants is not None:
        wants.add_left_out(load)
    return load


def _print_report(report: ImportReport, index_status_line: str | None, *, as_json: bool) -> None:
    if as_json:
        payload = report.to_json()
        if index_status_line is not None:
            payload["index_status"] = index_status_line
        print(json.dumps(payload, indent=2))
    else:
        print(report.summary())
        if index_status_line is not None:
            print(index_status_line)


def _import_options(args: argparse.Namespace) -> ImportOptions:
    extra: dict[str, str] = {}
    for raw in args.options:
        key, sep, value = raw.partition("=")
        if not sep or not key.strip():
            raise ImportOptionError(f"--option {raw!r} is not KEY=VALUE")
        extra[key.strip()] = value
    return ImportOptions(exported_at=args.exported_at, destination=args.destination, extra=extra)


def _import(args: argparse.Namespace) -> None:
    # SPEC-702: asked before anything is written, for a memory of this hub.
    memory = None if args.dry_run else consolidation_cli.hub_memory_for(args.vault, palaia_home())
    store = ConsolidationStore(palaia_home() / CONSOLIDATION_DB) if memory else None
    answer: str | None = None
    if memory is not None and store is not None:
        try:
            answer = consolidation_cli.ask_import_answer(
                store, memory, args.consolidate, interactive=sys.stdin.isatty()
            )
        except consolidation_cli.ConsolidationCliError as exc:
            store.close()
            print(f"palaia: import: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
    try:
        options = _import_options(args)
        report, index_status_line = asyncio.run(
            _run_import(
                args.import_source,
                args.path,
                args.vault,
                args.vault_name,
                dry_run=args.dry_run,
                options=options,
            )
        )
    except _IMPORT_INPUT_ERRORS as exc:
        # Unknown/ambiguous/undetected source, a cap, a missing folder: the
        # message says what to do; no traceback for a user's input mistake
        # (same one-line boundary as `main`, issue #396).
        print(f"palaia: import: {exc}", file=sys.stderr)
        if store is not None:
            store.close()
        raise SystemExit(1) from exc
    _print_report(report, index_status_line, as_json=args.json)
    if memory is not None and store is not None:
        if consolidation_cli.record_import(store, memory, answer) and not args.json:
            print(
                f"The palaia server tidies {memory!r} up within a minute; its dashboard "
                "shows the result under Memories > Consolidation."
            )
        store.close()


def _consolidate(args: argparse.Namespace) -> None:
    """``palaia consolidate <memory>`` (SPEC-702)."""
    registry = VaultRegistry()
    if args.memory not in registry.names():
        print(f"palaia: consolidate: there is no memory {args.memory!r}", file=sys.stderr)
        raise SystemExit(1)
    store = ConsolidationStore(registry.home / CONSOLIDATION_DB)
    try:
        if args.mode is not None:
            settings = consolidation_cli.set_mode(store, args.memory, args.mode)
            print(f"Consolidation of {args.memory!r} is now {settings.mode}.")
        elif args.runs:
            runs = store.runs(args.memory, limit=20)
            if not runs:
                print(f"{args.memory!r} has no consolidation runs yet.")
            for run in runs:
                print(consolidation_cli.run_line(run))
        elif args.undo is not None:
            print(asyncio.run(_consolidate_undo(registry, store, args.memory, args.undo)))
        else:
            consolidation_cli.request_run(store, args.memory)
            print(
                f"The palaia server tidies {args.memory!r} up within a minute; "
                f"`palaia consolidate {args.memory} --runs` shows the result."
            )
    except (
        consolidation_cli.ConsolidationCliError,
        ConsolidationRefused,
        UndoRefused,
        UnknownRun,
    ) as exc:
        print(f"palaia: consolidate: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        store.close()


async def _consolidate_undo(
    registry: VaultRegistry, store: ConsolidationStore, memory: str, run_id: str
) -> str:
    run = store.run(run_id)
    if run is None or run.vault != memory:
        raise UnknownRun(f"{memory!r} has no consolidation run {run_id!r}.")
    latest = store.runs(memory, limit=1)
    if latest and latest[0].state == "running":
        raise ConsolidationRefused(
            f"a consolidation run of {memory!r} is running. Fix: undo once it has finished."
        )

    def no_model(_settings: object) -> Any:
        raise ConsolidationRefused("undo runs no model")

    service = ConsolidationService(
        store,
        registry.get,
        vault_names=registry.names,
        runner_for=no_model,
        model_info=lambda _settings: (False, ""),
    )
    undone = await service.undo_run(run_id)
    return f"Undid run {run_id} of {memory!r}: {undone.summary}."


class ImportOptionError(ValueError):
    """A malformed ``--option`` argument."""


_IMPORT_INPUT_ERRORS: tuple[type[Exception], ...] = (
    ImportOptionError,
    *IMPORT_INPUT_ERRORS,
    FileNotFoundError,
    NotADirectoryError,
)


def _update_compose(channel: str | None, file_path: str) -> None:
    """``palaia update`` (SPEC-501 deliverable #4). Never restarts palaia
    itself — a container cannot portably do that to itself, and this
    command may well be run from inside one. It only edits the compose
    file's pinned tag (when ``--channel`` is given) and prints the one line
    the operator runs next.
    """
    path = Path(file_path)
    if not path.exists():
        print(
            f"palaia: no compose file at {path} — pass --file to point at yours.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if channel is not None:
        text = path.read_text(encoding="utf-8")
        new_text, outcome = rewrite_compose_channel(text, channel)
        others = other_references(new_text, channel)
        if others:
            # Issue #1049: retagging the file would report success while a
            # variable or a digest still picks the image compose starts.
            print(
                f"palaia: {path} names {', '.join(others)}, so a variable or a digest decides "
                f"which palaia image runs; nothing was changed. Fix: set every palaia image "
                f"line to {DEFAULT_IMAGE}:{channel} by hand, then run "
                f"`{_compose_update_command(channel)}` next to it.",
                file=sys.stderr,
            )
            raise SystemExit(1)
        if outcome == "changed":
            # Synced, and never cut off by a power cut midway (issue #840):
            # `docker compose up` reads this file the next time.
            replace_file_bytes(path, new_text.encode("utf-8"))
            print(f"Set the image channel to {channel!r} in {path}.")
        elif outcome == "already":
            print(f"{path} is already on the {channel!r} channel.")
        else:
            # Issue #371: this used to be reported as "already on the
            # channel" while the file was left exactly as it was.
            print(
                f"palaia: {path} has no `image: {DEFAULT_IMAGE}:<tag>` line, so nothing "
                f"was changed. Fix: if your compose file pins the hub image under another "
                f"name (a mirror registry, a custom build), set its tag to {channel!r} by "
                f"hand, then run `docker compose pull && docker compose up -d` next to it.",
                file=sys.stderr,
            )
            raise SystemExit(1)
    # The end of the line the dashboard shows a compose install (#822); the
    # tag it sets first is this command's --channel.
    print("Next, run this in the folder with your compose file. It downloads the new")
    print("version and restarts palaia with it; your data stays:")
    # With a channel, the line first checks that compose resolves the
    # palaia images to it (issue #1049).
    print(f"  {_compose_update_command(channel)}")


def _compose_update_command(channel: str | None) -> str:
    """The line ``palaia update`` prints for compose: on Windows the
    PowerShell form, which has no ``awk`` and works without ``&&``."""
    if channel is None:
        return COMPOSE_UPDATE_POWERSHELL if _on_windows() else COMPOSE_UPDATE_LINE
    if _on_windows():
        return compose_update_powershell(channel)
    return compose_update_line(channel)


def _on_windows() -> bool:
    return os.name == "nt"


def _backup(out: str | None) -> Path:
    """``palaia backup`` (issue #317): the dashboard's archive, written locally.

    Streams :func:`palaia_hub.backup.iter_archive_bytes` — the exact bytes
    ``GET /api/backup`` would serve — into ``out`` (default: a timestamped
    ``palaia-backup-*.tar.gz`` in the current directory), via a ``.part``
    sibling that is renamed into place only once the archive is complete, so
    a killed run never leaves a truncated file under the real name, and is
    synced to disk before this says it was written (issue #840). Mode
    ``0600``: this file can act as the hub.
    """
    home = palaia_home()
    try:
        # SPEC-705: encrypted from the moment a backup password is set.
        plan = ArchivePlan(home)
    except BackupError as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    target = Path(out) if out else Path.cwd() / plan.filename()
    # A file the person named is theirs to replace; a timestamped name never
    # replaces an earlier backup from the same second (#984).
    named = out is not None and not target.is_dir()
    if target.is_dir():
        target = target / plan.filename()
    target.parent.mkdir(parents=True, exist_ok=True)
    target, written = write_archive_file(home, target, mode=0o600, plan=plan, overwrite=named)
    if plan.encrypted:
        print(
            f"Wrote {target} ({written} bytes), encrypted with your backup password. "
            "Only that password opens it: `palaia restore`, or the age tool."
        )
    else:
        print(
            f"Wrote {target} ({written} bytes). This file can act as your hub — anyone who "
            "has it can read everything in it, so store it like a password."
        )
    return target


def _ask_new_backup_password() -> str:
    print(
        "Choose a backup password. Every backup from now on is encrypted with it, and "
        "nothing can open those backups without it, palaia included: if you lose it, "
        "they cannot be restored. Write it down somewhere safe."
    )
    password = getpass.getpass("New backup password: ")
    confirm = getpass.getpass("Repeat it: ")
    if password != confirm:
        print("palaia: the two passwords do not match.", file=sys.stderr)
        raise SystemExit(1)
    return password


def _backup_password_command(args: argparse.Namespace) -> None:
    """``palaia backup-password`` (SPEC-705): set, change or replace the
    backup password on the host, for a hub whose dashboard has no sign-in."""
    home = palaia_home()
    if args.status:
        state = backup_crypto.status(home)
        print("A backup password is set." if state["set"] else "No backup password is set.")
        return
    try:
        if args.change:
            current = getpass.getpass("Current backup password: ")
            backup_crypto.change_password(home, current, _ask_new_backup_password())
            print("Backup password changed. Backups written before keep needing the old one.")
        elif args.forgot:
            backup_crypto.replace_password(home, _ask_new_backup_password())
            print(
                "New backup password set. It protects new backups only; backups written "
                "before still need the old password."
            )
        else:
            if backup_crypto.password_is_set(home):
                raise backup_crypto.BackupPasswordAlreadySetError(
                    "A backup password is already set. Use --change, or --forgot if it is lost."
                )
            backup_crypto.set_password(home, _ask_new_backup_password())
            print("Backup password set. Every backup from now on is encrypted with it.")
    except (backup_crypto.BackupPasswordError, backup_crypto.BackupKeyFileError) as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _restore_command(args: argparse.Namespace) -> None:
    """``palaia restore`` (SPEC-705): unpack a backup, decrypting it first
    when it is encrypted. Nothing is written before the password is
    accepted."""
    archive = Path(args.archive)

    def _password() -> str:
        if args.password_stdin:
            return sys.stdin.readline().rstrip("\r\n")
        return getpass.getpass("Backup password: ")

    try:
        report = restore_archive(archive, Path(args.into), password=_password, replace=args.replace)
    except (RestoreError, backup_crypto.BackupPasswordError) as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    kind = "encrypted backup" if report.encrypted else "backup"
    print(f"Restored the {kind} {archive.name} into {report.into} ({report.members} entries).")


def _backup_command(args: argparse.Namespace) -> None:
    """``palaia backup`` — to a file here, or to a configured target.

    Without ``--target``/``--all-targets`` this is exactly what it has
    always been (issue #317): one archive, written where ``--out`` says.
    With them it runs the destinations from ``backup.targets`` in
    ``config.yaml`` (issue #297) — the same code path, and the same events,
    the dashboard's run action uses, so a hub whose dashboard has no
    sign-in has the full feature too.
    """
    if not (args.list_targets or args.all_targets or args.targets):
        # The plain path, untouched — and deliberately reached without
        # loading config.yaml, which `load_config` would *create* from the
        # template if it were missing. Taking a backup must not write into
        # the home it is about to archive.
        _backup(args.out)
        return
    if args.out is not None:
        raise ConfigError(
            "backup: --out writes one archive to a path you name, --target writes to a "
            "destination configured in config.yaml. Fix: pass one or the other."
        )
    settings = load_config().backup
    targets = build_backup_targets(settings)
    if args.list_targets:
        _backup_list_targets(targets, interval_hours=settings.interval_hours)
        return
    _backup_to_targets(targets, requested=args.targets, run_all=args.all_targets)


def _backup_list_targets(
    targets: Mapping[str, BackupTarget], *, interval_hours: float | None
) -> None:
    if not targets:
        print(
            "No backup destinations are configured. Add them under `backup.targets` in "
            f"{config_file_path()} — see that file's own comments for the shape."
        )
        return
    # Issue #438: what the running hub last did, read from its status file.
    # Reading it writes nothing — this command must not touch the home.
    ledger = BackupLedger(palaia_home(), targets)
    for target in targets.values():
        described = target.describe()
        keep = described.get("keep_last")
        retention = "keeps every archive" if keep is None else f"keeps the newest {keep}"
        print(f"{target.name}  {target.kind}  {target.destination}  ({retention})")
        last = ledger.last_run(target.name)
        if last is not None:
            when = _utc_stamp(last.finished_at)
            outcome = f"wrote {last.artifact}" if last.ok else f"FAILED: {last.reason}"
            print(f"    last run by the hub ({last.trigger}), {when}: {outcome}")
    if interval_hours is None:
        print(
            "Not scheduled: the running hub writes these only when asked. Set "
            f"`backup.interval_hours` in {config_file_path()} to have it write them by itself."
        )
    else:
        print(
            f"Scheduled: the running hub writes to every one of these every {interval_hours:g} h."
        )


def _utc_stamp(epoch_seconds: float) -> str:
    return datetime.fromtimestamp(epoch_seconds, UTC).strftime("%Y-%m-%d %H:%M UTC")


def _backup_to_targets(
    targets: Mapping[str, BackupTarget], *, requested: Sequence[str], run_all: bool
) -> None:
    """Run the named targets (or all of them), reporting each outcome.

    Every requested target is attempted even after one fails — a hub with a
    local disk and an unmounted share should still get the local copy — and
    the command exits non-zero if any of them did not complete, so a cron
    entry or a systemd timer wrapping this notices.
    """
    if run_all and not targets:
        raise ConfigError(
            "backup --all-targets: no backup destinations are configured. Fix: add them "
            f"under `backup.targets` in {config_file_path()}, or use --out."
        )
    selected = list(targets) if run_all else list(dict.fromkeys(requested))
    unknown = [name for name in selected if name not in targets]
    if unknown:
        known = ", ".join(sorted(targets)) or "none are configured"
        raise ConfigError(
            f"backup: no destination named {unknown[0]!r} (configured: {known}). Fix: add "
            f"it under `backup.targets` in {config_file_path()}, or correct the name."
        )
    home = palaia_home()
    failed = 0
    for name in selected:
        try:
            run = run_target(targets[name], home)
        except BackupTargetError as exc:
            failed += 1
            print(f"palaia: {exc}", file=sys.stderr)
            continue
        pruned = f", deleted {len(run.pruned)} older" if run.pruned else ""
        print(
            f"Wrote {run.destination}/{run.artifact} ({run.bytes_written} bytes{pruned}). "
            "This file can act as your hub — anyone who has it can read everything in it, "
            "so keep that destination as private as a password."
        )
    if failed:
        raise SystemExit(1)


#: Caller-facing failures every subcommand can hit while opening its
#: stores: a config.yaml that does not validate, a gateway shape the config
#: cannot resolve, a vault named on the command line that is not registered,
#: a backup destination that could not be written (issue #297).
_USER_FACING_ERRORS = (
    ConfigError,
    GatewaySettingsError,
    VaultConfigError,
    VaultNotFoundError,
    BackupTargetError,
)


def main(argv: Sequence[str] | None = None) -> None:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        _dispatch(args)
    except _USER_FACING_ERRORS as exc:
        print(f"palaia: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def _dispatch(args: argparse.Namespace) -> None:
    if args.command == "serve":
        serve(host=args.host, port=args.port)
    elif args.command == "supervisor":
        from .supervisor.server import run_supervisor

        run_supervisor()
    elif args.command == "token":
        if args.token_command == "create":
            _token_create(args.name, args.profile, args.scopes)
        elif args.token_command == "list":
            _token_list()
        elif args.token_command == "revoke":
            _token_revoke(args.token_id)
    elif args.command == "oauth":
        if args.oauth_command == "set-password":
            _oauth_set_password(args.username)
        elif args.oauth_command == "machine-client":
            _oauth_machine_client(args.name, args.profile, args.scopes)
        elif args.oauth_command == "clients":
            _oauth_clients()
        elif args.oauth_command == "gc":
            _oauth_gc()
    elif args.command == "curator":
        if args.curator_command == "run":
            _curator_run(args)
        elif args.curator_command == "apply":
            _curator_apply(args)
        elif args.curator_command == "token":
            _curator_token(args.name)
    elif args.command == "doctor":
        _doctor(args)
    elif args.command == "import":
        _import(args)
    elif args.command == "consolidate":
        _consolidate(args)
    elif args.command == "update":
        _update_compose(args.channel, args.file)
    elif args.command == "backup":
        _backup_command(args)
    elif args.command == "backup-password":
        _backup_password_command(args)
    elif args.command == "restore":
        _restore_command(args)


if __name__ == "__main__":
    main()
