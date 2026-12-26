"""Problems the hub found while starting, for the dashboard to show.

A hub that cannot use part of its configuration keeps running without that
part rather than exiting (issue #561: an exiting hub in a container restarts
into the same error forever, and the dashboard that could fix it is gone with
it). Each such decision is recorded here, in plain language with the fix, and
``GET /api/setup`` lists them. A problem fixed on a dashboard page names that
page, so the dashboard links to it (issue #1058), and one that can be fixed
while the hub runs is withdrawn once it is (issue #1091).

A problem is recorded at start-up, with no request to take a language from,
and shown later to whoever asks: palaia's own sentences are recorded as a
:class:`~palaia_hub.i18n.Text` and put into words in the asking request's
language (issue 718); a plain ``str`` is shown as it is.
"""

from __future__ import annotations

from .i18n import Text

#: A problem: palaia's own words (a ``Text``), or another program's (``str``).
Problem = str | Text

PROBLEMS: list[Problem] = []

#: The dashboard page each problem is fixed on.
PROBLEM_PAGES: dict[Problem, str] = {}

#: Dashboard pages a problem can name.
CREDENTIALS_PAGE = "/settings/credentials"
BACKUPS_PAGE = "/settings/backups"
ACCESS_PAGE = "/settings/access"


def report_problem(message: Problem, *, page: str | None = None) -> None:
    """Record a start-up problem (once); ``page`` is where it is fixed."""
    if message not in PROBLEMS:
        PROBLEMS.append(message)
    if page is not None:
        PROBLEM_PAGES[message] = page


def withdraw_problem(message: Problem) -> None:
    """Stop listing ``message``: it was fixed while the hub runs (issue
    #1091), so it no longer waits for the next start to go away."""
    if message in PROBLEMS:
        PROBLEMS.remove(message)
    PROBLEM_PAGES.pop(message, None)


__all__ = [
    "ACCESS_PAGE",
    "BACKUPS_PAGE",
    "CREDENTIALS_PAGE",
    "PROBLEMS",
    "PROBLEM_PAGES",
    "Problem",
    "report_problem",
    "withdraw_problem",
]
