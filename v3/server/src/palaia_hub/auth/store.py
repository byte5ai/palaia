"""The token store: named per-client tokens, hashed at rest.

Persisted as ``tokens.yaml`` under the hub's home directory (same directory
as ``config.yaml`` and the vault registry's ``vaults.yaml`` — see
:mod:`palaia_hub.config` / :mod:`palaia_hub.vault.registry`), written with
the same atomic-write primitive the vault engine uses
(:func:`palaia_hub.vault.atomic.atomic_write_text`) so a crash mid-write
never leaves a half-written store. Only the argon2id hash of each token's
secret half is ever written to that file — never the plaintext, never a
reversible encoding of it.

**Token shape**: ``plt_<id>.<secret>``. ``id`` is a public, non-secret
identifier — like a username, or a Stripe/GitHub API key's visible prefix —
used only to look up *which* record's hash to check; it carries no
authentication weight itself. ``secret`` is the actual credential: 32 bytes
of ``secrets.token_urlsafe`` entropy, never stored anywhere except as its
argon2id hash. Splitting the two avoids the alternative (argon2-verifying
the presented token against every stored hash to find a match), which would
make each request's cost scale with the number of issued tokens; looking
the id up first keeps verification O(1) regardless of how many tokens
exist, with the *secret* half still checked by argon2's constant-time
compare (:mod:`palaia_hub.auth.hashing`) — the only half that needs it.

**Last use** (issue #570): when each token last verified is kept in a second
file, ``tokens_last_used.json``, next to ``tokens.yaml`` — so the dashboard
still says "Connected — last request 2 min ago" after a restart instead of
"waiting" for an app that worked before. It is written on a token's first use
in a process and then at most once every :data:`LAST_USED_FLUSH_SECONDS` per
token, never on every request, and ``tokens.yaml`` (which the CLI also writes)
keeps its format and is never touched by a verify. The file holds only public
token ids and timestamps; losing or corrupting it only loses those times.

**Verification cost** (issue #608): an argon2 verify takes a noticeable
fraction of a second, and every bearer token presented on the public MCP
surface reaches :meth:`TokenStore.averify`. So that work never runs on the
event loop: it goes to a small process-wide pool of :data:`HASH_WORKERS`
threads, which bounds how much of the machine invalid tokens can occupy. A
string that is not shaped like a palaia token is refused without argon2 at
all — the shape is public, so skipping the work reveals nothing — while a
well-formed token with an unknown id still pays the dummy verify that makes
"no such id" cost the same as "wrong secret". A token that verified is
remembered in memory by its SHA-256 digest for :data:`VERIFIED_TTL_SECONDS`,
so a connected client is not queued behind a flood of bad tokens; revocation,
rotation and outside changes to ``tokens.yaml`` are checked on every request
regardless, and nothing of the cache is ever written to disk.

**Short-lived tokens** (SPEC-701): the hub mints one token per background
model session (the curator, later consolidation) with
:meth:`TokenStore.issue_ephemeral` and drops it with
:meth:`TokenStore.revoke_ephemeral` when the session ends. Such a token has
the same ``plt_<id>.<secret>`` shape and the same profile and scope binding
as any other, but it lives in this process's memory only: never in
``tokens.yaml``, never listed, never counted as a client connecting, and
gone at its expiry, its revocation or a restart. Its secret is 256 random
bits, so the check is a constant-time compare of SHA-256 digests rather
than argon2 (the slow hash protects low-entropy secrets at rest; this one
is neither low-entropy nor at rest).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import secrets
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from ..config import palaia_home
from ..profile_generations import Generation, read_generation, read_status
from ..security.files import harden_directory, harden_file
from ..vault.atomic import atomic_write_text
from .hashing import hash_secret, spend_constant_time_miss, verify_secret
from .models import CreatedToken, TokenInfo, TokenRecord
from .scopes import HUB_ADMIN_SCOPE

logger = logging.getLogger("palaia_hub.auth.store")

TOKENS_FILE = "tokens.yaml"
LAST_USED_FILE = "tokens_last_used.json"
TOKEN_PREFIX = "plt"

#: How stale the persisted last-use time of a token may get while it is in
#: use: a busy client writes the file once per this many seconds, not once
#: per request. The in-memory time the dashboard reads is always exact; only
#: the time remembered across a restart can be this much behind.
LAST_USED_FLUSH_SECONDS = 300

#: How many argon2 verifies run at once, process-wide (module docstring,
#: "Verification cost"). Small on purpose: each one is CPU- and
#: memory-heavy, and a hub serves a handful of clients, not a crowd.
HASH_WORKERS = 2

#: How long a token that verified is remembered, so its next requests skip
#: argon2. Revocation and rotation still apply on every request.
VERIFIED_TTL_SECONDS = 300.0

#: At most this many verified tokens are remembered; the oldest goes first.
VERIFIED_CACHE_MAX = 1024

_hash_pool = ThreadPoolExecutor(max_workers=HASH_WORKERS, thread_name_prefix="palaia-token-hash")


async def _off_loop(fn: Callable[..., Any], *args: Any) -> Any:
    """Run an argon2 call on the bounded hash pool, not on the event loop."""
    return await asyncio.get_running_loop().run_in_executor(_hash_pool, fn, *args)


def _cache_key(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


# vault:<key>:read|write, plus the hub-level families' own scope shapes
# (stash:read|write, directory:read|write, messenger:read|send) — the only
# scope strings store.create() accepts. Found during SPEC-407: this regex
# still only matched the per-vault shape after SPEC-402/403/cli.py's own
# `_profile_scopes` had already grown the hub-level families, which meant a
# plt_ token could never be minted with a stash/directory/messenger scope
# through the real `POST /api/auth/tokens` surface at all — the OAuth side
# of that same ceiling was fixed for `_profile_scopes` (see its docstring),
# but this plt_-token-side twin of it was missed. Kept as its own narrow,
# self-contained check rather than importing `palaia_hub.auth.scopes`'s
# action lists: the auth package must not depend on the gateway package
# (see the module docstring of palaia_hub.gateway.vault_protocol for the
# mirror-image rule), and this file only needs the scope *shape*, not the
# per-action mapping that lives there.
# Issue #439, the same miss once more: `telegram:read|send` (issue #411) was
# in `_profile_scopes` and `palaia_hub.auth.scopes` but not here, so no
# plt_ token could carry it and the dashboard's default token for a
# `telegram: true` profile was refused outright.
# SPEC-703: `hub:admin`, the permission to manage palaia over MCP. Accepted
# here only so a token *can* carry it; nothing in this store ever adds it on
# its own (see `set_hub_admin` and `palaia_hub.auth.scopes.HUB_ADMIN_SCOPE`).
_SCOPE_RE = re.compile(
    r"^(?:vault:[a-z0-9_-]+:(?:read|write)|stash:(?:read|write)"
    r"|directory:(?:read|write)|messenger:(?:read|send)|telegram:(?:read|send)"
    r"|hub:admin)$"
)

_TOKEN_RE = re.compile(rf"^{TOKEN_PREFIX}_([A-Za-z0-9_-]{{8,}})\.([A-Za-z0-9_-]{{16,}})$")

_HEADER = (
    "# palaia client tokens — argon2id hashes only. Never edit the 'hash'\n"
    "# field by hand; use `palaia token create/revoke` or the REST API.\n"
)


class TokenError(RuntimeError):
    """Raised for a caller-facing token-store failure (bad scope, no such id)."""


@dataclass(frozen=True, slots=True)
class _EphemeralToken:
    """A short-lived, memory-only token (module docstring)."""

    record: TokenRecord
    digest: bytes
    expires: float

    def expired(self) -> bool:
        return time.monotonic() >= self.expires


class TokenRevokedError(TokenError):
    """Raised when a change is asked of a token that is already revoked."""


def _new_token_id() -> str:
    """A fresh public token id that never starts with ``-``.

    ``secrets.token_urlsafe`` draws from ``[A-Za-z0-9_-]``, so one id in 64
    used to begin with a dash — and ``palaia token revoke <id>`` then
    read the id as an unknown option and refused to run. Redrawing keeps the
    id's length and alphabet unchanged; only its first character loses one
    of its 64 values.
    """
    while True:
        token_id = secrets.token_urlsafe(9)
        if not token_id.startswith("-"):
            return token_id


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _validate_scopes(scopes: Sequence[str]) -> list[str]:
    bad = [s for s in scopes if not _SCOPE_RE.match(s)]
    if bad:
        raise TokenError(
            f"invalid scope(s) {bad!r}. Fix: use 'vault:<key>:read'/'vault:<key>:write' "
            "for a vault, 'stash:read'/'stash:write' for the stash, "
            "'directory:read'/'directory:write' for the session directory, "
            "'messenger:read'/'messenger:send' for the messenger, or "
            "'telegram:read'/'telegram:send' for the Telegram connector, or "
            "'hub:admin' to let the connection manage palaia — see "
            "palaia_hub.auth.scopes."
        )
    return list(scopes)


def _parse_token(token: str) -> tuple[str, str] | None:
    match = _TOKEN_RE.match(token)
    if match is None:
        return None
    return match.group(1), match.group(2)


class TokenStore:
    """Create, list, revoke, and verify named per-client tokens.

    Args:
        home: directory holding ``tokens.yaml``. Defaults to the hub's data
            directory (``PALAIA_HOME`` or the platform data dir) so a
            `palaia token ...` CLI invocation and the running hub agree
            on where tokens live without extra wiring — mirrors
            :class:`palaia_hub.vault.registry.VaultRegistry`.
    """

    def __init__(self, home: Path | None = None) -> None:
        self.home = Path(home).expanduser() if home is not None else palaia_home()
        self._records: dict[str, TokenRecord] = {}
        # token_id -> ISO timestamp of its last successful verify(), seeded
        # from LAST_USED_FILE so it survives a restart (module docstring).
        self._last_used: dict[str, str] = self._read_last_used()
        # Tokens that verified in *this* process, for ``is_first_use``.
        self._seen: set[str] = set()
        # token_id -> monotonic time its last-use time was last written.
        self._flushed_at: dict[str, float] = {}
        # sha256(token) -> (token_id, stored hash, monotonic expiry) of a token
        # that verified recently (module docstring, "Verification cost").
        self._verified: OrderedDict[bytes, tuple[str, str, float]] = OrderedDict()
        #: SPEC-201's ``client.connected`` hook point: called with
        #: ``(record, is_first_use)`` after every *successful* verify(),
        #: ``is_first_use`` true exactly once per token per process
        #: lifetime, whether or not a last-use time was remembered from an
        #: earlier one. ``None`` (the default) keeps this store's behavior
        #: identical to before this hook existed. Wired by
        #: :func:`palaia_hub.app.create_app` onto the hub's event bus —
        #: this module stays free of any dependency on it (see this file's
        #: own module docstring on why the auth package is self-contained).
        self.on_verified: Callable[[TokenRecord, bool], None] | None = None
        #: ``(inode, mtime_ns, size)`` of ``tokens.yaml`` as this store last
        #: read or wrote it; ``None`` when there was no file. The CLI
        #: (``palaia token create|revoke``) writes the same file from
        #: another process, so every read path compares this against the
        #: file first and reloads on a change — otherwise a token revoked on
        #: the host kept working in the running hub until its restart, and
        #: the hub's next save silently dropped the CLI's change.
        self._disk_state: tuple[int, int, int] | None = None
        #: token_id -> short-lived token (module docstring, "Short-lived
        #: tokens"). Memory only.
        self._ephemeral: dict[str, _EphemeralToken] = {}
        #: SPEC-705: the current generation of a profile path, set by the
        #: hub to its gateway's. Unset (the CLI), a new token takes the
        #: generation from the record on disk.
        self.generation_of: Callable[[str], Generation | None] | None = None
        #: #988: what the generation record says of a path — ``current``,
        #: ``ended``, ``none`` (never a profile) or ``locked`` (damaged).
        #: Set by the hub; a store without it (the CLI) reads the record.
        self.history_of: Callable[[str], str] | None = None
        self._records = self._read()
        self._disk_state = self._stat()

    @property
    def store_path(self) -> Path:
        """Path to ``tokens.yaml``."""
        return self.home / TOKENS_FILE

    @property
    def last_used_path(self) -> Path:
        """Path to ``tokens_last_used.json`` (module docstring, "Last use")."""
        return self.home / LAST_USED_FILE

    # ------------------------------------------------------------- persistence

    def _stat(self) -> tuple[int, int, int] | None:
        try:
            st = self.store_path.stat()
        except FileNotFoundError:
            return None
        return (st.st_ino, st.st_mtime_ns, st.st_size)

    def _refresh(self) -> None:
        """Reload ``tokens.yaml`` if another process changed it.

        A file that no longer parses keeps the last good records rather than
        failing every request; the next successful change reloads cleanly.
        """
        state = self._stat()
        if state == self._disk_state:
            return
        try:
            records = self._read()
        except (TokenError, OSError, ValueError) as exc:
            logger.warning("tokens.yaml changed but could not be reloaded: %s", exc)
            return
        self._records = records
        self._disk_state = state
        logger.info("reloaded tokens.yaml after an outside change (%d tokens)", len(records))

    def _read(self) -> dict[str, TokenRecord]:
        records: dict[str, TokenRecord] = {}
        path = self.store_path
        if not path.exists():
            return records
        try:
            raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise TokenError(
                f"{path}: could not parse YAML ({exc}). Fix: correct the syntax, or "
                f"delete the file to start with no tokens (every client will need a "
                f"new one)."
            ) from exc
        if not raw:
            return records
        if not isinstance(raw, Mapping) or not isinstance(raw.get("tokens"), list):
            raise TokenError(
                f"{path}: expected a 'tokens:' list of records. Fix: correct the "
                f"file, or delete it to start over."
            )
        for item in raw["tokens"]:
            record = TokenRecord.model_validate(item)
            records[record.id] = record
        return records

    def _read_last_used(self) -> dict[str, str]:
        """The remembered last-use times; empty when there are none or the
        file cannot be read — it only ever costs those times, never a token."""
        try:
            raw: Any = json.loads(self.last_used_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            logger.warning(
                "%s could not be read, starting without last-use times: %s", LAST_USED_FILE, exc
            )
            return {}
        if not isinstance(raw, Mapping):
            return {}
        return {str(k): str(v) for k, v in raw.items() if isinstance(v, str)}

    def _save_last_used(self) -> None:
        """Write the last-use times. A failure is logged, never raised: a
        verify must not fail because a timestamp could not be written."""
        try:
            self.home.mkdir(parents=True, exist_ok=True)
            known = {k: v for k, v in self._last_used.items() if k in self._records}
            atomic_write_text(
                self.last_used_path, json.dumps(known, indent=2, sort_keys=True) + "\n"
            )
            harden_file(self.last_used_path)
        except OSError as exc:
            logger.warning("could not write %s: %s", LAST_USED_FILE, exc)

    def _save(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        payload = {"tokens": [r.model_dump(mode="json") for r in self._records.values()]}
        text = _HEADER + yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
        atomic_write_text(self.store_path, text)
        # SPEC-502: one shared rule for every persisted file, rather than a
        # literal mode repeated per store.
        harden_file(self.store_path)
        harden_directory(self.home)
        self._disk_state = self._stat()

    # ----------------------------------------------------------------- queries

    def list_tokens(self) -> list[TokenInfo]:
        """Every token, in creation order — never includes a hash or secret.

        Named ``list_tokens`` rather than ``list`` at the Python level for
        the same reason :meth:`palaia_hub.gateway.vault_protocol.VaultService.
        list_notes` is: a method literally named ``list`` would shadow the
        builtin for every subsequent ``list[...]`` annotation in this class
        body.
        """
        self._refresh()
        return [
            TokenInfo.from_record(r, last_used_at=self._last_used.get(r.id))
            for r in self._records.values()
        ]

    def get(self, token_id: str) -> TokenInfo:
        self._refresh()
        record = self._records.get(token_id)
        if record is None:
            raise TokenError(
                f"no token with id {token_id!r}. Fix: check the id with list_tokens()."
            )
        return TokenInfo.from_record(record, last_used_at=self._last_used.get(token_id))

    # ------------------------------------------------------------- mutations

    def create(self, name: str, profile: str, scopes: Sequence[str]) -> CreatedToken:
        """Issue a new token bound to ``profile`` with ``scopes``.

        Returns the plaintext exactly once, alongside the stored (hash-free)
        info — the caller (REST handler, CLI command) must show it to the
        operator immediately; it cannot be recovered afterward.
        """
        if not name:
            raise TokenError("token name must not be empty. Fix: pass a descriptive --name.")
        if not profile:
            raise TokenError(
                "the token's tool set must not be empty. Fix: pass --profile <tool set path>."
            )
        validated_scopes = _validate_scopes(scopes)
        self._refresh()

        token_id = _new_token_id()
        secret = secrets.token_urlsafe(32)
        record = TokenRecord(
            id=token_id,
            name=name,
            profile=profile,
            scopes=validated_scopes,
            hash=hash_secret(secret),
            created_at=_now(),
            generation=self._generation_id(profile),
            standalone=self._history(profile) == "none",
        )
        self._records[token_id] = record
        self._save()
        logger.info("created token %r (id=%s, tool set=%s)", name, token_id, profile)
        return CreatedToken(
            info=TokenInfo.from_record(record), token=f"{TOKEN_PREFIX}_{token_id}.{secret}"
        )

    def revoke(self, token_id: str) -> TokenInfo:
        """Revoke a token. Idempotent: revoking an already-revoked token is a no-op."""
        self._refresh()
        record = self._records.get(token_id)
        if record is None:
            raise TokenError(
                f"no token with id {token_id!r}. Fix: check the id with list_tokens()."
            )
        if record.is_revoked:
            return TokenInfo.from_record(record)
        updated = record.model_copy(update={"revoked_at": _now()})
        self._records[token_id] = updated
        self._save()
        logger.info("revoked token %r (id=%s)", updated.name, token_id)
        return TokenInfo.from_record(updated)

    def _generation_id(self, profile: str) -> str | None:
        """The generation a token for ``profile`` issued now belongs to."""
        lookup = self.generation_of
        generation = lookup(profile) if lookup is not None else read_generation(self.home, profile)
        return generation.id if generation is not None else None

    def _history(self, profile: str) -> str:
        """What the generation record says of ``profile`` (see ``history_of``)."""
        if self.history_of is not None:
            return self.history_of(profile)
        return read_status(self.home, profile)

    def issued_to_ended(self, record: TokenRecord) -> bool:
        """Whether ``record`` belongs to no current connection (SPEC-705, #988).

        A key that names the generation it was issued to counts while that
        is its profile's current one. A key without one, from before
        generations, counts only while its profile's legacy generation is
        current; for a path with no generation it counts only if the path
        never was a profile (a stand-alone key from before the mark) — not
        once that profile ended, and not while the record is damaged. A key
        marked stand-alone at creation counts on the hub-wide mounts always.
        Always false where no generations are known (a store the hub did
        not wire, as in the CLI).
        """
        lookup = self.generation_of
        if lookup is None or record.standalone:
            return False
        generation = lookup(record.profile)
        if record.generation is not None:
            return generation is None or not generation.admits(record.generation)
        if generation is not None:
            return not generation.admits(None)
        return self._history(record.profile) != "none"

    def revoke_profile(self, profile: str) -> list[str]:
        """Revoke every token bound to ``profile``, short-lived ones included.

        SPEC-705: the profile was deleted. A profile created later under the
        same path is a new connection; nothing issued for this one may reach
        it. Returns the ids revoked.
        """
        self._refresh()
        revoked = [
            r.id for r in self._records.values() if r.profile == profile and not r.is_revoked
        ]
        for token_id in revoked:
            self.revoke(token_id)
        for token_id, entry in list(self._ephemeral.items()):
            if entry.record.profile == profile:
                self.revoke_ephemeral(token_id)
                revoked.append(token_id)
        return revoked

    # ------------------------------------------------------- short-lived tokens

    def issue_ephemeral(
        self, name: str, profile: str, scopes: Sequence[str], ttl_seconds: float
    ) -> tuple[str, str]:
        """Mint a memory-only token for one background session.

        Returns ``(token_id, token)``. The token verifies like any other
        until ``ttl_seconds`` pass or :meth:`revoke_ephemeral` drops it,
        whichever comes first; nothing about it is ever written to disk.
        """
        if not name:
            raise TokenError("token name must not be empty.")
        if not profile:
            raise TokenError("the token's tool set must not be empty.")
        if ttl_seconds <= 0:
            raise TokenError("a short-lived token needs a positive lifetime.")
        validated_scopes = _validate_scopes(scopes)
        self._drop_expired_ephemeral()
        self._refresh()
        token_id = _new_token_id()
        while token_id in self._records or token_id in self._ephemeral:
            token_id = _new_token_id()
        secret = secrets.token_urlsafe(32)
        record = TokenRecord(
            id=token_id,
            name=name,
            profile=profile,
            scopes=validated_scopes,
            # Not an argon2 hash and never persisted: a marker that cannot
            # verify against anything if it ever reached the argon2 path.
            hash="ephemeral",
            created_at=_now(),
            generation=self._generation_id(profile),
        )
        self._ephemeral[token_id] = _EphemeralToken(
            record=record,
            digest=hashlib.sha256(secret.encode("utf-8")).digest(),
            expires=time.monotonic() + ttl_seconds,
        )
        return token_id, f"{TOKEN_PREFIX}_{token_id}.{secret}"

    def revoke_ephemeral(self, token_id: str) -> None:
        """Drop a short-lived token now. Unknown or already gone is a no-op."""
        self._ephemeral.pop(token_id, None)

    def is_ephemeral(self, token_id: str) -> bool:
        """Is ``token_id`` a live short-lived token of this process?"""
        entry = self._ephemeral.get(token_id)
        return entry is not None and not entry.expired()

    def ephemeral_name(self, token_id: str) -> str | None:
        """The name a live short-lived token was minted with, for attribution."""
        entry = self._ephemeral.get(token_id)
        if entry is None or entry.expired():
            return None
        return entry.record.name

    def verify_ephemeral(self, token: str) -> TokenRecord | None:
        """The record of ``token`` if it is a live short-lived token, else ``None``.

        For a door only a background session may use (the consolidation
        profile, SPEC-702): a persisted client token is refused here even
        when it is valid, and nothing of the persisted path runs — no file
        read, no argon2, no last-use bookkeeping.
        """
        parsed = _parse_token(token)
        if parsed is None:
            return None
        token_id, secret = parsed
        return self._verify_ephemeral(token_id, secret)

    def _drop_expired_ephemeral(self) -> None:
        for token_id in [k for k, v in self._ephemeral.items() if v.expired()]:
            del self._ephemeral[token_id]

    def _verify_ephemeral(self, token_id: str, secret: str) -> TokenRecord | None:
        """The record of a live short-lived token whose secret matches."""
        entry = self._ephemeral.get(token_id)
        if entry is None:
            return None
        if entry.expired():
            del self._ephemeral[token_id]
            return None
        presented = hashlib.sha256(secret.encode("utf-8")).digest()
        if not secrets.compare_digest(presented, entry.digest):
            return None
        return entry.record

    def set_hub_admin(self, token_id: str, allowed: bool) -> TokenInfo:
        """Give token ``token_id`` the ``hub:admin`` scope, or take it away.

        SPEC-703: the dashboard's Clients screen (and the admin tool that
        mirrors it) is where the owner decides, per connection, whether it
        may manage palaia. Every other scope stays as it was. A revoked token
        cannot be changed — it no longer works either way. Takes effect on
        the token's next request: :meth:`averify` reads the record afresh.
        """
        self._refresh()
        record = self._records.get(token_id)
        if record is None:
            raise TokenError(
                f"no token with id {token_id!r}. Fix: check the id with list_tokens()."
            )
        if record.is_revoked:
            raise TokenRevokedError(
                f"token {token_id!r} is revoked. Fix: create a new token for that app."
            )
        scopes = [scope for scope in record.scopes if scope != HUB_ADMIN_SCOPE]
        if allowed:
            scopes.append(HUB_ADMIN_SCOPE)
        if scopes == record.scopes:
            return TokenInfo.from_record(record, last_used_at=self._last_used.get(token_id))
        updated = record.model_copy(update={"scopes": scopes})
        self._records[token_id] = updated
        self._save()
        logger.info(
            "%s managing palaia for token %r (id=%s)",
            "allowed" if allowed else "took back",
            updated.name,
            token_id,
        )
        return TokenInfo.from_record(updated, last_used_at=self._last_used.get(token_id))

    # ------------------------------------------------------------- verification

    def verify(self, token: str) -> TokenRecord | None:
        """Verify a presented token; return its record if valid and live.

        ``None`` covers every rejection reason alike (malformed, unknown id,
        wrong secret, revoked) — the caller turns that into the same 401
        either way, never distinguishing *why* a token failed to a client.

        Synchronous, with argon2 on the calling thread: for the CLI and
        tests. The hub's request path uses :meth:`averify`.
        """
        parsed = _parse_token(token)
        if parsed is None:
            return None
        token_id, secret = parsed
        if token_id in self._ephemeral:
            # Never the persisted path, never the last-use bookkeeping or the
            # `client.connected` hook: a background session is not a client.
            return self._verify_ephemeral(token_id, secret)
        self._refresh()
        record = self._records.get(token_id)
        if record is None:
            spend_constant_time_miss()
            return None
        if not verify_secret(secret, record.hash) or record.is_revoked:
            return None
        return self._accept(token_id, record)

    async def averify(self, token: str) -> TokenRecord | None:
        """:meth:`verify` for the event loop (module docstring, "Verification cost").

        The argon2 work runs on the bounded hash pool; everything else —
        reading the records, the last-use bookkeeping and the
        ``client.connected`` hook — stays on the loop, so none of this
        store's state is touched from another thread.
        """
        parsed = _parse_token(token)
        if parsed is None:
            return None
        token_id, secret = parsed
        if token_id in self._ephemeral:
            return self._verify_ephemeral(token_id, secret)
        self._refresh()
        record = self._records.get(token_id)
        if record is None:
            await _off_loop(spend_constant_time_miss)
            return None
        key = _cache_key(token)
        if not self._recently_verified(key, token_id, record.hash):
            if not await _off_loop(verify_secret, secret, record.hash):
                return None
        # The await may have let a revoke, a rotation or an outside change in.
        self._refresh()
        current = self._records.get(token_id)
        if current is None or current.hash != record.hash or current.is_revoked:
            self._verified.pop(key, None)
            return None
        self._remember_verified(key, token_id, current.hash)
        return self._accept(token_id, current)

    def _recently_verified(self, key: bytes, token_id: str, stored_hash: str) -> bool:
        entry = self._verified.get(key)
        if entry is None:
            return False
        cached_id, cached_hash, expires = entry
        if cached_id != token_id or cached_hash != stored_hash or expires <= time.monotonic():
            del self._verified[key]
            return False
        return True

    def _remember_verified(self, key: bytes, token_id: str, stored_hash: str) -> None:
        self._verified[key] = (token_id, stored_hash, time.monotonic() + VERIFIED_TTL_SECONDS)
        self._verified.move_to_end(key)
        while len(self._verified) > VERIFIED_CACHE_MAX:
            self._verified.popitem(last=False)

    def _accept(self, token_id: str, record: TokenRecord) -> TokenRecord:
        """Bookkeeping for a token that verified: last use and the hook."""
        is_first_use = token_id not in self._seen
        self._seen.add(token_id)
        self._last_used[token_id] = _now()
        now = time.monotonic()
        flushed = self._flushed_at.get(token_id)
        if flushed is None or now - flushed >= LAST_USED_FLUSH_SECONDS:
            self._flushed_at[token_id] = now
            self._save_last_used()
        if self.on_verified is not None:
            try:
                self.on_verified(record, is_first_use)
            except Exception:  # noqa: BLE001 - a hook must not break verification
                logger.exception("client.connected hook failed", extra={"token_id": token_id})
        return record


__all__ = [
    "HASH_WORKERS",
    "LAST_USED_FILE",
    "TOKEN_PREFIX",
    "VERIFIED_TTL_SECONDS",
    "CreatedToken",
    "TokenError",
    "TokenRevokedError",
    "TokenStore",
]
