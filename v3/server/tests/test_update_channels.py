"""SPEC-501 amendment 2026-12-09 acceptance: "a `beta` hub offers the newer
of `:stable` and `:beta`, a `stable` hub never offers a pre-release" — the
check matrix against a GHCR-shaped fake that serves each channel tag on its
own (or answers 404 for a tag that is not published)."""

from __future__ import annotations

import httpx
import pytest

from palaia_hub.update import check_for_update


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


_INDEX_MEDIA_TYPE = "application/vnd.oci.image.index.v1+json"

#: Per tag: the version annotation it carries, ``None`` for "not published"
#: (404), or an int for an HTTP error status.
TagAnswers = dict[str, str | int | None]


def _registry(tags: TagAnswers, *, token_status: int = 200):
    """A fake registry serving one annotated OCI index per channel tag;
    ``requested`` lists the tags in the order they were asked for."""
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            if token_status != 200:
                return httpx.Response(token_status)
            return httpx.Response(200, json={"token": "fake-token"})
        assert request.headers.get("Authorization") == "Bearer fake-token"
        tag = request.url.path.rsplit("/", 1)[-1]
        requested.append(tag)
        answer = tags.get(tag)
        if answer is None:
            return httpx.Response(404, json={"errors": [{"code": "MANIFEST_UNKNOWN"}]})
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(
            200,
            json={
                "schemaVersion": 2,
                "mediaType": _INDEX_MEDIA_TYPE,
                "manifests": [],
                "annotations": {"org.opencontainers.image.version": answer},
            },
        )

    return httpx.MockTransport(handler), requested


async def _check(channel: str, current: str, tags: TagAnswers, **kwargs: int):
    transport, requested = _registry(tags, **kwargs)
    async with httpx.AsyncClient(transport=transport) as http:
        result = await check_for_update(
            channel=channel,  # type: ignore[arg-type]
            current_version=current,
            client=http,
        )
    return result, requested


# -- beta: the newer of both ------------------------------------------------


@pytest.mark.anyio
async def test_beta_offers_a_test_version_newer_than_the_release() -> None:
    result, requested = await _check("beta", "3.0.0", {"stable": "3.0.0", "beta": "3.1.0-rc1"})
    assert sorted(requested) == ["beta", "stable"]
    assert result.state == "update_available"
    assert result.latest_version == "3.1.0-rc1"
    assert result.latest_tag == "beta"
    assert result.channel == "beta"


@pytest.mark.anyio
async def test_beta_offers_the_release_when_it_is_newer_than_the_last_test_version() -> None:
    # 3.1.0 was released after 3.1.0-rc2; a beta hub on rc1 gets the release.
    result, _ = await _check("beta", "3.1.0-rc1", {"stable": "3.1.0", "beta": "3.1.0-rc2"})
    assert result.state == "update_available"
    assert result.latest_version == "3.1.0"
    assert result.latest_tag == "stable"


@pytest.mark.anyio
async def test_beta_with_no_release_yet_offers_the_test_version() -> None:
    result, _ = await _check("beta", "3.0.0-rc14", {"stable": None, "beta": "3.0.0-rc15"})
    assert result.state == "update_available"
    assert result.latest_version == "3.0.0-rc15"
    assert result.latest_tag == "beta"


@pytest.mark.anyio
async def test_beta_with_no_beta_tag_falls_back_to_the_release() -> None:
    result, _ = await _check("beta", "3.0.0-rc14", {"stable": "3.0.0", "beta": None})
    assert result.state == "update_available"
    assert result.latest_version == "3.0.0"
    assert result.latest_tag == "stable"


@pytest.mark.anyio
async def test_beta_on_the_newest_version_is_up_to_date() -> None:
    result, _ = await _check("beta", "3.1.0-rc1", {"stable": "3.0.0", "beta": "3.1.0-rc1"})
    assert result.state == "up_to_date"
    assert result.latest_version == "3.1.0-rc1"


@pytest.mark.anyio
async def test_beta_with_nothing_published_is_up_to_date_with_a_reason() -> None:
    result, _ = await _check("beta", "3.0.0-rc14", {"stable": None, "beta": None})
    assert result.state == "up_to_date"
    assert result.latest_version is None
    assert result.reason == "no release or test version has been published yet"


@pytest.mark.anyio
async def test_a_registry_error_on_one_tag_is_cannot_check_not_absent() -> None:
    # Only a 404 means "not published". A 503 on :beta must not quietly
    # turn into "the release is the newest".
    result, _ = await _check("beta", "3.0.0", {"stable": "3.0.0", "beta": 503})
    assert result.state == "cannot_check"
    assert "503" in (result.reason or "")


@pytest.mark.anyio
async def test_a_missing_token_endpoint_is_cannot_check_not_absent() -> None:
    result, requested = await _check("stable", "3.0.0", {"stable": "3.1.0"}, token_status=404)
    assert result.state == "cannot_check"
    assert requested == []


# -- stable: releases only --------------------------------------------------


@pytest.mark.anyio
async def test_stable_reads_only_the_stable_tag() -> None:
    result, requested = await _check("stable", "3.0.0", {"stable": "3.0.0", "beta": "3.1.0-rc1"})
    assert requested == ["stable"]
    assert result.state == "up_to_date"
    assert result.latest_version == "3.0.0"


@pytest.mark.anyio
async def test_stable_offers_a_newer_release() -> None:
    result, _ = await _check("stable", "3.0.0-rc14", {"stable": "3.0.0"})
    assert result.state == "update_available"
    assert result.latest_version == "3.0.0"
    assert result.latest_tag == "stable"


@pytest.mark.anyio
@pytest.mark.parametrize("on_stable", ["3.0.1-rc1", "3.0.1-beta.2", "not-a-version"])
async def test_stable_never_offers_a_pre_release_even_if_promoted_by_hand(
    on_stable: str,
) -> None:
    result, _ = await _check("stable", "3.0.0", {"stable": on_stable})
    assert result.state == "up_to_date"
    assert result.latest_version is None


@pytest.mark.anyio
async def test_stable_before_the_first_release_says_no_release_yet() -> None:
    result, _ = await _check("stable", "3.0.0-rc14", {"stable": None, "beta": "3.0.0-rc15"})
    assert result.state == "up_to_date"
    assert result.latest_version is None
    assert result.reason == "no release has been published yet"
