"""Per-vault **git push** (issue #438): a vault's notes into a git repository
the owner names, for example a private GitHub repository.

Every vault is already a git repository (:mod:`palaia_hub.vault.gitlayer`).
Pushing it somewhere else is a copy of the notes off this machine, with their
full history. It is the one backup destination that is *not* the full
archive: a vault holds notes only, and no hub secret has ever lived in one
(``docs/backup-restore.md`` §5.1). So, unlike a backup folder, it may go to a
third-party host.

**Configured in the dashboard, not in ``config.yaml``.** The push needs a
credential, and credentials live in the encrypted secret store
(:mod:`palaia_hub.upstream.secrets`), never in plain text. What is not
secret (repository URL, branch, user name, how the last push went) is kept
in ``vault-remotes.json`` in the hub home, next to the other stores. Both
travel inside the full archive like everything else there.

**The vault repository itself is never reconfigured.** The push goes to the
URL directly (``git push <url> HEAD:refs/heads/<branch>``); no ``git remote``
is added, so nothing changes for a user who also opens the vault in
Obsidian and its git plugin.

**The token never reaches argv, a log or a response.** It is handed to the
one ``git push`` process through ``GIT_CONFIG_COUNT``/``GIT_CONFIG_KEY_n``
environment variables as an ``Authorization`` header scoped to the
repository's own host, so a redirect to another host never carries it. Any
text git prints is scrubbed of the token (and its encoded form) before it is
logged, published or returned.

**HTTPS only.** The hub image has no SSH client, and an ``http://`` URL would
send the token in clear text. Both are refused when the push is configured,
as is a URL with a user name or password in it: the credential goes in the
token field, where it is stored encrypted.

**Never forced.** When the remote branch has commits this vault does not
have, the push is rejected and the reason says so. A backup that silently
overwrote someone's repository would be the opposite of a backup.
"""

from __future__ import annotations

import base64
import dataclasses
import json
import logging
import os
import re
import sqlite3
import subprocess
import threading
import time
from collections.abc import Callable, Collection, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .events.schema import HubEventHook
from .i18n import define_messages
from .netroute.transport import RouteUnavailable, git_route_env
from .security.files import FILE_MODE, enforce_private_mode
from .startup import BACKUPS_PAGE, report_problem
from .state import StateError, StateFile
from .upstream.secrets import LEGACY_PUSH_PREFIX, SecretStore, SecretStoreError

logger = logging.getLogger("palaia_hub.vault_remote")

#: Start-up problems, put into words in the dashboard's language (issue 718).
_T = define_messages(
    "vault_remote",
    {
        "en": {
            "settings_unusable": "{error}",
            "secret_held": (
                "The secret {name!r} is named by an external server or bot and was also the "
                "access token of vault {vault!r}'s git push. palaia uses it for neither until "
                "you decide. Fix: open Backups and say what it is."
            ),
        },
        "de": {
            "settings_unusable": (
                "palaia kann die Push-Einstellungen der Gedächtnisse nicht nutzen und pusht "
                "nichts, bis das behoben ist. Die Meldung (auf Englisch): {error}"
            ),
            "secret_held": (
                "Das Geheimnis {name!r} nennt ein externer Server oder Bot, und es war auch der "
                "Zugangstoken für den Git-Push des Gedächtnisses {vault!r}. palaia nutzt es für "
                "keins von beiden, bis du entscheidest. Lösung: öffne Backups und sag, wofür "
                "es ist."
            ),
        },
        "es": {
            "settings_unusable": (
                "palaia no puede usar los ajustes de push de las memorias y no hace push de "
                "nada hasta que se arregle. El mensaje (en inglés): {error}"
            ),
            "secret_held": (
                "El secreto {name!r} lo nombra un servidor externo o un bot, y también era el "
                "token de acceso del push de git de la memoria {vault!r}. palaia no lo usa para "
                "ninguna de las dos cosas hasta que decidas. Solución: abre Copias de "
                "seguridad y di para qué es."
            ),
        },
        "fr": {
            "settings_unusable": (
                "palaia ne peut pas utiliser les réglages de push des mémoires et ne pousse "
                "rien tant que ce n'est pas réglé. Le message (en anglais) : {error}"
            ),
            "secret_held": (
                "Le secret {name!r} est nommé par un serveur externe ou un bot, et c'était "
                "aussi le jeton d'accès du push git de la mémoire {vault!r}. palaia ne "
                "l'utilise pour aucun des deux tant que tu n'as pas décidé. Solution : ouvre "
                "Sauvegardes et indique à quoi il sert."
            ),
        },
        "it": {
            "settings_unusable": (
                "palaia non può usare le impostazioni di push delle memorie e non fa push di "
                "nulla finché non è risolto. Il messaggio (in inglese): {error}"
            ),
            "secret_held": (
                "Il segreto {name!r} è indicato da un server esterno o da un bot, ed era anche "
                "il token di accesso del push git della memoria {vault!r}. palaia non lo usa "
                "per nessuno dei due finché non decidi. Soluzione: apri Backup e indica a cosa "
                "serve."
            ),
        },
    },
)

#: The non-secret half of every configured push, in the hub home.
REMOTES_FILENAME = "vault-remotes.json"
#: rc15 and rc16 kept the token for vault ``<key>`` as the secret
#: ``vault-remote.<key>``; tokens now live in their own table of the secret
#: store, under an id ``vault-remotes.json`` names with the target (#986, #987).
SECRET_PREFIX = LEGACY_PUSH_PREFIX
#: The layout of ``vault-remotes.json``.
_VERSION = 2
#: The user name sent with the token when the owner gives none. GitHub
#: accepts any user name with a personal access token; this is the one its
#: own documentation uses for tokens.
DEFAULT_USERNAME = "x-access-token"
DEFAULT_BRANCH = "main"
#: One push must not hold a worker thread forever on a hung network.
PUSH_TIMEOUT_SECONDS = 300.0
#: How much of git's own error text a failure reason keeps.
_REASON_LIMIT = 600

PUSHED_EVENT = "backup.vault_remote.pushed"
FAILED_EVENT = "backup.vault_remote.failed"

_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@+-]{0,99}$")


class VaultRemoteError(RuntimeError):
    """A push could not be configured or carried out. Never contains a token."""


class VaultRemoteBusyError(VaultRemoteError):
    """This vault is already being pushed (by the schedule or an earlier click)."""


@dataclasses.dataclass(frozen=True, slots=True)
class PushRecord:
    """How one push went — what the dashboard shows and the status file keeps."""

    ok: bool
    trigger: str
    finished_at: float
    #: The commit that was pushed (the vault's HEAD), on success.
    commit: str | None = None
    #: Plain-language reason, on failure. Scrubbed of every credential.
    reason: str | None = None

    def to_json(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_json(cls, raw: object) -> PushRecord | None:
        if not isinstance(raw, Mapping):
            return None
        try:
            return cls(
                ok=bool(raw["ok"]),
                trigger=str(raw["trigger"]),
                finished_at=float(raw["finished_at"]),
                commit=None if raw.get("commit") is None else str(raw["commit"]),
                reason=None if raw.get("reason") is None else str(raw["reason"]),
            )
        except (KeyError, TypeError, ValueError):
            return None


@dataclasses.dataclass(frozen=True, slots=True)
class VaultRemote:
    """Where one vault is pushed to. The token is not part of it."""

    vault: str
    url: str
    branch: str = DEFAULT_BRANCH
    username: str = DEFAULT_USERNAME
    #: The id of its access token in the secret store's push-token table.
    token_id: str | None = None


@dataclasses.dataclass
class _Saved:
    """``vault-remotes.json`` as read and written."""

    remotes: dict[str, VaultRemote] = dataclasses.field(default_factory=dict)
    last: dict[str, PushRecord] = dataclasses.field(default_factory=dict)
    #: rc15 secrets that may be a push token or a connector's key (#986).
    held: list[str] = dataclasses.field(default_factory=list)
    #: rc15 secrets the owner said belong to a connector.
    released: list[str] = dataclasses.field(default_factory=list)


def _parse(data: bytes) -> _Saved:
    """``vault-remotes.json``; :class:`ValueError` for anything palaia did not write."""
    raw = json.loads(data.decode("utf-8"))
    if not isinstance(raw, Mapping) or not isinstance(raw.get("vaults"), Mapping):
        raise ValueError("it is not an object with a 'vaults' object")
    if raw.get("version", 1) not in (1, _VERSION):
        raise ValueError(f"unknown version {raw.get('version')!r}")
    saved = _Saved()
    for vault, entry in raw["vaults"].items():
        if not isinstance(entry, Mapping) or not isinstance(entry.get("url"), str):
            raise ValueError(f"the push of vault {vault!r} has no URL")
        token = entry.get("token")
        if token is not None and not (isinstance(token, str) and token.isalnum()):
            raise ValueError(f"the push of vault {vault!r} names no valid token")
        try:
            remote = VaultRemote(
                vault=str(vault),
                url=validate_url(entry["url"]),
                branch=validate_branch(str(entry.get("branch") or DEFAULT_BRANCH)),
                username=validate_username(str(entry.get("username") or DEFAULT_USERNAME)),
                token_id=token,
            )
        except VaultRemoteError as exc:
            raise ValueError(f"the push of vault {vault!r} is not valid ({exc})") from exc
        saved.remotes[remote.vault] = remote
        record = PushRecord.from_json(entry.get("last_push"))
        if record is not None:
            saved.last[remote.vault] = record
    for key in ("held", "released"):
        names = raw.get(key, [])
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise ValueError(f"its {key!r} list is not a list of names")
        setattr(saved, key, list(names))
    return saved


def _dump(saved: _Saved) -> bytes:
    payload = {
        "version": _VERSION,
        "vaults": {
            name: {
                "url": remote.url,
                "branch": remote.branch,
                "username": remote.username,
                "token": remote.token_id,
                "last_push": None if name not in saved.last else saved.last[name].to_json(),
            }
            for name, remote in sorted(saved.remotes.items())
        },
        "held": sorted(saved.held),
        "released": sorted(saved.released),
    }
    return (json.dumps(payload, indent=2) + "\n").encode("utf-8")


def secret_name(vault: str) -> str:
    """The secret-store name holding the token for ``vault``."""
    return f"{SECRET_PREFIX}{vault}"


def validate_url(url: str) -> str:
    """Accept an ``https://host/path`` repository URL and nothing else."""
    value = url.strip()
    try:
        parts = urlsplit(value)
        # Both parse the authority on access, and raise for one Python
        # cannot read (a bracket left open, a port that is no number).
        hostname = parts.hostname
        parts.port  # noqa: B018 - read for its check
    except ValueError:
        # Never the parser's own message: it quotes the authority as typed —
        # a token pasted in front of an international '@' ('＠') included —
        # and from here it would reach the event stream and the server log.
        # `from None`: not even as the exception's context.
        raise VaultRemoteError(
            "the repository URL is not a web address palaia can read. Fix: copy the "
            "repository's HTTPS address again, e.g. https://github.com/you/notes.git, "
            "and put the access token in the token field."
        ) from None
    if parts.scheme != "https":
        raise VaultRemoteError(
            "the repository URL must start with https://. palaia pushes over HTTPS "
            "only: plain http would send the token unencrypted, and the hub has no SSH "
            "client. Fix: use the repository's HTTPS address, e.g. "
            "https://github.com/you/notes.git."
        )
    if not hostname:
        raise VaultRemoteError("the repository URL has no host name.")
    if parts.username or parts.password or "@" in parts.netloc:
        raise VaultRemoteError(
            "the repository URL contains a user name or password. Fix: remove it from the "
            "URL and put the access token in the token field, where it is stored encrypted."
        )
    if parts.query or parts.fragment:
        raise VaultRemoteError(
            "the repository URL has a query or fragment. Fix: use the plain repository address."
        )
    if parts.path in ("", "/"):
        raise VaultRemoteError(
            "the repository URL names a host but no repository. Fix: add the "
            "repository path, e.g. https://github.com/you/notes.git."
        )
    return value


def validate_branch(branch: str) -> str:
    value = branch.strip()
    if (
        not _BRANCH_RE.match(value)
        or ".." in value
        or value.endswith((".lock", "/", "."))
        or "//" in value
    ):
        raise VaultRemoteError(
            "the branch name is not usable. Fix: use letters, digits and "
            "'.', '_', '-' or '/', for example 'main'."
        )
    return value


def validate_username(username: str) -> str:
    value = username.strip()
    if not _USERNAME_RE.match(value):
        raise VaultRemoteError(
            "the user name is not usable. Fix: leave it empty (for GitHub) or use "
            "the account name your git host expects with a token."
        )
    return value


def _credential_env(
    remote: VaultRemote, token: str, extra: list[tuple[str, str]] | None = None
) -> dict[str, str]:
    """The environment that carries the token into one ``git push``.

    ``http.<scheme>://<host>/.extraHeader`` applies the header only to URLs
    on the repository's own host, so a redirect elsewhere never sees it.
    ``credential.helper`` is emptied so a helper configured on the machine
    can neither prompt nor store anything. ``extra`` are further config
    entries (the hub's network route), passed the same way.
    """
    parts = urlsplit(remote.url)
    basic = base64.b64encode(f"{remote.username}:{token}".encode()).decode("ascii")
    entries = [
        (f"http.{parts.scheme}://{parts.netloc}/.extraHeader", f"Authorization: Basic {basic}"),
        ("credential.helper", ""),
        *(extra or []),
    ]
    env = {"GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": str(len(entries))}
    for index, (key, value) in enumerate(entries):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    return env


def _scrub(text: str, remote: VaultRemote, token: str, also: Collection[str] = ()) -> str:
    """Remove every form of the credential (and the secrets in ``also``) from
    text git printed, and git's ``hint:`` lines, which only repeat advice
    for a person at a terminal."""
    basic = base64.b64encode(f"{remote.username}:{token}".encode()).decode("ascii")
    for secret in (basic, token, *also):
        if secret:
            text = text.replace(secret, "***")
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("hint:")]
    return " ".join(" ".join(lines).split())


def _explain(stderr: str) -> str:
    """Turn git's rejection into the reason an owner can act on."""
    lowered = stderr.lower()
    if (
        "non-fast-forward" in lowered
        or "fetch first" in lowered
        or "[rejected]" in lowered
        or "remote contains work" in lowered
    ):
        return (
            "the repository's branch has commits this vault does not have, so palaia did "
            "not overwrite it. Fix: push into an empty repository or a new branch name."
        )
    if (
        "authentication failed" in lowered
        or "403" in lowered
        or "401" in lowered
        or "could not read username" in lowered
    ):
        return (
            "the repository refused the credentials. Fix: check that the token is valid "
            "and allowed to write to this repository."
        )
    if "not found" in lowered or "404" in lowered:
        return (
            "the repository was not found. Fix: check the URL, and that the token can see "
            "the repository (private repositories answer 'not found' to a token without "
            "access)."
        )
    if "could not resolve host" in lowered or "failed to connect" in lowered:
        return "the repository's host could not be reached from this hub."
    return "git push failed"


class VaultRemotes:
    """Every configured vault push, their tokens, and how each last went.

    Args:
        home: the hub home; ``vault-remotes.json`` lives there.
        secrets: the hub's encrypted secret store — where the tokens go.
        vault_roots: returns the registered vaults as ``{key: root}``. Read
            on every call, so a vault added after start-up can be configured
            without a restart.
        publish: the event hook each push reports on. Failures are never
            silent (issue #297).
    """

    def __init__(
        self,
        home: Path,
        secrets: SecretStore,
        vault_roots: Callable[[], Mapping[str, Path]],
        *,
        publish: HubEventHook | None = None,
        clock: Callable[[], float] = time.time,
        references: Callable[[], Collection[str]] | None = None,
    ) -> None:
        self._path = Path(home) / REMOTES_FILENAME
        self._state: StateFile[_Saved] = StateFile(
            self._path,
            what="the vault push settings",
            parse=_parse,
            dump=_dump,
            default=_Saved,
            fix="Fix: correct the file, or remove it and set the pushes up again in Backups.",
        )
        self._secrets = secrets
        self._vault_roots = vault_roots
        self._publish = publish
        self._clock = clock
        #: The secret names external servers and bots are configured with.
        self._references = references or (lambda: ())
        self._lock = threading.Lock()
        self._pushing: set[str] = set()
        self._saved = _Saved()
        #: Why the settings cannot be used (damaged, unreadable); ``None`` if they can.
        self.problem: str | None = None
        self._load()

    @property
    def _remotes(self) -> dict[str, VaultRemote]:
        return self._saved.remotes

    @property
    def _last(self) -> dict[str, PushRecord]:
        return self._saved.last

    # ------------------------------------------------------------- reading

    def get(self, vault: str) -> VaultRemote | None:
        with self._lock:
            return self._remotes.get(vault)

    def configured(self) -> list[str]:
        with self._lock:
            return sorted(self._remotes)

    def describe(self) -> list[dict[str, Any]]:
        """Every registered vault, with its push if one is configured.

        Never the token — only whether one is stored.
        """
        roots = self._vault_roots()
        with self._lock:
            names = sorted(set(roots) | set(self._remotes))
            listed: list[dict[str, Any]] = []
            for name in names:
                remote = self._remotes.get(name)
                last = self._last.get(name)
                listed.append(
                    {
                        "vault": name,
                        "registered": name in roots,
                        "remote": None
                        if remote is None
                        else {
                            "url": remote.url,
                            "branch": remote.branch,
                            "username": remote.username,
                            "has_token": remote.token_id is not None,
                        },
                        "legacy_secret": (
                            secret_name(name) if secret_name(name) in self._saved.held else None
                        ),
                        "pushing": name in self._pushing,
                        "last_push": None if last is None else last.to_json(),
                    }
                )
        return listed

    # ------------------------------------------------------------- writing

    def configure(
        self,
        vault: str,
        *,
        url: str,
        branch: str | None = None,
        username: str | None = None,
        token: str | None = None,
    ) -> VaultRemote:
        """Set (or change) where ``vault`` is pushed.

        ``token`` may be left out when changing a push that already has one,
        so the owner can edit the URL without re-entering it.
        """
        if vault not in self._vault_roots():
            raise VaultRemoteError("there is no vault with this name on this hub.")
        self._require_usable()
        url = validate_url(url)
        branch = validate_branch(branch or DEFAULT_BRANCH)
        username = validate_username(username or DEFAULT_USERNAME)
        token = (token or "").strip()
        with self._state.lock:
            previous = self._remotes.get(vault)
            if not token and (previous is None or previous.token_id is None):
                raise VaultRemoteError(
                    "an access token is needed to push. Fix: create a token that may write to "
                    "this repository and paste it into the token field."
                )
            # #987: a new token gets a new row; the target names it in the
            # same write that changes the target, so a failure or a stop in
            # between leaves the old target with the old token.
            new_id = self._secrets.put_push_token(vault, token) if token else None
            remote = VaultRemote(
                vault=vault,
                url=url,
                branch=branch,
                username=username,
                token_id=new_id or (previous.token_id if previous is not None else None),
            )
            saved = self._copy()
            saved.remotes[vault] = remote
            if previous is not None and (previous.url, previous.branch) != (url, branch):
                # The last outcome was about another destination.
                saved.last.pop(vault, None)
            try:
                self._publish_saved(saved)
            except BaseException:
                if new_id is not None:
                    self._drop_token(new_id)
                raise
            if new_id is not None and previous is not None and previous.token_id is not None:
                self._drop_token(previous.token_id)
        logger.info("vault %r now pushes to %s (branch %s)", vault, remote.url, remote.branch)
        return remote

    def remove(self, vault: str) -> bool:
        """Stop pushing ``vault``: forget the destination and delete its token."""
        self._require_usable()
        with self._state.lock:
            previous = self._remotes.get(vault)
            saved = self._copy()
            saved.remotes.pop(vault, None)
            saved.last.pop(vault, None)
            self._publish_saved(saved)
            if previous is not None and previous.token_id is not None:
                self._drop_token(previous.token_id)
        return previous is not None

    def decide_legacy_secret(self, vault: str, *, use_for: str) -> None:
        """The owner says what the rc15 secret ``vault-remote.<vault>`` is (#986).

        ``push``: it becomes this vault push's token and leaves the shared
        secrets. ``connector``: it stays an ordinary secret for the external
        server or bot that names it, and the push needs a token of its own.
        """
        name = secret_name(vault)
        self._require_usable()
        if use_for not in ("push", "connector"):
            raise VaultRemoteError("say 'push' or 'connector'.")
        with self._state.lock:
            if name not in self._saved.held:
                raise VaultRemoteError(f"there is no undecided secret {name!r}.")
            saved = self._copy()
            saved.held.remove(name)
            new_id: str | None = None
            if use_for == "push":
                value = self._secrets.get(name, owner_only=True)
                remote = saved.remotes.get(vault)
                if value and remote is not None:
                    new_id = self._secrets.put_push_token(vault, value)
                    saved.remotes[vault] = dataclasses.replace(remote, token_id=new_id)
            else:
                saved.released.append(name)
            try:
                self._publish_saved(saved)
            except BaseException:
                if new_id is not None:
                    self._drop_token(new_id)
                raise
            if use_for == "push":
                self._secrets.delete(name, owner_only=True)
            self._secrets.release(name)

    # ------------------------------------------------------------- state

    def _require_usable(self) -> None:
        if self.problem is not None:
            raise VaultRemoteError(self.problem)

    def _copy(self) -> _Saved:
        return _Saved(
            remotes=dict(self._saved.remotes),
            last=dict(self._saved.last),
            held=list(self._saved.held),
            released=list(self._saved.released),
        )

    def _publish_saved(self, saved: _Saved) -> None:
        """Write ``saved`` (atomically, durably), then take it in memory."""
        try:
            self._state.save(saved)
        except StateError as exc:
            raise VaultRemoteError(str(exc)) from exc
        with self._lock:
            self._saved = saved

    def _drop_token(self, token_id: str) -> None:
        try:
            self._secrets.delete_push_token(token_id)
        except (SecretStoreError, OSError, sqlite3.Error):
            logger.warning("could not delete an unused push token yet; the next start does")

    # ------------------------------------------------------------- pushing

    def push(self, vault: str, *, trigger: str) -> PushRecord:
        """Push ``vault`` once. Blocking — call it from a worker thread.

        Raises :class:`VaultRemoteBusyError` when this vault is already
        being pushed, and :class:`VaultRemoteError` with the reason when the
        push failed (the failure is recorded and published first).
        """
        with self._lock:
            remote = self._remotes.get(vault)
            if remote is None:
                raise VaultRemoteError(f"vault {vault!r} has no git repository to push to.")
            if vault in self._pushing:
                raise VaultRemoteBusyError(
                    f"vault {vault!r} is already being pushed. It will show up here "
                    "when it is done."
                )
            self._pushing.add(vault)
        try:
            try:
                commit = self._push(remote)
            except VaultRemoteError as exc:
                record = PushRecord(
                    ok=False, trigger=trigger, finished_at=self._clock(), reason=str(exc)
                )
                self._finish(vault, record)
                self._emit(
                    FAILED_EVENT,
                    {
                        "vault": vault,
                        "url": remote.url,
                        "branch": remote.branch,
                        "reason": str(exc),
                        "trigger": trigger,
                    },
                )
                raise
            record = PushRecord(ok=True, trigger=trigger, finished_at=self._clock(), commit=commit)
            self._finish(vault, record)
            self._emit(
                PUSHED_EVENT,
                {
                    "vault": vault,
                    "url": remote.url,
                    "branch": remote.branch,
                    "commit": commit,
                    "trigger": trigger,
                },
            )
            return record
        finally:
            with self._lock:
                self._pushing.discard(vault)

    def push_all(self, *, trigger: str) -> dict[str, bool]:
        """Push every configured vault, continuing past a failure.

        Returns ``{vault: ok}``; a vault skipped because it was busy is not
        in it.
        """
        outcome: dict[str, bool] = {}
        for vault in self.configured():
            try:
                self.push(vault, trigger=trigger)
            except VaultRemoteBusyError:
                continue
            except VaultRemoteError as exc:
                logger.warning("vault push of %r failed: %s", vault, exc)
                outcome[vault] = False
                continue
            outcome[vault] = True
        return outcome

    def _push(self, remote: VaultRemote) -> str:
        root = self._vault_roots().get(remote.vault)
        if root is None:
            raise VaultRemoteError(f"vault {remote.vault!r} is no longer registered on this hub.")
        if not (root / ".git").exists():
            raise VaultRemoteError(f"vault {remote.vault!r} has no git history to push yet.")
        token = (
            self._secrets.get_push_token(remote.token_id) if remote.token_id is not None else None
        )
        if not token:
            raise VaultRemoteError(
                f"no access token is stored for vault {remote.vault!r}. Fix: enter one in "
                "the dashboard's Backups screen."
            )
        # The hub's network route (SPEC-709): git gets the route gateway as
        # its proxy, and none of the environment's, unless the push goes direct.
        try:
            base_env, route_config = git_route_env(remote.url, os.environ)
        except RouteUnavailable as exc:
            raise VaultRemoteError(f"vault {remote.vault!r} was not pushed: {exc}.") from exc
        env = {**base_env, **_credential_env(remote, token, route_config)}
        head = self._git(root, ["rev-parse", "HEAD"], env=env, timeout=30.0)
        if head.returncode != 0:
            raise VaultRemoteError(f"vault {remote.vault!r} has no commit to push yet.")
        commit = head.stdout.strip()
        try:
            result = self._git(
                root,
                ["push", "--porcelain", remote.url, f"HEAD:refs/heads/{remote.branch}"],
                env=env,
                timeout=PUSH_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired as exc:
            raise VaultRemoteError(
                f"pushing vault {remote.vault!r} took longer than "
                f"{int(PUSH_TIMEOUT_SECONDS)} seconds and was stopped."
            ) from exc
        if result.returncode != 0:
            route_secrets = [
                secret
                for key, value in route_config
                if key == "http.proxy" and (secret := urlsplit(value).password)
            ]
            detail = _scrub(f"{result.stderr}\n{result.stdout}", remote, token, route_secrets)
            raise VaultRemoteError(f"{_explain(detail)} (git: {detail[:_REASON_LIMIT]})")
        return commit

    @staticmethod
    def _git(
        root: Path, args: list[str], *, env: dict[str, str], timeout: float
    ) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(  # noqa: S603 - fixed argv, no shell
                ["git", "-C", str(root), *args],
                capture_output=True,
                text=True,
                env=env,
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError as exc:
            raise VaultRemoteError("git is not installed on the machine palaia runs on.") from exc

    # ------------------------------------------------------------ bookkeeping

    def _finish(self, vault: str, record: PushRecord) -> None:
        if self.problem is not None:
            return
        with self._state.lock:
            if vault not in self._remotes:
                return
            saved = self._copy()
            saved.last[vault] = record
            try:
                self._publish_saved(saved)
            except VaultRemoteError as exc:
                # The push itself went as recorded; only its note is not kept.
                logger.warning("could not record how the push of %r went: %s", vault, exc)

    def _emit(self, event: str, data: dict[str, Any]) -> None:
        if self._publish is None:
            return
        try:
            self._publish(event, data)
        except Exception:  # noqa: BLE001 - publishing never masks the push's own result
            logger.exception("could not publish %s for vault %r", event, data.get("vault"))

    def _load(self) -> None:
        """Read the settings, then move rc15 push tokens to their own table.

        An rc15 secret ``vault-remote.<vault>`` is held for the owner unless
        the settings, read successfully, say it is not undecided (#1048):
        unreadable settings hold every such name, and a move that did not
        finish holds every one it had not settled yet.
        """
        try:
            with self._state.lock:
                self._state.sweep()
                self._saved = self._state.load()
        except StateError as exc:
            # Damaged or unreadable: nothing is pushed, and nothing written
            # over the file, until it is fixed (SPEC-707). Which old push
            # tokens the owner gave to a connector is unknown: hold them all.
            self.problem = str(exc)
            logger.error("%s", exc)
            report_problem(_T.later("settings_unusable", error=str(exc)))
            self._hold_undecided(None)
            return
        try:
            enforce_private_mode(self._path, FILE_MODE) if self._path.exists() else None
            self._migrate_legacy_tokens()
        except (VaultRemoteError, SecretStoreError, OSError, sqlite3.Error) as exc:
            logger.error("could not move the vault push tokens to their own store yet: %s", exc)
        self._hold_undecided(self._saved)

    def _hold_undecided(self, saved: _Saved | None) -> None:
        """Hold every rc15 push-token name ``saved`` does not settle.

        ``saved`` ``None`` (the settings could not be read) settles none.
        Otherwise a name is settled when the owner gave it to a connector
        (``released``), or no push names its vault, so it never was a push
        token; one the move made a push token is gone from the store.
        """
        held = set(saved.held) if saved is not None else set()
        released = frozenset(saved.released) if saved is not None else frozenset()
        pushed = frozenset(saved.remotes) if saved is not None else frozenset()

        def undecided(name: str) -> bool:
            if not name.startswith(SECRET_PREFIX):
                return False
            if saved is None:
                return True
            return name not in released and name[len(SECRET_PREFIX) :] in pushed

        try:
            names = [info.name for info in self._secrets.names()]
        except (SecretStoreError, sqlite3.Error) as exc:
            # #1091: which old push tokens exist is unknown, so every name
            # the rule above matches stays held, whenever it is read.
            logger.error("could not list the secrets to hold old push tokens: %s", exc)
            self._secrets.hold(held)
            self._secrets.hold_matching(undecided)
            return
        held.update(name for name in names if undecided(name))
        self._secrets.hold(held)

    def _migrate_legacy_tokens(self) -> None:
        """#986: an rc15 ``vault-remote.<vault>`` secret becomes the push's
        token only when nothing else names it; one an external server or bot
        is configured with too stays held until the owner decides; one only
        they name is theirs. Unused push tokens (a stop between storing a
        new one and naming it) are removed. Safe to repeat."""
        with self._state.lock:
            saved = self._copy()
            referenced = set(self._references())
            moved: list[str] = []
            for info in self._secrets.names():
                name = info.name
                if not name.startswith(SECRET_PREFIX) or name in saved.released:
                    continue
                vault = name[len(SECRET_PREFIX) :]
                remote = saved.remotes.get(vault)
                if remote is None or name in saved.held:
                    continue
                if name in referenced:
                    saved.held.append(name)
                    report_problem(
                        _T.later("secret_held", name=name, vault=vault), page=BACKUPS_PAGE
                    )
                    continue
                if remote.token_id is None:
                    value = self._secrets.get(name, owner_only=True)
                    if value:
                        token_id = self._secrets.put_push_token(vault, value)
                        saved.remotes[vault] = dataclasses.replace(remote, token_id=token_id)
                moved.append(name)
            if saved != self._saved:
                self._publish_saved(saved)
            for name in moved:
                # Published first: a stop before this repeats the move only.
                self._secrets.delete(name, owner_only=True)
            named = {r.token_id for r in self._saved.remotes.values() if r.token_id is not None}
            for token_id in self._secrets.push_token_ids():
                if token_id not in named:
                    self._drop_token(token_id)


__all__ = [
    "DEFAULT_BRANCH",
    "DEFAULT_USERNAME",
    "FAILED_EVENT",
    "PUSHED_EVENT",
    "REMOTES_FILENAME",
    "SECRET_PREFIX",
    "PushRecord",
    "VaultRemote",
    "VaultRemoteBusyError",
    "VaultRemoteError",
    "VaultRemotes",
    "secret_name",
    "validate_branch",
    "validate_url",
    "validate_username",
]
