#!/usr/bin/env python3
"""Check the AI tools' official installer URLs the host helper runs (SPEC-701).

The helper (``v3/server/src/palaia_hub/aitools/helper.py``) keeps a table of
each tool's official installer, ``INSTALLER_URLS`` (tool -> URL), which the
dashboard's *Install* button runs. A vendor that moves its installer would
turn that button into an error on every server; this probe turns it into a
failing check first. It runs in every v3 CI batch
(``.github/workflows/v3-ci-batch.yml``, before every release) and, through
``.github/workflows/v3-ai-tools-probe.yml``, once on every pull request that
changes the helper, this script or that workflow.

Each URL must answer 200 (after redirects) with a shell script: a body that
starts with ``#!``. Nothing is run. Standard library only; the helper is
loaded from its file, so the probe needs neither the hub nor its
dependencies.

    python3 v3/tools/check_ai_tool_installers.py [--helper PATH] [--timeout SECONDS]

Exit status 0 when every installer answers as expected, 1 otherwise, with one
line per tool.
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
import urllib.error
import urllib.request
from pathlib import Path

HELPER = (
    Path(__file__).resolve().parents[1] / "server" / "src" / "palaia_hub" / "aitools" / "helper.py"
)
USER_AGENT = "palaia-installer-probe"
#: Enough of the body to see its first line; installers are a few KB.
HEAD_BYTES = 64


#: The helper's table of official installer URLs (tool -> URL).
TABLE = "INSTALLER_URLS"
#: The name the helper is loaded under. Registered in ``sys.modules`` while
#: it runs: its dataclasses resolve their string annotations through it.
MODULE = "palaia_tools_helper"


def load_installers(helper: Path) -> dict[str, str]:
    """The helper's ``INSTALLER_URLS`` table, read from its file."""
    spec = importlib.util.spec_from_file_location(MODULE, helper)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {helper}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(MODULE, None)
    table = getattr(module, TABLE, None)
    if not isinstance(table, dict) or not table:
        raise SystemExit(f"{helper} has no {TABLE} table (tool -> installer URL)")
    for tool, url in table.items():
        if not isinstance(url, str) or not url.startswith("https://"):
            raise SystemExit(f"{TABLE}[{tool!r}] is not an https URL: {url!r}")
    return dict(table)


def check(url: str, timeout: float) -> str | None:
    """None when ``url`` serves a shell script, else what is wrong."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (https only, checked above)
            status = response.status
            head = response.read(HEAD_BYTES)
    except urllib.error.HTTPError as exc:
        return f"HTTP {exc.code}"
    except (urllib.error.URLError, OSError) as exc:
        return f"no answer ({exc})"
    if status != 200:
        return f"HTTP {status}"
    if not head.startswith(b"#!"):
        return f"not a shell script (starts with {head[:20]!r})"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--helper", type=Path, default=HELPER)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args(argv)

    failed = 0
    for tool, url in sorted(load_installers(args.helper).items()):
        problem = check(url, args.timeout)
        if problem is None:
            print(f"ok    {tool}: {url}")
        else:
            failed += 1
            print(f"FAIL  {tool}: {url}: {problem}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
