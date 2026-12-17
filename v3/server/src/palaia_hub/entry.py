"""The ``palaia`` command's entry point.

``palaia update`` runs from :mod:`palaia_hub.cli_update` without loading the
rest of the CLI, which imports Unix-only modules (``fcntl``): on native
Windows that stopped the command before it read its arguments (issue
#1091). Every other command, and ``palaia --help``, is the full CLI in
:mod:`palaia_hub.cli`.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["update"]:
        from .cli_update import main as update_main

        update_main(args[1:])
        return
    from .cli import main as cli_main

    cli_main(args)


__all__ = ["main"]
