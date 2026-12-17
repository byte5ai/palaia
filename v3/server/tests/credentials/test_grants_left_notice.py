"""Issue #1091: the start notice about grants to be given again (#964)
follows the grants as they are, not as they were at the start.

A grant saved before palaia told AI-app connections apart, to a connection
deleted or created anew since, counts no more; the start notice names it and
links to the credentials page. Once the owner grants it again (or takes it
away), the notice is gone at once: before, it stayed on the Overview until
the next restart and still said the credential was not used.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest

from palaia_hub import backup_crypto
from palaia_hub.credentials.models import Grant
from palaia_hub.credentials.service import CredentialService
from palaia_hub.profile_generations import Generation
from palaia_hub.startup import PROBLEM_PAGES, PROBLEMS
from palaia_hub.upstream.secrets import SecretStore

from .conftest import FakeDevices

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _no_problems_left() -> Iterator[None]:
    PROBLEMS.clear()
    PROBLEM_PAGES.clear()
    yield
    PROBLEMS.clear()
    PROBLEM_PAGES.clear()


@pytest.fixture
async def service(tmp_path: Path) -> AsyncIterator[CredentialService]:
    backup_crypto.set_password(tmp_path, "a long backup password 42")
    secrets = SecretStore(tmp_path)
    service = CredentialService(tmp_path, secrets, devices=FakeDevices())
    for name in ("mail", "github"):
        service.create(name=name, preset="bearer", hosts=[f"api.{name}.example"])
        legacy = [Grant(kind="profile", id="work"), Grant(kind="profile", id="team")]
        current = service.store.require(name)
        service.store.save(current.model_copy(update={"grants": legacy}))
    # Both connections were created anew since the grants were saved.
    service.adopt_legacy_grants(lambda path: Generation(id=f"new-{path}", born=1.0))
    service.profile_generation = lambda path: f"new-{path}"
    service.profile_verified = lambda path: True
    try:
        yield service
    finally:
        await service.aclose()
        secrets.close()


def _notices() -> list[str]:
    return [str(problem) for problem in PROBLEMS]


async def test_the_notice_names_what_is_left_and_goes_once_nothing_is(
    service: CredentialService,
) -> None:
    [notice] = _notices()
    for left in ("mail → work", "mail → team", "github → work", "github → team"):
        assert left in notice

    # Granted again: mail now holds both connections in their current form.
    await service.set_grants(
        "mail",
        [
            Grant(kind="profile", id="work", generation="new-work"),
            Grant(kind="profile", id="team", generation="new-team"),
        ],
    )
    [notice] = _notices()
    assert "mail →" not in notice and "github → work" in notice
    assert list(PROBLEM_PAGES.values()) == ["/settings/credentials"]

    # Taken away: the connection is deleted, and github is deleted outright.
    service.forget_profile("team")
    [notice] = _notices()
    assert notice.count("→") == 1 and "github → work" in notice
    await service.delete("github")
    assert _notices() == []
    assert PROBLEM_PAGES == {}


async def test_a_change_that_leaves_the_same_grants_keeps_the_notice_as_it_is(
    service: CredentialService,
) -> None:
    [before] = list(PROBLEMS)
    service.set_paused("mail", True)
    service.forget_profile("elsewhere")
    service.forget_device("dev_laptop")
    assert list(PROBLEMS) == [before]
