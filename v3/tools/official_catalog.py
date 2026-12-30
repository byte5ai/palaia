#!/usr/bin/env python3
"""Check and sign palaia's official add-on catalog (issue #409, SPEC-303).

The catalog is ``v3/server/src/palaia_hub/market/data/starter-index.json``.
Every hub loads that file from palaia's ``main`` branch and accepts it only
with a valid signature from the key whose public half is pinned in
``palaia_hub.market.official``. The private key exists only as the GitHub
Actions secret ``OFFICIAL_CATALOG_SIGNING_KEY``; the ``official-catalog``
job of ``.github/workflows/v3-ci.yml`` runs this script.

Run it with the hub's environment, from ``v3/server``::

    uv run python ../tools/official_catalog.py check --main <main's copy>
    uv run python ../tools/official_catalog.py published
    uv run python ../tools/official_catalog.py sign --key-env OFFICIAL_CATALOG_SIGNING_KEY

``check`` fails unless the catalog verifies against the pinned key, follows
the official catalog's rules (every entry installs an image published under
``ghcr.io/byte5ai/``) and every entry can be read by this hub; with
``--main`` it also fails unless the catalog is newer than ``main``'s copy
whenever its content differs, so ``main`` never moves back in time.

``published`` loads the catalog with every published stable palaia version
(the git tags ``v3.<version>``, which must have been fetched): each one's own
source, in its own locked environment, runs ``catalog_on_published_hub.py``.
It fails when one of them refuses the catalog, or leaves out an add-on whose
``min_hub_version`` does not say so (issue #1363). The catalog needs no
signature yet.

``sign`` stamps ``generated_at`` with the current time, signs the catalog
with the PEM private key in the named environment variable (never a file,
never an argument), checks the result against the pinned public key and
writes it back in place, keeping the file's key order.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from palaia_hub.market.curated import IndexVerificationError, canonical_bytes
from palaia_hub.market.official import OFFICIAL_CATALOG_PUBLIC_KEY, verify_official_document

CATALOG = (
    Path(__file__).resolve().parent.parent / "server/src/palaia_hub/market/data/starter-index.json"
)

REPO = Path(__file__).resolve().parents[2]

#: The tag of a published stable version (v3/RELEASING.md): ``v3.3.0.1`` is 3.0.1.
STABLE_TAG = re.compile(r"^v3\.(\d+\.\d+\.\d+)$")


def _load(path: Path) -> dict[str, Any]:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise SystemExit(f"FAIL: {path} is not a JSON object")
    return document


def _content(document: dict[str, Any]) -> bytes:
    """What a catalog says, without when it was signed and the signature."""
    return canonical_bytes({k: v for k, v in document.items() if k != "generated_at"})


def check(document: dict[str, Any], main: dict[str, Any] | None, public_key: str) -> list[str]:
    """Every reason ``document`` may not land on ``main``; empty when it may."""
    problems: list[str] = []
    try:
        verify_official_document(document, public_key_b64=public_key)
    except IndexVerificationError as exc:
        problems.append(exc.reason)
    if main is not None and isinstance(main.get("generated_at"), str):
        ours, theirs = str(document.get("generated_at", "")), main["generated_at"]
        if _content(document) != _content(main):
            if not ours > theirs:
                problems.append(
                    f"the catalog changed, but its generated_at {ours!r} is not later than "
                    f"main's {theirs!r}: sign it again"
                )
        elif ours < theirs:
            problems.append(f"generated_at {ours!r} is older than main's {theirs!r}")
    return problems


def stable_tags(tags: list[str]) -> list[str]:
    """The tags of the stable versions among ``tags``, oldest first."""
    versions = [
        (tuple(map(int, m[1].split("."))), tag) for tag in tags if (m := STABLE_TAG.match(tag))
    ]
    return [tag for _, tag in sorted(versions)]


def load_with_published(catalog: Path, tag: str) -> bool:
    """Whether the palaia version behind ``tag`` can load ``catalog``; says
    what it offers, or why not, on the way."""
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "source.tar"
        subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["git", "-C", str(REPO), "archive", "-o", str(archive), tag, "v3"],  # noqa: S607
            check=True,
        )
        with tarfile.open(archive) as source:
            source.extractall(folder, filter="data")
        environment = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        result = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [  # noqa: S607
                *("uv", "run", "--frozen", "--no-dev", "--package", "palaia", "python"),
                str(Path(__file__).resolve().with_name("catalog_on_published_hub.py")),
                str(catalog.resolve()),
            ],
            cwd=Path(folder) / "v3",
            env={**environment, "PALAIA_HOME": str(Path(folder) / "home")},
            check=False,
        )
    return result.returncode == 0


def published(catalog: Path, tags: list[str]) -> int:
    """Load ``catalog`` with each of ``tags``; the exit code."""
    if not tags:
        print("FAIL: no tag of a published stable version is here; fetch the v3.* tags first")
        return 1
    refused = [tag for tag in tags if not load_with_published(catalog, tag)]
    if refused:
        print(
            f"FAIL: {', '.join(refused)} did not load this catalog, the reason is above. When an "
            "entry was refused: a new field belongs on the entry itself, never inside "
            "'container' or another part, and the entry needs the min_hub_version of the first "
            "palaia that reads the field (v3/tools/README.md)"
        )
        return 1
    print(f"OK: {', '.join(tags)} can load this catalog")
    return 0


def sign(document: dict[str, Any], private_pem: bytes, public_key: str) -> dict[str, Any]:
    """``document`` stamped with the current time and signed, checked
    against ``public_key`` before it is returned."""
    private_key = serialization.load_pem_private_key(private_pem, password=None)
    if not isinstance(private_key, Ed25519PrivateKey):
        raise SystemExit("FAIL: the signing key is not an Ed25519 private key")
    signed = {k: v for k, v in document.items() if k != "signature"}
    signed["generated_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    signed["signature"] = base64.b64encode(private_key.sign(canonical_bytes(signed))).decode()
    try:
        verify_official_document(signed, public_key_b64=public_key)
    except IndexVerificationError as exc:
        raise SystemExit(f"FAIL: the signed catalog does not verify: {exc.reason}") from exc
    return signed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check_cmd = sub.add_parser("check", help="verify the catalog before it lands on main")
    check_cmd.add_argument("--file", type=Path, default=CATALOG, help="the catalog to check")
    check_cmd.add_argument("--main", type=Path, help="main's copy of the catalog")
    sign_cmd = sub.add_parser("sign", help="stamp and sign the catalog in place")
    sign_cmd.add_argument("--file", type=Path, default=CATALOG, help="the catalog to sign")
    sign_cmd.add_argument(
        "--key-env", required=True, help="environment variable holding the PEM private key"
    )
    published_cmd = sub.add_parser(
        "published", help="load the catalog with every published stable palaia version"
    )
    published_cmd.add_argument("--file", type=Path, default=CATALOG, help="the catalog to load")
    published_cmd.add_argument(
        "--tag", action="append", help="load it with this version instead (repeatable)"
    )
    for cmd in (check_cmd, sign_cmd):
        cmd.add_argument(
            "--public-key", default=OFFICIAL_CATALOG_PUBLIC_KEY, help=argparse.SUPPRESS
        )
    args = parser.parse_args(argv)

    if args.command == "published":
        listed = subprocess.run(
            ["git", "-C", str(REPO), "tag", "--list", "v3.*"],  # noqa: S603, S607
            check=True,
            capture_output=True,
            text=True,
        )
        return published(args.file, args.tag or stable_tags(listed.stdout.split()))

    document = _load(args.file)
    if args.command == "check":
        main_copy = _load(args.main) if args.main else None
        problems = check(document, main_copy, args.public_key)
        for problem in problems:
            print(f"FAIL: {problem}")
        if problems:
            return 1
        print(f"OK: {args.file.name} of {document['generated_at']} is signed and may land")
        return 0

    private_pem = os.environ.get(args.key_env, "")
    if not private_pem.strip():
        print(f"FAIL: the environment variable {args.key_env} is empty", file=sys.stderr)
        return 1
    signed = sign(document, private_pem.encode("utf-8"), args.public_key)
    args.file.write_text(json.dumps(signed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"OK: {args.file.name} signed, generated_at {signed['generated_at']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
