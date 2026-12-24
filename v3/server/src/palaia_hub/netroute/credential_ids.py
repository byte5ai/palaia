"""Which stored route credential belongs to which address (SPEC-709
"Consistency", issue #1271).

The ids are kept in a file of their own next to ``config.yaml``, never in
it: rc23 refuses a ``network:`` section with fields it does not know, and
palaia then does not start at all. It ignores this file.

An entry is found by the address its credentials belong to (proxy address
and user name, exit node), not by "the latest": a change that moves both
writes the entries of the old and the new address first, then
``config.yaml`` in one step. Whichever address a process end leaves there
has its own credentials here. Settings without an entry (from before rc24,
changed by an earlier version, or edited by hand) are pinned to the stored
credentials at the next start.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from pathlib import Path

from pydantic import TypeAdapter

from ..state import fs as state_fs
from ..state.errors import StateError
from .settings import CREDENTIAL_ID_NAMES, NetworkSettings

logger = logging.getLogger(__name__)

FILENAME = "network-credentials.json"
_WHAT = "the ids of the route credentials"

#: ``{address: {field: id}}``.
Entries = dict[str, dict[str, str]]
_ENTRIES: TypeAdapter[Entries] = TypeAdapter(Entries)


def address_of(settings: NetworkSettings) -> str:
    """The address the route credentials of ``settings`` belong to, hashed."""
    address = [settings.proxy_url, settings.proxy_username, settings.tailscale_exit_node]
    return hashlib.sha256(json.dumps(address).encode("ascii")).hexdigest()


def entry_of(settings: NetworkSettings) -> Entries:
    """The entry for ``settings``; empty when it names no credential."""
    ids = {name: value for name in CREDENTIAL_ID_NAMES if (value := getattr(settings, name))}
    return {address_of(settings): ids} if ids else {}


class CredentialIdFile:
    """The file; a missing or damaged one is as good as no entry."""

    def __init__(self, home: Path) -> None:
        self.path = home / FILENAME
        # What a process end left of a write that did not reach its name.
        state_fs.sweep_staged(self.path)

    def load(self) -> Entries:
        try:
            raw = state_fs.read_bytes(self.path, _WHAT)
            return {} if raw is None else _ENTRIES.validate_json(raw)
        except (StateError, OSError, ValueError):
            logger.exception("cannot read %s; the stored route credentials are used", self.path)
            return {}

    def save(self, entries: Mapping[str, Mapping[str, str]]) -> None:
        """Replace the file's entries in one step (no write without a change)."""
        wanted = {address: dict(ids) for address, ids in entries.items()}
        if wanted == self.load():
            return
        data = json.dumps(wanted, indent=1, sort_keys=True).encode("ascii")
        state_fs.write_file(self.path, data, what=_WHAT)

    def adopt(self, settings: NetworkSettings) -> NetworkSettings:
        """``settings`` with the ids kept for their address. Without an entry
        they keep their own: rc24 test builds wrote them to ``config.yaml``."""
        entry = self.load().get(address_of(settings))
        if entry is None:
            return settings
        ids = {name: entry.get(name) for name in CREDENTIAL_ID_NAMES}
        try:
            return NetworkSettings.model_validate({**settings.model_dump(), **ids})
        except ValueError:
            logger.warning("%s holds an invalid id; it is not used", self.path)
            return settings


__all__ = ["FILENAME", "CredentialIdFile", "address_of", "entry_of"]
