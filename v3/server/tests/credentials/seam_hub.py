"""Test entry point: the real hub, with the credential gateway's test seam.

**For automated end-to-end tests only** (the device program's e2e run,
``v3/device/e2e/realhub_test.go``). It starts the hub exactly as ``palaia
serve`` does — ``PALAIA_HOME``, its ``config.yaml``, the production app —
and hands the gateway a :class:`~palaia_hub.credentials.engine.TestSeam` in
code: bound hosts go to a local fake API, whose CA is trusted next to the
system's.

The seam is not configuration: ``palaia serve`` refuses a ``config.yaml``
that names one, so a test target copied by mistake can never reach a real
hub. This file is not part of the installed package; it runs from a source
checkout only::

    uv run --project v3 python v3/server/tests/credentials/seam_hub.py \\
        --override api.example.test=127.0.0.1:8443 --extra-ca ca.pem

It refuses Cloud and Open mode and any address but loopback.
"""

from __future__ import annotations

import argparse
import asyncio
import ipaddress
import sys
from pathlib import Path

import uvicorn

from palaia_hub.cli import _maybe_oauth_server
from palaia_hub.config import ConfigError, load_config
from palaia_hub.credentials.engine import TestSeam
from palaia_hub.serve import build_production_app


def _seam(argv: list[str] | None) -> TestSeam:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--override",
        action="append",
        default=[],
        metavar="HOST=ADDRESS:PORT",
        help="Connect to ADDRESS:PORT for HOST (TLS and Host still name HOST); repeatable",
    )
    parser.add_argument("--extra-ca", type=Path, help="A CA file trusted next to the system's")
    args = parser.parse_args(argv)
    overrides: dict[str, str] = {}
    for item in args.override:
        host, sep, address = item.partition("=")
        if not sep or not host or not address:
            parser.error(f"--override {item!r} is not HOST=ADDRESS:PORT")
        overrides[host.strip().lower()] = address.strip()
    return TestSeam(host_overrides=overrides, extra_ca_file=args.extra_ca)


async def _serve(seam: TestSeam) -> None:
    config = load_config()
    if config.mode != "locked" or not ipaddress.ip_address(config.host).is_loopback:
        raise SystemExit(
            "seam_hub: the test seam runs only in locked mode on a loopback address; "
            f"this config has mode {config.mode!r} on {config.host!r}."
        )
    print(
        "seam_hub: TEST hub — bound hosts are redirected: "
        + ", ".join(f"{h} -> {a}" for h, a in sorted(seam.host_overrides.items())),
        file=sys.stderr,
        flush=True,
    )
    production = await build_production_app(
        config, oauth_server=_maybe_oauth_server(config), credential_test_seam=seam
    )
    server = uvicorn.Server(
        uvicorn.Config(production.app, host=config.host, port=config.port, log_config=None)
    )
    await server.serve()


def main(argv: list[str] | None = None) -> None:
    seam = _seam(argv)
    try:
        asyncio.run(_serve(seam))
    except ConfigError as exc:
        raise SystemExit(f"seam_hub: configuration error:\n{exc}") from exc


if __name__ == "__main__":
    main()
