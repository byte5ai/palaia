"""The kinds the dashboard groups an import report's reasons into."""

import pytest

from palaia_hub.importers import basic_memory_live, basic_memory_source, live
from palaia_hub.importers.reasons import ReasonKind, reason_kind


@pytest.mark.parametrize(
    ("reason", "kind"),
    [
        ("imported before as 'imported/a-b', but changed since: update 'imported/a-b'", "changed"),
        ("same source item as notes/a.md", "duplicate"),
        (basic_memory_source.MALFORMED_REASON, "unreadable"),
        (f"{basic_memory_live.FAILED_REASON} (token expired on 2026-12-01)", "failed"),
        ("the note is encrypted", "locked"),
        ("something nobody has thought of", "other"),
    ],
)
def test_a_reason_has_the_kind_the_dashboard_explains(reason: str, kind: ReasonKind) -> None:
    assert reason_kind(reason) == kind


def test_a_listed_note_the_service_does_not_hand_out_is_missing() -> None:
    reasons = [v for k, v in vars(live).items() if k.endswith("_REASON") and "did not return" in v]
    assert all(reason_kind(reason) == "missing" for reason in reasons)
