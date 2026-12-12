"""Device keys and sign-in codes (SPEC-705, "Devices").

A **device key** is ``pld_`` followed by 43 characters of URL-safe base64:
32 random bytes and nothing else. It is the only palaia secret a device
holds; the hub keeps only its argon2id digest
(:func:`palaia_hub.auth.hashing.lookup_hash`). It reaches the device once,
in the one ``/gateway/v1/device/token`` answer that signs the device in.

A **device code** (what the device program polls with) is 32 random bytes
as well; the hub keeps only its SHA-256 digest, which is enough for a
256-bit random value that lives ten minutes.

A **user code** (what a person reads off the terminal and compares in the
dashboard) is eight letters from an alphabet without vowels or look-alike
characters, shown as ``ABCD-EFGH`` (RFC 8628 §6.1): 20^8 ≈ 2.6·10^10
combinations, and a code only ever matters while its sign-in is pending.
"""

from __future__ import annotations

import base64
import hashlib
import re
import secrets

KEY_PREFIX = "pld_"
#: 32 random bytes in unpadded URL-safe base64.
KEY_BODY_LENGTH = 43
_KEY_RE = re.compile(r"^pld_[A-Za-z0-9_-]{43}$")

#: RFC 8628 §6.1's example alphabet: consonants only (no words spelled by
#: accident), and none of the letters people mix up with digits.
USER_CODE_ALPHABET = "BCDFGHJKLMNPQRSTVWXZ"
USER_CODE_LENGTH = 8
_USER_CODE_RE = re.compile(rf"^[{USER_CODE_ALPHABET}]{{{USER_CODE_LENGTH}}}$")


def new_device_key() -> str:
    """A fresh device key: ``pld_`` + 43 characters."""
    body = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    return KEY_PREFIX + body


def is_device_key_shaped(value: str) -> bool:
    """Is ``value`` shaped like a device key? The shape is public."""
    return bool(_KEY_RE.match(value))


def new_device_id() -> str:
    """A stable, non-secret device id: ``dev_`` + random."""
    return "dev_" + secrets.token_hex(8)


def new_device_code() -> str:
    """A fresh device code for one sign-in."""
    return secrets.token_urlsafe(32)


def device_code_digest(device_code: str) -> str:
    """What the hub stores of a device code."""
    return hashlib.sha256(device_code.encode("utf-8")).hexdigest()


def new_user_code() -> str:
    """Eight letters from :data:`USER_CODE_ALPHABET`, without the dash."""
    return "".join(secrets.choice(USER_CODE_ALPHABET) for _ in range(USER_CODE_LENGTH))


def format_user_code(code: str) -> str:
    """``BCDFGHJK`` → ``BCDF-GHJK``."""
    return f"{code[:4]}-{code[4:]}"


def normalize_user_code(value: str) -> str | None:
    """A typed user code in its stored form, or ``None`` if it cannot be one.

    Case, spaces and dashes do not matter: people copy codes in all kinds of
    ways.
    """
    cleaned = re.sub(r"[\s-]", "", value).upper()
    return cleaned if _USER_CODE_RE.match(cleaned) else None


__all__ = [
    "KEY_PREFIX",
    "USER_CODE_ALPHABET",
    "device_code_digest",
    "format_user_code",
    "is_device_key_shaped",
    "new_device_code",
    "new_device_id",
    "new_device_key",
    "new_user_code",
    "normalize_user_code",
]
