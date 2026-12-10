#!/usr/bin/env python3
"""The channel tags `beta` and `stable` move only forward (SPEC-501 amendment 2026-12-09)

`v3-release.yml` publishes a final release under `stable`, and every release
under `beta`: a hub on the beta channel already offers the newer of `stable`
and `beta`, but a plain `docker pull ghcr.io/byte5ai/palaia:beta` reads
`beta` alone, so `beta` is "the newest of both". A channel tag moves to a
release only when that release is newer than what the tag carries right
then: release builds that run side by side never move a channel back
(issue #805). Standard library only (the release runner has no project
environment):

    python3 v3/tools/beta_follows_release.py promote --image ghcr.io/byte5ai/palaia \
        --channel beta --version 3.1.0 --source ghcr.io/byte5ai/palaia@sha256:<digest>

reads the channel's version now, and when `--version` is newer, points the
channel at `--source` (the release's own image index, copied as it is with
`docker buildx imagetools create`) and reads it back. The workflow runs it
in one concurrency group, so no other promotion moves the tag between the
read and the push. Exit 2 on any failure.

    python3 v3/tools/beta_follows_release.py read --image ghcr.io/byte5ai/palaia --tag beta

prints the tag's `org.opencontainers.image.version` annotation, read the way
`palaia_hub.update` reads it (anonymous pull token, the OCI index's own
annotation, else the first linux platform child's), or nothing when the tag
is not published (HTTP 404). Exit 2 on any other failure: a release must not
guess.

"Newer" is SemVer precedence, the hub's own ordering
(`palaia_hub.update._parse_version`); `server/tests/test_release_workflow.py`
checks the two agree.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

_VERSION_RE = re.compile(
    r"^(?P<core>\d+(?:\.\d+)*)"
    r"(?:-(?P<prerelease>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
_IDENTIFIER_RUNS_RE = re.compile(r"\d+|[^\d]+")
_ANNOTATION = "org.opencontainers.image.version"
_INDEX_TYPES = (
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
)
_MANIFEST_TYPES = (
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
)
_MAX_BYTES = 2 * 1024 * 1024
_TIMEOUT_SECONDS = 15.0

VersionKey = tuple[tuple[int, ...], int, tuple[tuple[tuple[int, int, str], ...], ...]]
#: ``fetch(url, headers) -> (status, body)`` — the seam the tests replace.
Fetch = Callable[[str, dict[str, str]], tuple[int, bytes]]


class ReadError(Exception):
    """The tag's version could not be read (anything but "not published")."""


class PromoteError(Exception):
    """A channel tag could not be moved, or reads back another version."""


#: ``push(target, source)`` — points the tag ``target`` at ``source``; the
#: seam the tests replace.
Push = Callable[[str, str], None]

_CHANNELS = ("beta", "stable")
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def parse_version(text: str) -> VersionKey | None:
    """SemVer precedence key, identical to ``palaia_hub.update._parse_version``:
    numeric identifiers rank below alphanumeric ones, an alphanumeric one is
    split into text and digit runs (``rc2 < rc10``), a final release outranks
    its pre-releases, build metadata is ignored."""
    match = _VERSION_RE.match(text.strip())
    if match is None:
        return None
    core = tuple(int(part) for part in match.group("core").split("."))
    prerelease = match.group("prerelease")
    if prerelease is None:
        return (core, 1, ())
    return (
        core,
        0,
        tuple(
            tuple(
                (0, int(run), "") if run.isdigit() else (1, 0, run)
                for run in _IDENTIFIER_RUNS_RE.findall(part)
            )
            for part in prerelease.split(".")
        ),
    )


def is_newer(candidate: str, current: str) -> bool:
    """``True`` when ``candidate`` outranks ``current``; an empty ``current``
    (no tag yet) is outranked by anything. Unparsable text on either side
    counts any difference as newer, as the hub's own comparison does."""
    if not current:
        return True
    if candidate == current:
        return False
    candidate_key = parse_version(candidate)
    current_key = parse_version(current)
    if candidate_key is None or current_key is None:
        return True
    return candidate_key > current_key


def _http_fetch(url: str, headers: dict[str, str]) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers=headers)  # noqa: S310 - https registry URL
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:  # noqa: S310
            body = response.read(_MAX_BYTES + 1)
            return response.status, body
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ReadError(f"could not reach {url}: {exc}") from exc


def _json_object(status: int, body: bytes, what: str) -> dict[str, object]:
    if status != 200:
        raise ReadError(f"the registry answered HTTP {status} for {what}")
    if len(body) > _MAX_BYTES:
        raise ReadError(f"{what} is larger than {_MAX_BYTES} bytes")
    try:
        document = json.loads(body)
    except ValueError as exc:
        raise ReadError(f"{what} is not valid JSON") from exc
    if not isinstance(document, dict):
        raise ReadError(f"{what} is not a JSON object")
    return document


def _annotation(document: object) -> str | None:
    if not isinstance(document, dict):
        return None
    annotations = document.get("annotations")
    if not isinstance(annotations, dict):
        return None
    value = annotations.get(_ANNOTATION)
    return value if isinstance(value, str) and value else None


def read_tag_version(image: str, tag: str, fetch: Fetch = _http_fetch) -> str | None:
    """The version annotation on ``image:tag``, ``None`` when the tag is not
    published. ``image`` is ``<registry host>/<repository>``."""
    host, _, repository = image.partition("/")
    if not host or not repository:
        raise ReadError(f"{image!r} is not <registry>/<repository>")
    query = urllib.parse.urlencode({"service": host, "scope": f"repository:{repository}:pull"})
    token_document = _json_object(*fetch(f"https://{host}/token?{query}", {}), "the pull token")
    token = token_document.get("token")
    if not isinstance(token, str) or not token:
        raise ReadError("the pull token answer has no token")
    manifests = f"https://{host}/v2/{repository}/manifests"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": ", ".join((*_INDEX_TYPES, *_MANIFEST_TYPES)),
    }
    status, body = fetch(f"{manifests}/{tag}", headers)
    if status == 404:
        return None
    manifest = _json_object(status, body, f"the {tag!r} manifest")
    version = _annotation(manifest)
    children = manifest.get("manifests")
    if version is None and isinstance(children, list):
        child = next(
            (
                item
                for item in children
                if isinstance(item, dict)
                and isinstance(item.get("platform"), dict)
                and item["platform"].get("os") == "linux"
                and item["platform"].get("architecture") in ("amd64", "arm64")
            ),
            None,
        )
        if child is not None:
            version = _annotation(child)
            digest = child.get("digest")
            if version is None and isinstance(digest, str) and digest:
                child_headers = {**headers, "Accept": ", ".join(_MANIFEST_TYPES)}
                version = _annotation(
                    _json_object(
                        *fetch(f"{manifests}/{digest}", child_headers),
                        f"the {tag!r} platform manifest",
                    )
                )
    if version is None:
        raise ReadError(f"the {tag!r} manifest carries no version annotation")
    return version


def _imagetools_create(target: str, source: str) -> None:
    """``docker buildx imagetools create`` with one index as its source makes
    a copy of it under ``target``: the same digest, annotations included."""
    try:
        result = subprocess.run(
            ["docker", "buildx", "imagetools", "create", "--tag", target, source],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PromoteError(f"could not run docker buildx imagetools: {exc}") from exc
    if result.returncode != 0:
        raise PromoteError(f"moving {target} failed: {result.stderr.strip()}")


def promote(
    image: str,
    channel: str,
    version: str,
    source: str,
    *,
    fetch: Fetch = _http_fetch,
    push: Push = _imagetools_create,
) -> str:
    """Moves ``image:channel`` to ``source`` (the release ``version``) when
    that is newer than what the channel carries now; returns what happened,
    in one line. Raises ReadError/PromoteError instead of guessing."""
    if channel not in _CHANNELS:
        raise PromoteError(f"{channel!r} is not a channel ({', '.join(_CHANNELS)})")
    repository, _, digest = source.partition("@")
    if repository != image or not _DIGEST_RE.match(digest):
        raise PromoteError(f"{source!r} is not {image}@sha256:<digest>")
    if parse_version(version) is None:
        raise PromoteError(f"{version!r} is not a release version")
    current = read_tag_version(image, channel, fetch) or ""
    if not is_newer(version, current):
        return f"{image}:{channel} stays on {current}: {version} is not newer"
    push(f"{image}:{channel}", source)
    now = read_tag_version(image, channel, fetch)
    if now != version:
        raise PromoteError(f"{image}:{channel} reads {now!r} after the move, not {version!r}")
    return f"{image}:{channel} moved from {current or 'nothing'} to {version}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read", help="print a tag's version annotation")
    read.add_argument("--image", required=True, help="e.g. ghcr.io/byte5ai/palaia")
    read.add_argument("--tag", required=True)
    move = commands.add_parser("promote", help="move a channel tag forward to a release")
    move.add_argument("--image", required=True, help="e.g. ghcr.io/byte5ai/palaia")
    move.add_argument("--channel", required=True, choices=_CHANNELS)
    move.add_argument("--version", required=True, help="the release's version")
    move.add_argument("--source", required=True, help="IMAGE@sha256:<the release's index>")
    args = parser.parse_args(argv)

    if args.command == "promote":
        try:
            print(promote(args.image, args.channel, args.version, args.source))
        except (ReadError, PromoteError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "read":
        try:
            version = read_tag_version(args.image, args.tag)
        except ReadError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(version or "")
        return 0
    raise AssertionError(args.command)


if __name__ == "__main__":
    sys.exit(main())
