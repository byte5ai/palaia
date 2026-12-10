"""The authorization server's signing key: one ES256 keypair on disk.

**Why ES256 and not Ed25519.** SPEC-203 deliverable #3 names Ed25519, and
deliverable #4 requires the resource side to be fastmcp's own ``JWTVerifier``
("do not write your own JWT validation on the resource side"). Those two
cannot both be honored with fastmcp 3.4.11: its ``JWTVerifier`` accepts only
HS/RS/ES/PS algorithms — ``EdDSA`` is rejected by its constructor, and its
JWKS loader explicitly skips ``OKP`` keys. Reaching EdDSA would mean
reimplementing ``JWTVerifier.load_access_token`` (signature, ``exp``,
``iss``, ``aud``, scope checks) in this repository, which is precisely the
thing the SPEC forbids. So the resource-side mandate wins and the signature
algorithm is **ES256** (NIST P-256 ECDSA, RFC 7518 §3.4): asymmetric, the
private key never leaves this file, the public half is published as a JWKS,
and tokens stay short. This deviation is called out in the PR rather than
hidden here.

**On-disk shape.** ``<home>/oauth/signing-key.pem`` holds the PKCS#8 private
key, created ``0600`` in a ``0700`` directory, both enforced on every load
(a key that was widened by hand is narrowed again rather than trusted). The
file is created ``0600`` from the start, never replaces an existing key, and
is on disk before the hub signs with it
(:func:`palaia_hub.vault.atomic.atomic_create_bytes`; issue #829). A key
file that holds nothing, what a power cut right after the first start left
before that fix, is replaced by a new key.

**Rotation** is deliberately not automated in this SPEC: ``kid`` is the
key's RFC 7638 thumbprint, so a new key gets a new ``kid`` and the JWKS can
carry both during an overlap — but deciding when to rotate is an operator
action (a Phase-2 follow-up), not something to do behind their back.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

from joserfc import jwt
from joserfc.jwk import ECKey

# The hub's one on-disk posture rule. It used to live in this module, and
# had grown two more copies (the OAuth store, the secret store) by the time
# SPEC-502 folded all three into `palaia_hub.security.files`. Imported —
# not re-implemented — and still importable from here, because every
# existing caller reaches for these names at this address.
from ..security.files import DIR_MODE, FILE_MODE, enforce_private_mode
from ..vault.atomic import atomic_create_bytes, atomic_write_bytes, is_blank

logger = logging.getLogger("palaia_hub.oauth.keys")

#: The JWS algorithm every palaia access token is signed with. Both the
#: minting side (:meth:`SigningKey.sign`) and the verifying side
#: (:func:`palaia_hub.oauth.verifier.build_jwt_verifier`) read it from here,
#: so they cannot drift apart.
ALGORITHM = "ES256"
CURVE = "P-256"

#: Everything this package persists lives under ``<palaia home>/oauth/``.
OAUTH_DIR_NAME = "oauth"
SIGNING_KEY_FILE = "signing-key.pem"


def oauth_dir(home: Path) -> Path:
    """Return ``<home>/oauth``, created ``0700`` if it does not exist."""
    path = Path(home) / OAUTH_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    enforce_private_mode(path, DIR_MODE)
    return path


class SigningKey:
    """The ES256 keypair palaia signs access tokens with.

    Load it with :meth:`load_or_create`; nothing else in this package
    constructs one, and nothing outside this class touches the private PEM.
    """

    def __init__(self, key: ECKey) -> None:
        self._key = key
        # RFC 7638 JWK thumbprint: derived from the public key itself, so the
        # same key always advertises the same `kid` and a different key
        # cannot accidentally reuse one.
        self._kid = key.thumbprint()

    # ------------------------------------------------------------- lifecycle

    @classmethod
    def load_or_create(cls, home: Path) -> SigningKey:
        """Load ``<home>/oauth/signing-key.pem``, generating it if absent."""
        directory = oauth_dir(home)
        path = directory / SIGNING_KEY_FILE
        if path.exists():
            enforce_private_mode(path, FILE_MODE)
            pem = path.read_bytes()
            if is_blank(pem):
                # Issue #829: the key never reached the disk. Tokens it signed
                # before the cut stop verifying, and apps fetch new ones.
                key = ECKey.generate_key(CURVE)
                atomic_write_bytes(path, key.as_pem(private=True))
                enforce_private_mode(path, FILE_MODE)
                logger.warning(
                    "%s was empty: a start was cut off (a power cut or a crash) before "
                    "the key reached the disk, so palaia made a new %s signing key. "
                    "Access tokens issued before stop working; connected apps renew "
                    "them or sign in again.",
                    path,
                    ALGORITHM,
                )
                return cls(key)
            key = ECKey.import_key(pem)
            if key.curve_name != CURVE:
                raise ValueError(
                    f"{path}: signing key uses curve {key.curve_name!r}, but palaia "
                    f"signs with {ALGORITHM} on {CURVE}. Fix: move the file aside and "
                    f"let the hub generate a new key (every issued access token stops "
                    f"verifying, so connected clients refresh once)."
                )
            return cls(key)
        key = ECKey.generate_key(CURVE)
        # Never overwrites an existing key, never exists with umask-derived
        # permissions, and is on disk before the first token is signed.
        if not atomic_create_bytes(path, key.as_pem(private=True)):
            return cls.load_or_create(home)
        enforce_private_mode(path, FILE_MODE)
        logger.info("generated a new %s signing key at %s", ALGORITHM, path)
        return cls(key)

    # ---------------------------------------------------------------- surface

    @property
    def kid(self) -> str:
        """This key's RFC 7638 thumbprint — its ``kid`` in headers and JWKS."""
        return self._kid

    def public_pem(self) -> str:
        """The public half, PEM-encoded — what the resource side verifies with."""
        return self._key.as_pem(private=False).decode("ascii")

    def jwks(self) -> dict[str, Any]:
        """The public key as a one-entry JWKS document (RFC 7517)."""
        entry = dict(self._key.as_dict(private=False))
        entry.update({"kid": self._kid, "use": "sig", "alg": ALGORITHM})
        return {"keys": [entry]}

    def sign(self, claims: dict[str, Any]) -> str:
        """Sign ``claims`` as a compact JWS (a JWT) with this key."""
        header = {"alg": ALGORITHM, "typ": "JWT", "kid": self._kid}
        return jwt.encode(header, claims, self._key)


def now_seconds() -> int:
    """Current POSIX time, whole seconds — the unit every claim/column uses."""
    return int(time.time())


__all__ = [
    "ALGORITHM",
    "CURVE",
    "DIR_MODE",
    "FILE_MODE",
    "OAUTH_DIR_NAME",
    "SIGNING_KEY_FILE",
    "SigningKey",
    "enforce_private_mode",
    "now_seconds",
    "oauth_dir",
]
