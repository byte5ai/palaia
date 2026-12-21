"""``palaia update``: set the palaia tag in a compose file and print the one
command that updates it (SPEC-501 deliverable #4).

A module of its own, apart from :mod:`palaia_hub.cli`, so the command also
starts on native Windows (issue #1091): the rest of the CLI imports
Unix-only modules (``fcntl`` through the backup encryption), which stopped
``palaia update`` before it read its arguments. Only what the update needs is
imported here; :mod:`palaia_hub.entry` runs this without loading the rest.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from .compose_update import DEFAULT_IMAGE, other_references, rewrite_compose_channel
from .update import (
    COMPOSE_FILE,
    compose_pull_line,
    compose_pull_powershell,
    compose_update_line,
    compose_update_powershell,
)
from .vault.atomic import replace_file_bytes

HELP = "Set the palaia tag in a compose file and print the one command that updates it"


def add_update_arguments(parser: argparse.ArgumentParser) -> None:
    """The arguments of ``palaia update``, for the full CLI's subcommand and
    the light entry alike."""
    parser.add_argument(
        "--channel",
        choices=["stable", "beta"],
        default=None,
        help="Switch to this release channel (leaves the current one alone if omitted)",
    )
    parser.add_argument(
        "--file",
        default=None,
        help=f"Path to your compose file (default: ./{COMPOSE_FILE})",
    )


def main(argv: Sequence[str]) -> None:
    """``palaia update`` with its own arguments (``argv`` without ``update``)."""
    parser = argparse.ArgumentParser(prog="palaia update", description=HELP)
    add_update_arguments(parser)
    args = parser.parse_args(argv)
    update_compose(args.channel, args.file)


def update_compose(channel: str | None, file_path: str | None) -> None:
    """``palaia update`` (SPEC-501 deliverable #4). Never restarts palaia
    itself — a container cannot portably do that to itself, and this
    command may well be run from inside one. It only edits the compose
    file's pinned tag (when ``--channel`` is given) and prints the one line
    the operator runs next.

    ``file_path`` is ``--file``; ``None`` means ``./docker-compose.yml``.
    The file read here is passed to every compose call in the printed line
    (issue #1091), named or not (issue #1180): without ``-f`` compose works
    on the project in the folder it was run in, or the one ``COMPOSE_FILE``
    in the environment names, whatever file this command read and changed.
    """
    compose_file = file_path if file_path is not None else COMPOSE_FILE
    path = Path(compose_file)
    if not path.exists():
        print(
            f"palaia: no compose file at {path} — pass --file to point at yours.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    if channel is not None:
        text = path.read_text(encoding="utf-8")
        new_text, outcome = rewrite_compose_channel(text, channel)
        others = other_references(new_text, channel)
        if others:
            # Issue #1049: retagging the file would report success while a
            # variable or a digest still picks the image compose starts.
            print(
                f"palaia: {path} names {', '.join(others)}, so a variable or a digest decides "
                f"which palaia image runs; nothing was changed. Fix: set every palaia image "
                f"line to {DEFAULT_IMAGE}:{channel} by hand, then run "
                f"`{compose_update_command(channel, compose_file)}` next to it.",
                file=sys.stderr,
            )
            raise SystemExit(1)
        if outcome == "changed":
            # Synced, and never cut off by a power cut midway (issue #840):
            # `docker compose up` reads this file the next time.
            replace_file_bytes(path, new_text.encode("utf-8"))
            print(f"Set the image channel to {channel!r} in {path}.")
        elif outcome == "already":
            print(f"{path} is already on the {channel!r} channel.")
        else:
            # Issue #371: this used to be reported as "already on the
            # channel" while the file was left exactly as it was. Issue
            # #1091: the line in the Fix is the one for this shell
            # (PowerShell 5.1 has no `&&`).
            print(
                f"palaia: {path} has no `image: {DEFAULT_IMAGE}:<tag>` line, so nothing "
                f"was changed. Fix: if your compose file pins the hub image under another "
                f"name (a mirror registry, a custom build), set its tag to {channel!r} by "
                f"hand, then run `{compose_update_command(None, compose_file)}` next to it.",
                file=sys.stderr,
            )
            raise SystemExit(1)
    # The end of the line the dashboard shows a compose install (#822); the
    # tag it sets first is this command's --channel.
    if file_path is None:
        print("Next, run this in the folder with your compose file. It downloads the new")
    else:
        print("Next, run this in the folder you ran this command in. It downloads the new")
    print("version and restarts palaia with it; your data stays:")
    # With a channel, the line first checks that compose resolves the
    # palaia images to it (issue #1049).
    print(f"  {compose_update_command(channel, compose_file)}")


def compose_update_command(channel: str | None, file_path: str | None = None) -> str:
    """The line ``palaia update`` prints for compose: on Windows the
    PowerShell form, which has no ``awk`` and works without ``&&``."""
    if channel is None:
        if on_windows():
            return compose_pull_powershell(file_path)
        return compose_pull_line(file_path)
    if on_windows():
        return compose_update_powershell(channel, file_path)
    return compose_update_line(channel, file_path)


def on_windows() -> bool:
    return os.name == "nt"


__all__ = ["HELP", "add_update_arguments", "compose_update_command", "main", "update_compose"]
