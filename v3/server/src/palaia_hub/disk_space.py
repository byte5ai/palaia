"""How much room the disks palaia writes to have, and from when on it is too
little: one answer for the doctor, the dashboard and its warning (issue #1397)."""

from __future__ import annotations

import shutil
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

GIB = 1024**3
#: Little room is left below a tenth of the disk, within these bounds: an
#: update of palaia needs about 1 GB at once, and of a large disk a tenth is
#: still plenty.
LOW_SHARE = 0.10
LOW_LEAST = 2 * GIB
LOW_MOST = 10 * GIB
#: A disk too small for the lower bound is low below a quarter of it.
LOW_SMALL_SHARE = 0.25


class DiskSpace(NamedTuple):
    """One disk, by a path on it (bytes)."""

    path: Path
    total: int
    free: int


def low_below(total: int) -> int:
    least = min(LOW_LEAST, total * LOW_SMALL_SHARE)
    return int(min(max(total * LOW_SHARE, least), LOW_MOST))


def read_disks(paths: Iterable[Path]) -> list[DiskSpace]:
    """The disks ``paths`` are on, each once, in the order given. A path that
    cannot be read is left out."""
    seen: dict[int, DiskSpace] = {}
    for path in paths:
        try:
            device = path.stat().st_dev
            if device not in seen:
                usage = shutil.disk_usage(path)
                seen[device] = DiskSpace(path, usage.total, usage.free)
        except OSError:
            continue
    return list(seen.values())


__all__ = ["DiskSpace", "low_below", "read_disks"]
