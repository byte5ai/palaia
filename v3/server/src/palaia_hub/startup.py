"""Problems the hub found while starting, for the dashboard to show.

A hub that cannot use part of its configuration keeps running without that
part rather than exiting (issue #561: an exiting hub in a container restarts
into the same error forever, and the dashboard that could fix it is gone with
it). Each such decision is recorded here, in plain language with the fix, and
``GET /api/setup`` lists them. A problem fixed on a dashboard page names that
page, so the dashboard links to it (issue #1058).
"""

from __future__ import annotations

PROBLEMS: list[str] = []

#: The dashboard page each problem is fixed on, by its message.
PROBLEM_PAGES: dict[str, str] = {}

#: Dashboard pages a problem can name.
CREDENTIALS_PAGE = "/settings/credentials"
BACKUPS_PAGE = "/settings/backups"


def report_problem(message: str, *, page: str | None = None) -> None:
    """Record a start-up problem (once); ``page`` is where it is fixed."""
    if message not in PROBLEMS:
        PROBLEMS.append(message)
    if page is not None:
        PROBLEM_PAGES[message] = page


__all__ = ["BACKUPS_PAGE", "CREDENTIALS_PAGE", "PROBLEMS", "PROBLEM_PAGES", "report_problem"]
