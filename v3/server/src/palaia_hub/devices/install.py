"""The installers behind the dashboard's "Add a device" lines (SPEC-705).

``/gateway/v1/install.sh`` (POSIX ``sh``: Linux and macOS, runs under
``dash``) and ``/gateway/v1/install.ps1`` (Windows PowerShell 5.1+) are the
two files in ``scripts/`` with three values filled in per request: the hub
address the device signs in to, the hub's own version (the device program
is pinned to it), and the GitHub release that version's files are
published under (``v3.<version>`` in byte5ai/palaia). Each value is quoted
for its script language, so no address can break out of its string.

The scripts download ``palaia_<version>_<os>_<arch>[.exe]`` and
``palaia_<version>_checksums.txt``, check the SHA-256, install into the
user's own bin folder and run ``palaia signin --hub <url>``.
``PALAIA_DEVICE_DOWNLOAD`` overrides the download address (tests and
development builds), ``PALAIA_INSTALL_DIR`` the folder.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from importlib.resources import files

RELEASE_DOWNLOAD = "https://github.com/byte5ai/palaia/releases/download/v3.{version}"


@cache
def _template(name: str) -> str:
    return (files(__package__) / "scripts" / name).read_text(encoding="utf-8")


def sh_quote(value: str) -> str:
    """``value`` as one single-quoted POSIX shell word."""
    return "'" + value.replace("'", "'\\''") + "'"


#: Every character PowerShell reads as a single quote: ``'`` and the
#: typographic ``‘ ’ ‚ ‛`` (its tokenizer's ``IsSingleQuote``). Each one
#: inside the string is doubled, or it would end the string.
_PS_SINGLE_QUOTES = ("'", "\u2018", "\u2019", "\u201a", "\u201b")


def ps_quote(value: str) -> str:
    """``value`` as one single-quoted PowerShell string (no expansion)."""
    for quote in _PS_SINGLE_QUOTES:
        value = value.replace(quote, quote * 2)
    return "'" + value + "'"


def _render(template: str, hub_url: str, version: str, quote: Callable[[str], str]) -> str:
    values = {
        "@@PALAIA_HUB@@": quote(hub_url),
        "@@PALAIA_VERSION@@": quote(version),
        "@@PALAIA_DOWNLOAD@@": quote(RELEASE_DOWNLOAD.format(version=version)),
    }
    for placeholder, value in values.items():
        template = template.replace(placeholder, value)
    return template


def render_install_sh(hub_url: str, version: str) -> str:
    """The POSIX installer for this hub."""
    return _render(_template("install.sh"), hub_url, version, sh_quote)


def render_install_ps1(hub_url: str, version: str) -> str:
    """The PowerShell installer for this hub."""
    return _render(_template("install.ps1"), hub_url, version, ps_quote)


def unix_line(hub_url: str) -> str:
    """What "Add a device" shows for Linux and macOS.

    The address is one quoted word: a character the shell reads (``;``,
    ``$( )``, a space) cannot turn the line into another command (#941).
    """
    return f"curl -fsSL {sh_quote(hub_url + '/gateway/v1/install.sh')} | sh"


def windows_line(hub_url: str) -> str:
    """What "Add a device" shows for Windows; the address quoted as in :func:`unix_line`."""
    return f"irm {ps_quote(hub_url + '/gateway/v1/install.ps1')} | iex"


__all__ = [
    "RELEASE_DOWNLOAD",
    "ps_quote",
    "render_install_ps1",
    "render_install_sh",
    "sh_quote",
    "unix_line",
    "windows_line",
]
