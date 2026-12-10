"""What palaia can run from an official-registry listing (issue #735).

The registry is open: anyone publishes, and most listings need something
palaia cannot supply — a sign-in, an API key typed into a header, a package
runner the server does not have. The marketplace lists only what palaia can
actually install and connect, and the install derives its target from the
same functions here, so the list and the install can never disagree.

Field names: the live registry (``server.json`` schema 2025-12-11) uses
camelCase (``registryType``, ``runtimeHint``, ``environmentVariables``,
``isRequired`` …). Older recorded payloads and palaia's own fixtures use
snake_case; both are read.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

#: Remote transports palaia's upstream client speaks. A listing without a
#: ``type`` is read as streamable HTTP, palaia's only HTTP transport.
_STREAMABLE_TYPES = frozenset({"", "streamable-http", "http"})

_RUNNER_BY_REGISTRY_TYPE = {"npm": "npx", "pypi": "uvx", "nuget": "dnx"}
_STDIO_RUNNERS = frozenset({"npx", "uvx", "dnx"})
_CONTAINER_TYPES = frozenset({"oci", "docker"})


class RegistryTargetError(ValueError):
    """The listing cannot be installed; the message says why, in plain words."""


def field(item: Mapping[str, Any], camel: str, snake: str) -> Any:
    """A key of a registry object, in either spelling."""
    value = item.get(camel)
    return item.get(snake) if value is None else value


def server_body(raw: Mapping[str, Any]) -> Mapping[str, Any]:
    """The ``server`` object of a registry item (or the item itself)."""
    body = raw.get("server", raw)
    return body if isinstance(body, Mapping) else {}


def _required(item: Any) -> bool:
    """A declared input palaia would have to supply: required and without a
    fixed ``value`` or ``default`` the listing provides itself."""
    if not isinstance(item, Mapping) or not field(item, "isRequired", "is_required"):
        return False
    return item.get("value") in (None, "") and item.get("default") in (None, "")


def declared_env(package: Mapping[str, Any]) -> dict[str, str]:
    """The environment the listing itself declares for a package: every
    variable with a fixed ``value`` or else a ``default``. Without these a
    server that needs them (``REQUIRED_MODE=stdio``) starts without them."""
    env: dict[str, str] = {}
    for item in field(package, "environmentVariables", "environment_variables") or []:
        if not isinstance(item, Mapping) or not item.get("name"):
            continue
        value = item.get("value")
        if value in (None, ""):
            value = item.get("default")
        if value not in (None, ""):
            env[str(item["name"])] = str(value)
    return env


def choose_remote(body: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The first remote palaia's client can speak to (streamable HTTP)."""
    for remote in body.get("remotes") or []:
        if not isinstance(remote, Mapping):
            continue
        if str(remote.get("type") or "").lower() in _STREAMABLE_TYPES:
            return remote
    return None


def remote_blocker(remote: Mapping[str, Any]) -> str | None:
    url = str(remote.get("url") or "")
    if not url.startswith(("https://", "http://")):
        return "its listing has no usable address."
    if "{" in url:
        return "its address has placeholders palaia cannot fill in yet."
    if any(_required(header) for header in remote.get("headers") or []):
        return "it needs a key or other header palaia cannot ask for yet."
    return None


def package_runner(package: Mapping[str, Any]) -> str:
    """The program that runs this package on the hub, or ``""`` if none."""
    registry_type = str(field(package, "registryType", "registry_type") or "").lower()
    if registry_type in _CONTAINER_TYPES:
        return "docker"
    hint = str(field(package, "runtimeHint", "runtime_hint") or "").lower()
    if not hint:
        hint = _RUNNER_BY_REGISTRY_TYPE.get(registry_type, "")
    return hint if hint in _STDIO_RUNNERS else ""


def stdio_command(package: Mapping[str, Any]) -> tuple[str, list[str]]:
    """The command line for an npm/pypi/nuget package entry.

    Every other ``registryType``/``runtimeHint`` combination is refused with
    a plain reason rather than guessed at.
    """
    registry_type = str(field(package, "registryType", "registry_type") or "").lower()
    identifier = str(package.get("identifier") or "")
    version = package.get("version")
    ref = f"{identifier}@{version}" if version else identifier
    runner = package_runner(package)
    if runner not in _STDIO_RUNNERS or not identifier:
        label = registry_type or "this"
        raise RegistryTargetError(
            f"palaia does not know how to run a {label!r} package yet — only npm "
            "(npx), pypi (uvx) and nuget (dnx) packages install automatically."
        )
    if identifier.startswith("-") or ref.startswith("-") or any(c.isspace() for c in ref):
        # Registry content is unverified: a "package name" of `--flag` would
        # become an option to the package runner, not a package (issue #349).
        raise RegistryTargetError(
            f"the registry lists {identifier!r} as the package to run, which is not a "
            f"package name {runner} would accept. Fix: this listing cannot be "
            "installed automatically; add the server by hand if you trust it."
        )
    base_args = ["-y", ref] if runner == "npx" else [ref]
    extra_args = [
        str(arg.get("value"))
        for arg in (field(package, "packageArguments", "package_arguments") or [])
        if isinstance(arg, Mapping) and arg.get("value")
    ]
    return runner, [*base_args, *extra_args]


def package_blocker(
    package: Mapping[str, Any], *, have_runner: Callable[[str], bool]
) -> str | None:
    runner = package_runner(package)
    if not runner:
        registry_type = str(field(package, "registryType", "registry_type") or "") or "this"
        return f"palaia does not know how to run a {registry_type!r} package yet."
    transport = package.get("transport")
    transport_type = str(transport.get("type") or "") if isinstance(transport, Mapping) else ""
    if transport_type not in ("", "stdio"):
        return f"its package serves {transport_type!r}, palaia only connects to stdio packages."
    if runner != "docker":
        try:
            stdio_command(package)
        except RegistryTargetError as exc:
            return str(exc)
    elif not package.get("identifier"):
        return "its listing names no image."
    inputs = [
        *(field(package, "environmentVariables", "environment_variables") or []),
        *(field(package, "packageArguments", "package_arguments") or []),
        *(field(package, "runtimeArguments", "runtime_arguments") or []),
    ]
    if any(_required(item) for item in inputs):
        return "it needs a setting (such as an API key) palaia cannot ask for yet."
    if not have_runner(runner):
        return f"it needs {runner}, which this palaia server does not have."
    return None


@dataclass(frozen=True, slots=True)
class Runnability:
    """What the static check found: the address to probe for a remote
    listing, or the reason the listing is hidden."""

    blocker: str | None = None
    remote_url: str | None = None


def check_listing(
    raw: Mapping[str, Any], *, have_runner: Callable[[str], bool] | None = None
) -> Runnability:
    """Can palaia run this listing, judged from the listing alone?

    A remote listing that passes still needs the live check in
    :mod:`palaia_hub.market.reachability` (does it answer without a
    sign-in); ``remote_url`` names the address to check.
    """
    have = have_runner or runner_available
    body = server_body(raw)
    remote = choose_remote(body)
    if remote is not None:
        blocker = remote_blocker(remote)
        return Runnability(blocker=blocker, remote_url=None if blocker else str(remote["url"]))
    packages = [p for p in body.get("packages") or [] if isinstance(p, Mapping)]
    if packages:
        # The install runs the first package; judge that one.
        return Runnability(blocker=package_blocker(packages[0], have_runner=have))
    if body.get("remotes"):
        return Runnability(blocker="it only speaks the older SSE transport palaia does not use.")
    return Runnability(blocker="it declares neither an address nor a package palaia can run.")


def runner_available(runner: str) -> bool:
    """Whether ``runner`` (npx, uvx, dnx, docker) is on this hub's PATH."""
    return shutil.which(runner) is not None


__all__ = [
    "RegistryTargetError",
    "Runnability",
    "check_listing",
    "choose_remote",
    "declared_env",
    "field",
    "package_blocker",
    "package_runner",
    "remote_blocker",
    "runner_available",
    "server_body",
    "stdio_command",
]
