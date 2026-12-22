"""Which external servers are set up with which stored secret (issue #1269).

One answer for every caller that must not remove a secret a server still
reads: tidying up the secrets an add-on's settings change left behind
(:class:`palaia_hub.market.install.InstallService`, #1092 and #1174) and
``DELETE /api/secrets/<name>?only_unused=true`` (:func:`palaia_hub.app.
_secret_users`).

A server is set up with a secret where the running hub has it (the upstream
registry, the gateway) *and* where the saved ``config.yaml`` has it: a
change applied in memory whose save failed leaves the file naming a secret
the memory no longer does, and the next start reads the file. A file that
cannot be read may name any secret, so the answer is then "unknown".

Fastmcp-free, like :mod:`palaia_hub.upstream.models`.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from pathlib import Path

import yaml

from .models import UpstreamConfig

logger = logging.getLogger("palaia_hub.upstream.references")


def server_secret_users(
    config_path: Path,
    upstreams: Iterable[UpstreamConfig],
    *,
    key: str | None = None,
) -> dict[str, set[str]] | None:
    """Each secret name a server is set up with, mapped to those servers'
    keys: from ``upstreams`` (what the running hub has) and from the saved
    ``config.yaml`` at ``config_path``. Only the server ``key``'s, or with
    ``None`` every server's.

    ``None`` when the file exists but cannot be read or parsed: then any
    name may be in it, and no caller may treat a secret as unused. A missing
    file names nothing."""
    users: dict[str, set[str]] = {}

    def add(name: str, server: str) -> None:
        users.setdefault(name, set()).add(server)

    for upstream in upstreams:
        if key is not None and upstream.key != key:
            continue
        if upstream.auth is not None:
            add(upstream.auth.secret_name, upstream.key)
        for name in upstream.env_secrets.values():
            add(name, upstream.key)
    try:
        saved = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        servers = (saved.get("gateway") or {}).get("upstreams") or []
        for server in servers:
            if not isinstance(server, dict) or (key is not None and server.get("key") != key):
                continue
            server_key = str(server.get("key") or "?")
            auth = server.get("auth")
            if isinstance(auth, dict) and isinstance(auth.get("secret_name"), str):
                add(auth["secret_name"], server_key)
            env_secrets = server.get("env_secrets")
            if isinstance(env_secrets, dict):
                for name in env_secrets.values():
                    if isinstance(name, str):
                        add(name, server_key)
    except FileNotFoundError:
        pass
    except Exception:  # noqa: BLE001 - unreadable: every name may be in it
        logger.exception("could not read the saved server configuration")
        return None
    return users


__all__ = ["server_secret_users"]
